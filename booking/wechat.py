"""普通直连商户，微信支付 APIv3 公钥模式。原始报文验签，错误不可用于确认资金。"""
import os,base64,json,time,secrets,logging,re
from pathlib import Path
from functools import lru_cache
import requests
from cryptography.hazmat.primitives import hashes,serialization
from cryptography import x509
from cryptography.x509.oid import NameOID
from datetime import datetime, timezone
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from .auth import need,Problem
from .commerce import CST

env=os.environ
def api_domain():
    host=settings.API_DOMAIN
    need(len(host)<=253 and re.fullmatch(
        r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host)
        and not re.search(r'(^|\.)(example\.(com|org|net)|invalid|test|local|localhost|example)$',host),
        '请配置 SPA_API_DOMAIN 真实主机名',503)
    return host


@lru_cache(maxsize=1)
def credentials():
    try:
        cert=x509.load_pem_x509_certificate(Path(env['WX_CERT_PATH']).read_bytes())
        priv=serialization.load_pem_private_key(Path(env['WX_PRIVATE_PATH']).read_bytes(),None)
        pub=serialization.load_pem_public_key(Path(env['WX_PUBLIC_PATH']).read_bytes())
    except Exception:
        raise Problem('无法读取商户证书、私钥或微信支付公钥',503) from None
    serial=format(cert.serial_number,'X')
    need(not env.get('WX_SERIAL') or env['WX_SERIAL'].upper().lstrip('0')==serial,
         'WX_SERIAL 与证书不一致',503)
    names=cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    need(len(names)==1 and names[0].value==env.get('WX_MCH_ID'),'证书与商户号不匹配',503)
    need(isinstance(priv,rsa.RSAPrivateKey) and isinstance(pub,rsa.RSAPublicKey)
         and priv.key_size==pub.key_size==2048
         and isinstance(cert.public_key(),rsa.RSAPublicKey)
         and priv.public_key().public_numbers()==cert.public_key().public_numbers()
         and priv.public_key().public_numbers()!=pub.public_numbers(),
         '商户证书、私钥配对或平台公钥有误',503)
    return cert,priv,pub,serial


def keys():
    need(re.fullmatch(r'wx[0-9a-fA-F]{16}',env.get('WX_APPID',''))
         and re.fullmatch('[0-9]{1,32}',env.get('WX_MCH_ID',''))
         and re.fullmatch('PUB_KEY_ID_[0-9]+',env.get('WX_PUBLIC_ID',''))
         and re.fullmatch('[a-zA-Z0-9]{32}',env.get('WX_V3_KEY','')),
         '请核对 AppID、商户号、公钥 ID 和 APIv3 密钥',503)
    cert,priv,pub,_=credentials()
    need(cert.not_valid_before_utc<=datetime.now(timezone.utc)<cert.not_valid_after_utc,
         '商户证书不在有效期内',503)
    return priv,pub


def checkout_ready(customer):
    need(env.get('WX_PAY_ENABLED')=='1','商户暂未开放支付',503)
    test_only=env.get('WX_PAY_TEST_ONLY','0')
    need(test_only in ('0','1'),'请核对支付范围配置',503)
    if test_only=='1':
        allowed={n.strip() for n in env.get('SMS_ALLOWLIST','').split(',') if n.strip()}
        need(customer.phone in allowed,'当前仅向授权体验账号开放支付',403)
    api_domain()
    keys()


def sign(msg):return base64.b64encode(keys()[0].sign(msg,padding.PKCS1v15(),hashes.SHA256())).decode()

def verify(h,body):
    stamp=h['Wechatpay-Timestamp'];nonce=h['Wechatpay-Nonce']
    if (h['Wechatpay-Serial']!=env.get('WX_PUBLIC_ID')
            or h.get('Wechatpay-Signature-Type','WECHATPAY2-SHA256-RSA2048')!='WECHATPAY2-SHA256-RSA2048'
            or not nonce or not re.fullmatch('[0-9]{1,12}',stamp)
            or abs(time.time()-int(stamp))>300):
        raise ValueError()
    signed=f'{stamp}\n{nonce}\n'.encode()+body+b'\n'
    keys()[1].verify(base64.b64decode(h['Wechatpay-Signature'],validate=True),signed,padding.PKCS1v15(),hashes.SHA256())

def notification(headers,body):
    verify(headers,body);doc=json.loads(body);r=doc['resource']
    if doc['event_type']!='TRANSACTION.SUCCESS' or r['algorithm']!='AEAD_AES_256_GCM' or r.get('original_type')!='transaction':raise ValueError()
    plain=AESGCM(env['WX_V3_KEY'].encode()).decrypt(r['nonce'].encode(),base64.b64decode(r['ciphertext'],validate=True),r.get('associated_data','').encode())
    data=json.loads(plain)
    if (not isinstance(doc.get('id'),str) or not 0<len(doc['id'])<=80
            or not isinstance(data,dict)
            or not re.fullmatch('SH[A-F0-9]{28}',data.get('out_trade_no',''))):
        raise ValueError()
    return doc['id'],data

def call(method,path,data=None):
    stamp=str(int(time.time()));nonce=secrets.token_hex(16)
    body=json.dumps(data,ensure_ascii=False,separators=(',',':')).encode() if data is not None else b''
    sig=sign(f'{method}\n{path}\n{stamp}\n{nonce}\n'.encode()+body+b'\n')
    auth='WECHATPAY2-SHA256-RSA2048 '+','.join(f'{k}="{v}"' for k,v in [('mchid',env['WX_MCH_ID']),('nonce_str',nonce),('timestamp',stamp),('serial_no',credentials()[3]),('signature',sig)])
    headers={'Authorization':auth,'Wechatpay-Serial':env['WX_PUBLIC_ID'],'Accept':'application/json','Content-Type':'application/json','User-Agent':'ShuheBooking/1.0'}
    try:
        r=requests.request(method,'https://api.mch.weixin.qq.com'+path,headers=headers,data=body,timeout=(2,5),allow_redirects=False)
        if r.status_code>=400:logging.warning('WeChat Pay Request-ID=%s status=%s',r.headers.get('Request-ID','-'),r.status_code)
        verify(r.headers,r.content)
        result=r.json() if r.content else {}
        expected=204 if path.endswith('/close') else 200
        if r.status_code==expected and isinstance(result,dict):return result
        if method=='GET' and r.status_code==404 and result.get('code')=='ORDER_NOT_EXIST':return None
        logging.warning('WeChat Pay status=%s code=%s',r.status_code,result.get('code'))
    except Exception as exc:logging.warning('Payment transport/verification: %s',type(exc).__name__)
    raise Problem('支付结果待核实，请在订单页查单',502)

def prepay(o):
    res=call('POST','/v3/pay/transactions/jsapi',dict(appid=env['WX_APPID'],mchid=env['WX_MCH_ID'],description='舒禾到家-'+o.service_name,out_trade_no=o.pk,time_expire=o.deadline.astimezone(CST).isoformat(timespec='seconds'),notify_url='https://'+api_domain()+'/api/pay/notify',amount={'total':o.total,'currency':'CNY'},payer={'openid':o.user.openid}))
    need(isinstance(res.get('prepay_id'),str) and re.fullmatch(r'\S{1,128}',res['prepay_id']),'微信下单失败',502);return res['prepay_id']

def arguments(prepay_id):
    stamp=str(int(time.time()));nonce=secrets.token_hex(16);pkg='prepay_id='+prepay_id
    msg='\n'.join([env['WX_APPID'],stamp,nonce,pkg,'']).encode()
    return dict(appId=env['WX_APPID'],timeStamp=stamp,nonceStr=nonce,package=pkg,signType='RSA',paySign=sign(msg))

def query(o):return call('GET','/v3/pay/transactions/out-trade-no/'+o.pk+'?mchid='+env['WX_MCH_ID'])
def close(o):call('POST','/v3/pay/transactions/out-trade-no/'+o.pk+'/close',{'mchid':env['WX_MCH_ID']})
