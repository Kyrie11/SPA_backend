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
    need(token,'请重新登录',401);return token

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
        info=r.json() if r.status_code==200 else {}
        oid=info.get('openid')
        err=info.get('errcode',0)
        if err or not oid:
            logging.warning('WeChat login status=%s errcode=%s',r.status_code,err if isinstance(err,int) else 'invalid')
            oid=None
    except Exception as exc:
        logging.warning('WeChat login error=%s',type(exc).__name__)
        oid=None
    need(isinstance(oid,str) and 8<=len(oid)<=100,'微信身份校验失败，请重试',403)
    return p,oid

def allow_checkout(number):
    scope = os.getenv('WX_PAY_TEST_ONLY', '0')
    need(scope in ('0', '1'), '请核对支付范围配置', 503)
    if scope == '1' or os.getenv('SMS_MODE') == 'allowlist':
        allowed = {n.strip() for n in os.getenv('SMS_ALLOWLIST','').split(',') if n.strip()}
        need(number in allowed, '当前仅向授权体验账号开放支付', 403)


def sms_digest(number, oid, code):
    # 使用单独的命名空间，64 字符字段里保留 240 位 HMAC。
    return 'sms:' + digest('sms-code', number, oid, code)[:60]


def send(data,ip):
    from . import pnvs
    pnvs.validate(phone(data.get('phone')))
    p,oid=identity(data,ip)
    limit(('minute:'+p,60,1),('phone:'+p,86400,8),('oid:'+oid,86400,10),
          ('ip:'+ip,3600,25),('total',86400,int(os.getenv('SMS_DAILY_LIMIT','300'))))
    out_id=secrets.token_hex(12)
    pending='sending:'+out_id
    end=tz.now()+timedelta(minutes=5)
    # 清理任务必须保留发送中的记录。只有对应流水发送成功后才能参与核验。
    Challenge.objects.update_or_create(phone=p,defaults={
        'owner':digest('owner',oid),'attempts':0,'expires':end,'digest':pending})
    try:
        if pnvs.provider() == 'sms':
            from . import cloud_sms
            code = f'{secrets.randbelow(1000000):06d}'
            active = sms_digest(p,oid,code)
            cloud_sms.send(p,out_id,code)
        else:
            pnvs.send(p,out_id)
            active = 'pn1:'+out_id
    except Exception:
        Challenge.objects.filter(pk=p,digest=pending).delete()
        raise
    changed=Challenge.objects.filter(pk=p,digest=pending,expires__gt=tz.now()).update(digest=active)
    need(changed,'验证码已更新，请重新获取',409)
    return {'sent':True,'expiresIn':300,'retryAfter':60}


def authenticate(data,ip):
    from . import pnvs
    code=text(data.get('code'),6)
    need(re.fullmatch('[0-9]{6}',code),'请输入六位验证码')
    pnvs.validate(phone(data.get('phone')))
    p,oid=identity(data,ip)
    limit(('verify:'+p,600,15),('verifyip:'+ip,600,60))
    local = pnvs.provider() == 'sms'
    problem=None
    ok=False
    with transaction.atomic():
        c=Challenge.objects.select_for_update().filter(
            pk=p,expires__gt=tz.now(),attempts__lt=5,owner=digest('owner',oid),
            digest__startswith='sms:' if local else 'pn1:').first()
        if c:
            c.attempts+=1
            c.save(update_fields=['attempts'])
            try:
                if local:
                    ok=hmac.compare_digest(c.digest,sms_digest(p,oid,code))
                else:
                    ok=pnvs.verify(p,c.digest[4:],code)
                ok=ok and c.expires>tz.now()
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
