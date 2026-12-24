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
    need(os.getenv('WX_APP_SECRET'),'尚未配置微信登录',503)
    try:
        r=requests.get('https://api.weixin.qq.com/sns/jscode2session',params={'appid':os.environ['WX_APPID'],'secret':os.environ['WX_APP_SECRET'],'js_code':code,'grant_type':'authorization_code'},timeout=(2,5),allow_redirects=False)
        oid=r.json().get('openid') if r.status_code==200 else None
    except Exception:oid=None
    need(isinstance(oid,str) and 8<=len(oid)<=100,'微信身份校验失败，请重试',403)
    return p,oid

def dispatch(p,code):
    from alibabacloud_dysmsapi20170525.client import Client
    from alibabacloud_dysmsapi20170525.models import SendSmsRequest
    from alibabacloud_tea_openapi.models import Config
    from alibabacloud_tea_util.models import RuntimeOptions
    env=os.environ
    config=Config(access_key_id=env['ALIBABA_CLOUD_ACCESS_KEY_ID'],access_key_secret=env['ALIBABA_CLOUD_ACCESS_KEY_SECRET'])
    config.endpoint='dysmsapi.aliyuncs.com'
    req=SendSmsRequest(phone_numbers=p,sign_name=env['SMS_SIGN'],template_code=env['SMS_TEMPLATE'],template_param=json.dumps({env.get('SMS_CODE_FIELD','code'):code}))
    r=Client(config).send_sms_with_options(req,RuntimeOptions(connect_timeout=3000,read_timeout=6000,autoretry=False))
    if r.body.code!='OK':
        logging.warning('SMS rejected: %s',r.body.code);raise ValueError()

def send(data,ip):
    p,oid=identity(data,ip)
    need(all(os.getenv(k) for k in ['ALIBABA_CLOUD_ACCESS_KEY_ID','ALIBABA_CLOUD_ACCESS_KEY_SECRET','SMS_SIGN','SMS_TEMPLATE']),'短信服务未配置',503)
    limit(('minute:'+p,60,1),('phone:'+p,86400,8),('oid:'+oid,86400,10),('ip:'+ip,3600,25),('total',86400,int(os.getenv('SMS_DAILY_LIMIT','300'))))
    code=f'{secrets.randbelow(1000000):06d}'
    try:dispatch(p,code)
    except Exception:raise Problem('短信未确认发送，请稍后重试',502) from None
    Challenge.objects.update_or_create(phone=p,defaults={'owner':digest('owner',oid),'attempts':0,'expires':tz.now()+timedelta(minutes=5),'digest':digest('otp',p,oid,code)})
    return {'sent':True}

def authenticate(data,ip):
    code=text(data.get('code'),6);need(re.fullmatch('[0-9]{6}',code),'请输入六位验证码')
    p,oid=identity(data,ip);limit(('verify:'+p,600,15),('verifyip:'+ip,600,60))
    ok=False
    with transaction.atomic():
        c=Challenge.objects.select_for_update().filter(pk=p,expires__gt=tz.now(),attempts__lt=5,owner=digest('owner',oid)).first()
        if c:
            ok=hmac.compare_digest(c.digest,digest('otp',p,oid,code))
            if ok:c.delete()
            else:c.attempts+=1;c.save(update_fields=['attempts'])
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
