import re,hmac,hashlib,os,json,secrets,logging
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone as tz
from .models import Quota,Challenge,Customer,Token
import requests

class Problem(Exception):
    def __init__(self,message,status=400):self.message=message;self.status=status

def need(ok,msg='参数错误',status=400):
    if not ok:raise Problem(msg,status)

def text(value,n,low=1):
    need(isinstance(value,str) and low<=len(value.strip())<=n and '\x00' not in value,'请检查输入内容')
    return value.strip()

def phone(value):
    need(isinstance(value,str) and re.fullmatch('1[3-9][0-9]{9}',value),'手机号格式不正确')
    return value

def digest(*args):return hmac.new(settings.SECRET_KEY.encode(),json.dumps(args,separators=(',',':')).encode(),hashlib.sha256).hexdigest()

def session(request):
    header=request.headers.get('Authorization','')
    need(header.startswith('Bearer ') and len(header)<180,'请先登录',401)
    token=Token.objects.select_related('user').filter(pk=digest('session',header[7:]),expires__gt=tz.now()).first()
    need(token,'请重新登录',401)
    # 已有会话不会因限制发短信而失效，单独限制新下单、调起收银台。
    if request.method=='POST' and (request.path_info=='/api/orders' or
            re.fullmatch(r'/api/orders/[^/]+/pay',request.path_info)):
        allow_checkout(token.user.phone)
    return token


def allow_checkout(login_phone):
    scope=os.getenv('WX_PAY_SCOPE','allowlist')
    need(scope in ('allowlist','live'),'请检查支付开放范围',503)
    if scope=='allowlist':
        allowed={p.strip() for p in os.getenv('SMS_ALLOWLIST','').split(',') if p.strip()}
        need(login_phone in allowed,'当前仅对指定测试账号开放下单与支付',403)

@transaction.atomic
def limit(*rules):
    now=tz.now()
    for key,seconds,maximum in sorted(rules):
        q,_=Quota.objects.select_for_update().get_or_create(key=digest('quota',key),defaults={'until':now+timedelta(seconds=seconds)})
        if q.until<=now:q.used=0;q.until=now+timedelta(seconds=seconds)
        need(q.used<maximum,'请求过于频繁，请稍后重试',429)
        q.used+=1;q.save()

def identity(data,ip):
    p=phone(data.get('phone'));code=text(data.get('wxCode'),160)
    limit(('wx:'+ip,60,40))
    need(os.getenv('WX_APP_SECRET') and os.getenv('WX_APPID'),'尚未配置微信登录',503)
    try:
        r=requests.get('https://api.weixin.qq.com/sns/jscode2session',params={'appid':os.environ['WX_APPID'],'secret':os.environ['WX_APP_SECRET'],'js_code':code,'grant_type':'authorization_code'},timeout=(2,5),allow_redirects=False)
        oid=r.json().get('openid') if r.status_code==200 else None
    except Exception:oid=None
    need(isinstance(oid,str) and 8<=len(oid)<=100,'微信身份校验失败，请重试',403)
    return p,oid

def send(data,ip):
    from . import pnvs
    pnvs.validate(phone(data.get('phone')))
    p,oid=identity(data,ip)
    limit(('minute:'+p,60,1),('phone:'+p,86400,8),('oid:'+oid,86400,10),
          ('ip:'+ip,3600,25),('total',86400,int(os.getenv('SMS_DAILY_LIMIT','300'))))
    # 复用旧字段保存随机流水号。发送前先作废旧挑战，超时不恢复，避免新码被旧微信使用。
    ref='pn1:'+secrets.token_hex(12)
    now=tz.now()
    # 清理任务会删除已过期记录。发送中使用不可核验的前缀而不是立即过期，避免误删。
    pending='sending:'+ref[4:]
    Challenge.objects.update_or_create(phone=p,defaults={
        'owner':digest('owner',oid),'attempts':0,'expires':now+timedelta(minutes=5),'digest':pending})
    try:
        pnvs.send(p,ref[4:])
    except Exception:
        Challenge.objects.filter(pk=p,digest=pending).update(expires=now)
        raise
    changed=Challenge.objects.filter(pk=p,digest=pending,expires__gt=tz.now()).update(digest=ref)
    need(changed,'验证码已更新，请重新获取',409)
    return {'sent':True,'expiresIn':300,'retryAfter':60}


def authenticate(data,ip):
    from . import pnvs
    code=text(data.get('code'),6)
    need(re.fullmatch('[0-9]{6}',code),'请输入六位验证码')
    pnvs.validate(phone(data.get('phone')))
    p,oid=identity(data,ip)
    limit(('verify:'+p,600,15),('verifyip:'+ip,600,60))
    problem=None
    ok=False
    with transaction.atomic():
        c=Challenge.objects.select_for_update().filter(
            pk=p,expires__gt=tz.now(),attempts__lt=5,owner=digest('owner',oid),
            digest__startswith='pn1:').first()
        if c:
            c.attempts+=1
            c.save(update_fields=['attempts'])
            try:
                ok=pnvs.verify(p,c.digest[4:],code) and c.expires>tz.now()
            except Problem as exc:
                problem=exc
            if ok:c.delete()
    if problem:raise problem
    need(ok,'验证码无效或过期，请重新获取',403)
    with transaction.atomic():
        u=Customer.objects.select_for_update().filter(phone=p).first()
        if not u:
            need(not Customer.objects.filter(openid=oid).exists(),'微信已绑定其他手机号，请联系客服',409)
            u=Customer.objects.create(phone=p,openid=oid,username='用户'+p[-4:])
        need(u.openid==oid,'手机号已绑定其他微信，请联系客服',409)
        token=secrets.token_urlsafe(36)
        Token.objects.filter(user=u).delete()
        Token.objects.create(user=u,digest=digest('session',token),expires=tz.now()+timedelta(days=14))
    return {'token':token}
