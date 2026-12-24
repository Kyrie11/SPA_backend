"""普通直连商户，微信支付 APIv3 公钥模式。原始报文验签，错误不可用于确认资金。"""
import os,base64,json,time,secrets,logging,re
from pathlib import Path
from functools import lru_cache
import requests
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from .auth import need,Problem
from .commerce import CST

env=os.environ
@lru_cache(maxsize=1)
def keys():
    need(re.fullmatch('[0-9]+',env.get('WX_MCH_ID','')) and re.fullmatch('[A-Fa-f0-9]+',env.get('WX_SERIAL','')) and env.get('WX_PUBLIC_ID','').startswith('PUB_KEY_ID_') and len(env.get('WX_V3_KEY','').encode())==32,'请核对支付配置',503)
    priv=serialization.load_pem_private_key(Path(env['WX_PRIVATE_PATH']).read_bytes(),None)
    pub=serialization.load_pem_public_key(Path(env['WX_PUBLIC_PATH']).read_bytes())
    need(isinstance(priv,rsa.RSAPrivateKey) and isinstance(pub,rsa.RSAPublicKey) and priv.key_size==2048 and pub.key_size==2048 and priv.public_key().public_numbers()!=pub.public_numbers(),'请检查商户私钥和微信支付公钥',503)
    return priv,pub

def sign(msg):return base64.b64encode(keys()[0].sign(msg,padding.PKCS1v15(),hashes.SHA256())).decode()

def verify(h,body):
    stamp=h['Wechatpay-Timestamp'];nonce=h['Wechatpay-Nonce']
    if h['Wechatpay-Serial']!=env['WX_PUBLIC_ID'] or abs(time.time()-int(stamp))>300:raise ValueError()
    signed=f'{stamp}\n{nonce}\n'.encode()+body+b'\n'
    keys()[1].verify(base64.b64decode(h['Wechatpay-Signature'],validate=True),signed,padding.PKCS1v15(),hashes.SHA256())

def notification(headers,body):
    verify(headers,body);doc=json.loads(body);r=doc['resource']
    if doc['event_type']!='TRANSACTION.SUCCESS' or r['algorithm']!='AEAD_AES_256_GCM' or r.get('original_type')!='transaction':raise ValueError()
    plain=AESGCM(env['WX_V3_KEY'].encode()).decrypt(r['nonce'].encode(),base64.b64decode(r['ciphertext'],validate=True),r.get('associated_data','').encode())
    return doc['id'],json.loads(plain)

def call(method,path,data=None):
    stamp=str(int(time.time()));nonce=secrets.token_hex(16)
    body=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode() if data is not None else b''
    sig=sign(f'{method}\n{path}\n{stamp}\n{nonce}\n'.encode()+body+b'\n')
    auth='WECHATPAY2-SHA256-RSA2048 '+','.join(f'{k}="{v}"' for k,v in [('mchid',env['WX_MCH_ID']),('nonce_str',nonce),('timestamp',stamp),('serial_no',env['WX_SERIAL']),('signature',sig)])
    headers={'Authorization':auth,'Wechatpay-Serial':env['WX_PUBLIC_ID'],'Accept':'application/json','Content-Type':'application/json','User-Agent':'ShuheBooking/1.0'}
    try:
        r=requests.request(method,'https://api.mch.weixin.qq.com'+path,headers=headers,data=body,timeout=(2,5),allow_redirects=False)
        if r.status_code>=400:logging.warning('WeChat Pay Request-ID=%s status=%s',r.headers.get('Request-ID','-'),r.status_code)
        verify(r.headers,r.content)
        result=r.json() if r.content else {}
        if r.status_code in [200,204]:return result
        if method=='GET' and r.status_code==404 and result.get('code')=='ORDER_NOT_EXIST':return None
        logging.warning('WeChat Pay status=%s code=%s',r.status_code,result.get('code'))
    except Exception as exc:logging.warning('Payment transport/verification: %s',type(exc).__name__)
    raise Problem('支付结果待核实，请在订单页查单',502)

def prepay(o):
    res=call('POST','/v3/pay/transactions/jsapi',dict(appid=env['WX_APPID'],mchid=env['WX_MCH_ID'],description='舒禾到家-'+o.service_name,out_trade_no=o.pk,time_expire=o.deadline.astimezone(CST).isoformat(timespec='seconds'),notify_url='https://'+settings.DOMAIN+'/api/pay/notify',amount={'total':o.total,'currency':'CNY'},payer={'openid':o.user.openid}))
    need(res.get('prepay_id'),'微信下单失败',502);return res['prepay_id']

def arguments(prepay_id):
    stamp=str(int(time.time()));nonce=secrets.token_hex(16);pkg='prepay_id='+prepay_id
    msg='\n'.join([env['WX_APPID'],stamp,nonce,pkg,'']).encode()
    return dict(timeStamp=stamp,nonceStr=nonce,package=pkg,signType='RSA',paySign=sign(msg))

def query(o):return call('GET','/v3/pay/transactions/out-trade-no/'+o.pk+'?mchid='+env['WX_MCH_ID'])
def close(o):call('POST','/v3/pay/transactions/out-trade-no/'+o.pk+'/close',{'mchid':env['WX_MCH_ID']})
