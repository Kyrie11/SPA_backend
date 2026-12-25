import json,logging,re
from functools import wraps
from django.http import JsonResponse,HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone as tz
from django.db import IntegrityError,connection
from . import commerce as shop,auth,payments,wechat
from .auth import need,Problem,text
from .models import Service,Order,Staff

# 只有独立 Bearer Token API 和签名通知免 CSRF；管理站使用 Django 的会话及 CSRF。
def endpoint(methods='POST',public=False):
    def deco(fn):
        @csrf_exempt
        @wraps(fn)
        def handle(r,**kwargs):
            try:
                need(r.method in methods.split(),'请求方法不支持',405)
                if not public:r.token=auth.session(r);r.customer=r.token.user
                if r.method=='POST':
                    need(r.content_type=='application/json','请提交 JSON',415)
                    body=json.loads(r.body or b'{}');need(isinstance(body,dict))
                else:body=r.GET
                r.ip=r.META.get('HTTP_X_REAL_IP') or r.META.get('REMOTE_ADDR','')
                res=JsonResponse(fn(r,body,**kwargs),safe=False)
            except Problem as e:res=JsonResponse({'message':e.message},status=e.status)
            except (json.JSONDecodeError,UnicodeError):res=JsonResponse({'message':'请求格式不正确'},status=400)
            except IntegrityError:res=JsonResponse({'message':'数据冲突，请刷新后核实'},status=409)
            except Exception as exc:
                logging.error('API %s: %s',fn.__name__,type(exc).__name__)
                res=JsonResponse({'message':'服务异常，请稍后重试'},status=500)
            res['Cache-Control']='no-store';return res
        return handle
    return deco

@endpoint('GET',True)
def health(r,d):
    with connection.cursor() as cur:cur.execute('SELECT 1')
    return {'ok':True}

@endpoint('GET',True)
def catalog(r,d):return [shop.service(s) for s in Service.objects.filter(enabled=True).order_by('pk')]

@endpoint(public=True)
def send_sms(r,d):return auth.send(d,r.ip)

@endpoint(public=True)
def login(r,d):return auth.authenticate(d,r.ip)

@endpoint()
def logout(r,d):r.token.delete();return {'ok':True}

@endpoint('GET POST')
def profile(r,d):
    u=r.customer
    if r.method=='POST':
        fields=[]
        if 'username' in d:u.username=text(d['username'],24);fields.append('username')
        if 'address' in d:u.address=shop.address(d['address']);fields.append('address')
        need(fields);u.save(update_fields=fields)
    return dict(address=u.address,username=u.username,member=u.member,firstOrder=not u.first_paid)

@endpoint()
def member(r,d):
    u=r.customer;u.member=True;u.save(update_fields=['member']);return {'active':True}

@endpoint('GET')
def busy(r,d):
    staff=Staff.objects.filter(pk=text(d.get('staffId'),12),enabled=True).first();need(staff,'该技师暂不可约',409)
    return [{'start':int(o.start.timestamp()*1000),'end':int(o.end.timestamp()*1000)} for o in shop.occupied(staff).filter(end__gt=tz.now()).only('start','end')]

@endpoint()
def preview(r,d):
    s,opts,_=shop.choices(r.customer,d)
    return dict(service=shop.service(s),options=opts,member=r.customer.member)

@endpoint('GET POST')
def orders(r,d):
    if r.method=='POST':
        wechat.checkout_ready(r.customer)
        auth.limit(('create:'+str(r.customer.pk),60,15))
        return shop.display(shop.create(r.customer.pk,d))
    page=d.get('page','1');need(re.fullmatch('[1-9][0-9]{0,5}',page));start=(int(page)-1)*20
    items=list(Order.objects.filter(user=r.customer).order_by('-created','-id')[start:start+21]);return {'items':[shop.display(x) for x in items[:20]],'more':len(items)>20}

@endpoint()
def operation(r,d,no,action):
    need(action in ('cancel','sync','pay') and re.fullmatch('SH[A-F0-9]{28}',no),'订单请求无效',404)
    uid=r.customer.pk;auth.limit(('payments:'+str(uid),60,30))
    if action=='pay':
        wechat.checkout_ready(r.customer)
        return payments.prepare(no,uid)
    return shop.display(payments.reconcile(no,uid,cancel=action=='cancel'))

@csrf_exempt
def notify(r):
    if r.method!='POST':return HttpResponse(status=405)
    try:notice,d=wechat.notification(r.headers,r.body)
    except Exception:return JsonResponse({'code':'FAIL','message':'invalid notification'},status=400)
    try:payments.accept(d,notice)
    except Exception as exc:
        logging.error('Payment notify failed: %s, order=%s',type(exc).__name__,d.get('out_trade_no',''))
        return JsonResponse({'code':'FAIL','message':'not confirmed'},status=500)
    return HttpResponse(status=204)
