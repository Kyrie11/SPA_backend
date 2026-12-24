from datetime import datetime,timedelta,timezone
import re,secrets,math
from django.db import transaction
from django.db.models import Q
from django.utils import timezone as tz
from .models import Customer,Service,Staff,Coupon,Order
from .auth import need,phone,text

DISTRICTS='海曙区 江北区 北仑区 镇海区 鄞州区 奉化区 余姚市 慈溪市 宁海县 象山县'.split()
CST=timezone(timedelta(hours=8))

def address(a):
    need(isinstance(a,dict),'请填写上门地址')
    need(a.get('city')=='宁波市' and a.get('district') in DISTRICTS,'仅支持宁波市，请填写完整区县名')
    point=a.get('point')
    if point is not None:
        need(isinstance(point,dict));lat=point.get('latitude');lon=point.get('longitude')
        need(type(lat) in (int,float) and type(lon) in (int,float) and 28.7<=lat<=30.7 and 120.8<=lon<=122.5,'所选位置不在服务范围内')
        point={'latitude':round(lat,6),'longitude':round(lon,6),'label':text(point.get('label'),60)}
    return dict(name=text(a.get('name'),20),phone=phone(a.get('phone')),district=a['district'],detail=text(a.get('detail'),100,4),city='宁波市',point=point)

def money(cents):return f'{cents//100}.{cents%100:02d}'
def service(s):return {'id':s.pk,'name':s.name,'price':str(s.price),'minutes':s.minutes}

def choices(u,d,lock=False):
    quantity=d.get('quantity');need(type(quantity) is int and 1<=quantity<=3,'仅支持 1 至 3 份')
    qs=Service.objects.filter(enabled=True,pk=text(d.get('serviceId'),12))
    s=(qs.select_for_update() if lock else qs).first();need(s,'项目不可预约',409)
    subtotal=int(s.price*100)*quantity;fee=2400;potential=(subtotal*5+50)//100
    discount=potential if u.member else 0
    now=tz.now();coupons=[]
    if not u.first_paid:
        rules=Coupon.objects.filter(Q(target=None)|Q(target=u),Q(ends=None)|Q(ends__gt=now),enabled=True,starts__lte=now,minimum__lte=s.price*quantity).order_by('-amount','id')
        coupons=list(rules.select_for_update() if lock else rules)
    opts=[]
    for c in coupons+[None]:
        deduction=int(c.amount*100) if c else 0
        if deduction>subtotal-discount:continue
        cents=subtotal+fee-discount-deduction
        quote=dict(cents=cents,total=money(cents),fee=money(fee),discount=money(discount),potential=money(potential),deduction=money(deduction),subtotal=money(subtotal))
        opts.append({'id':c.pk if c else None,'label':f'{c.title} −¥{c.amount}' if c else '不使用优惠券','quote':quote})
    return s,opts,coupons

def occupied(staff):return Order.objects.filter(staff=staff,status__in=['pending','booked','done'])

def slot(start,minutes):
    need(type(start) is int and 0<start<4102444800000 and start%1800000==0,'请选择半小时时段')
    dt=datetime.fromtimestamp(start//1000,CST);now=tz.now().astimezone(CST);end=dt+timedelta(minutes=minutes)
    need(dt>=now+timedelta(hours=1) and 0<=(dt.date()-now.date()).days<7 and 540<=dt.hour*60+dt.minute<=1260 and dt.hour*60+dt.minute+minutes<=1440,'时段不可预约，请重新选择',409)
    return dt,end

@transaction.atomic
def create(uid,d):
    u=Customer.objects.select_for_update().get(pk=uid)
    key=text(d.get('requestId'),64);need(re.fullmatch('[a-zA-Z0-9_-]{8,64}',key))
    old=Order.objects.filter(user=u,request_id=key).first()
    if old:return old
    need(not Order.objects.filter(user=u,status='pending').exists(),'请先到订单页支付或取消待付款订单',409)
    staff=Staff.objects.select_for_update().filter(pk=text(d.get('staffId'),12),enabled=True).first();need(staff,'技师暂停预约',409)
    s,opts,coupons=choices(u,d,True);cid=d.get('couponId');need(cid is None or type(cid) is int)
    opt=next((x for x in opts if x['id']==cid),None);need(opt,'优惠已失效，请重新确认',409)
    q=opt['quote'];need(type(d.get('expectedCents')) is int and d['expectedCents']==q['cents'],'价格已更新，请重新确认',409)
    c=next((x for x in coupons if x.pk==cid),None)
    start,end=slot(d.get('start'),s.minutes*d['quantity'])
    need(not occupied(staff).filter(start__lt=end,end__gt=start).exists(),'时段已被占用，请重选',409)
    return Order.objects.create(id='SH'+secrets.token_hex(14).upper(),request_id=key,user=u,service=s,staff=staff,service_name=s.name,staff_name=staff.name,unit=int(s.price*100),quantity=d['quantity'],start=start,end=end,address=address(d.get('address')),note=text(d.get('note',''),150,0),coupon=c,coupon_name=c.title if c else '',quote=q,total=q['cents'],deadline=tz.now()+timedelta(minutes=15))

def display(o):
    fmt=lambda t:t.astimezone(CST).strftime('%Y-%m-%d %H:%M')
    return dict(id=o.pk,service=o.service_name,staff=o.staff_name,quantity=o.quantity,time=fmt(o.start),deadline=fmt(o.deadline),status=o.status,state=o.get_status_display(),address=o.address,quote=o.quote)
