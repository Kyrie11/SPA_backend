"""在服务器上合并现有配置，明文凭证不经过命令行、Git 或微信前端。"""
import argparse
import datetime as dt
import getpass
import base64
import csv
import hashlib
import io
import json
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT/'private'
ENV = PRIVATE/'app.env'
SAMPLE = ROOT/'deploy/app.env.example'
DEFAULTS = dotenv_values(SAMPLE, interpolate=False)


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def hidden(label, pattern=r'[^\s\x00]+'):
    require(sys.stdin.isatty(), '请在交互式终端执行，不要把密钥写到命令行。')
    value = getpass.getpass(label+'（输入不显示） ').strip()
    require(re.fullmatch(pattern, value), '格式错误，未修改配置。')
    return value


def cert_files(path):
    with zipfile.ZipFile(path) as z:
        def read(name):
            entries=[e for e in z.infolist() if Path(e.filename).name==name]
            require(len(entries)==1 and 0<entries[0].file_size<65536, '证书包缺文件、重复或异常 '+name)
            return z.read(entries[0])
        cert_bytes = read('apiclient_cert.pem')
        key_bytes = read('apiclient_key.pem')
    cert = x509.load_pem_x509_certificate(cert_bytes)
    key = serialization.load_pem_private_key(key_bytes, password=None)
    pub = serialization.load_pem_public_key((ROOT/DEFAULTS['WX_PUBLIC_PATH']).read_bytes())
    names=cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    require(len(names)==1 and names[0].value==DEFAULTS['WX_MCH_ID'], '证书主体商户号不符')
    require(isinstance(key,rsa.RSAPrivateKey) and isinstance(pub,rsa.RSAPublicKey)
            and isinstance(cert.public_key(),rsa.RSAPublicKey)
            and key.key_size==pub.key_size==2048
            and key.public_key().public_numbers()==cert.public_key().public_numbers()
            and key.public_key().public_numbers()!=pub.public_numbers(), '证书、私钥或平台公钥不匹配')
    require(cert.not_valid_before_utc<=dt.datetime.now(dt.timezone.utc)<cert.not_valid_after_utc,
            '证书不在有效期，请检查证书和服务器时间')
    serial = format(cert.serial_number, 'X')
    return serial,cert_bytes,key_bytes


def save(path,data):
    require(not path.is_symlink(),'拒绝写入链接 '+path.name)
    with tempfile.NamedTemporaryFile(dir=PRIVATE, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)


def update(updates):
    require(ENV.is_file() and not ENV.is_symlink(), '先运行 bash deploy/spa.sh init 并填好数据库配置')
    before=dotenv_values(ENV, interpolate=False)
    require(before.get('DB_PASSWORD') and before.get('DJANGO_SECRET_KEY'), '请先配置数据库密码和 Django 密钥')
    conflicting=[k for k,v in updates.items() if k in os.environ and os.environ[k]!=v]
    require(not conflicting, '请先清理冲突的进程环境变量 '+', '.join(conflicting))
    previous=ENV.read_bytes()
    os.chmod(ENV,0o600)
    with tempfile.TemporaryDirectory(dir=PRIVATE) as folder:
        temp=Path(folder)/'app.env'
        temp.write_bytes(previous)
        for k,v in updates.items():
            set_key(str(temp),k,v,quote_mode='always')
        after=dotenv_values(temp,interpolate=False)
        require(after=={**before,**updates},'配置文件格式异常，未覆盖原文件')
        if temp.read_bytes()==previous:
            print('配置已是目标值。')
            return
        backup=PRIVATE/('app.env.bak-'+secrets.token_hex(5))
        save(backup,previous)
        save(ENV,temp.read_bytes())
        print('已更新 private/app.env，原配置在 private/'+backup.name+'。核验后安全清理备份。')


def unseal():
    keyfile = PRIVATE/'shuqingjz.key'
    require(keyfile.is_file() and not keyfile.is_symlink(), '请先把单独的解密文件传至 private/shuqingjz.key')
    require(keyfile.stat().st_mode & 0o077 == 0, '请执行 chmod 600 private/shuqingjz.key')
    raw = (ROOT/'deploy/site.sealed').read_bytes()
    try:
        payload = AESGCM(keyfile.read_bytes()).decrypt(raw[:12], raw[12:], b'shuqingjz.cn/credentials/v1')
    except (InvalidTag, ValueError):
        raise SystemExit('解密失败，请核对解密文件和密文是否为同一版') from None
    fields = json.loads(payload)
    require(fields['app'] == DEFAULTS['WX_APPID'] and fields['mch'] == DEFAULTS['WX_MCH_ID']
            and fields['public'] == DEFAULTS['WX_PUBLIC_ID'], '商户、AppID 或公钥 ID 与密文不符')
    require(re.fullmatch('[a-zA-Z0-9]{32}', fields['v3']), 'APIv3 密钥格式错误')
    require(re.fullmatch(r'LTAI[a-zA-Z0-9]{20}', fields['ak']) and
            re.fullmatch('[a-zA-Z0-9]{30}', fields['sk']), 'RAM 字段格式不符')
    return fields


def wechat_login(config):
    # 用户服务在独立环境启动，按需将原环境中的值写入 app.env。
    value = config.get('WX_APP_SECRET') or os.getenv('WX_APP_SECRET')
    path = PRIVATE/'wx_app_secret'
    if not value and path.is_file() and not path.is_symlink():
        require(path.stat().st_mode & 0o077 == 0, '请执行 chmod 600 private/wx_app_secret')
        value = path.read_text().strip()
    require(value and value.strip() and not re.search(r'\s', value),
            '没有找到现有 WX_APP_SECRET。可将原值文件放到 private/wx_app_secret，无需重置或在终端输入。')
    return value


def ram(config, use_config):
    names = ('ALIBABA_CLOUD_ACCESS_KEY_ID','ALIBABA_CLOUD_ACCESS_KEY_SECRET')
    if use_config:
        values = [config.get(k) or os.getenv(k) for k in names]
    elif (PRIVATE/'ram.csv').exists():
        path = PRIVATE/'ram.csv'
        require(not path.is_symlink() and path.stat().st_mode & 0o077 == 0, '请核对 private/ram.csv 权限 600')
        with path.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        require(len(rows)==1, '需要仅有一条记录的原 RAM CSV')
        row = {re.sub('[^a-z]', '', k.lower()): (v or '').strip() for k,v in rows[0].items() if k}
        values = [row.get('accesskeyid'), row.get('accesskeysecret')]
    else:
        doc = unseal()
        values = [doc['ak'],doc['sk']]
    require(all(v and re.fullmatch(r'[a-zA-Z0-9]+',v) for v in values), '缺少原 RAM 字段或格式不正确')
    return dict(zip(names,values))


def material(doc):
    serial, cert, key = cert_files(io.BytesIO(base64.b64decode(doc['archive'],validate=True)))
    require(serial == doc['serial'], '商户证书序列号不一致')
    require(hashlib.sha256((ROOT/DEFAULTS['WX_PUBLIC_PATH']).read_bytes()).hexdigest() == doc['pubhash'],
            '微信支付公钥内容与本次上传文件不一致')
    return serial, cert, key


def test_sms(options):
    """只在交互式服务器终端运行，不签发登录凭证，不写用户或订单。"""
    import time
    import django
    sys.path.insert(0, str(ROOT))
    os.environ.update(options)
    os.environ['SPA_ENV'] = str(ENV)
    os.environ['DJANGO_SETTINGS_MODULE'] = 'spa.settings'
    django.setup()
    from booking import pnvs, cloud_sms
    from booking.auth import Problem, limit
    phone = options['SMS_ALLOWLIST']
    ref = secrets.token_hex(12)
    try:
        pnvs.validate(phone)
        limit(('minute:'+phone,60,1),('phone:'+phone,86400,8),
              ('total',86400,int(options['SMS_DAILY_LIMIT'])))
        start = time.monotonic()
        if pnvs.provider() == 'sms':
            expected = f'{secrets.randbelow(1000000):06d}'
            cloud_sms.send(phone,ref,expected)
        else:
            pnvs.send(phone,ref)
        code = hidden('输入此条测试短信中的六位验证码',r'[0-9]{6}')
        require(time.monotonic()-start < 300, '测试验证码已过期')
        valid = (secrets.compare_digest(code,expected) if pnvs.provider() == 'sms'
                 else pnvs.verify(phone,ref,code))
        require(valid,'验证码核验失败')
    except Problem as exc:
        raise SystemExit(exc.message) from None
    print('阿里云短信收发与验证码核验通过。未登录微信、未签发会话、未修改服务配置。')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['domain','inspect','sms-test','sms','pay','live','stop-pay','stop-sms'])
    parser.add_argument('--provider',choices=('pnvs','sms'),default='pnvs')
    parser.add_argument('--sign')
    parser.add_argument('--template')
    parser.add_argument('--existing-ram',action='store_true',help='复用 app.env 或当前环境中已有的 RAM 凭据')
    args=parser.parse_args()
    os.umask(0o077)
    require(not PRIVATE.is_symlink() and PRIVATE.is_dir(),'请先执行 bash deploy/spa.sh init')
    PRIVATE.chmod(0o700)
    base={key:DEFAULTS[key] for key in ('WX_APPID','SPA_API_DOMAIN')}
    require(ENV.is_file() and not ENV.is_symlink(), '未找到服务器原 private/app.env')
    config=dotenv_values(ENV,interpolate=False)
    if args.action in ('domain','sms','inspect','pay'):
        require(not config.get('WX_APPID') or config['WX_APPID']==base['WX_APPID'] or
                not config.get('WX_APP_SECRET'), '原 AppID 不同，请确认原 AppSecret 归属，未更改')
    if args.action=='domain':
        update(base)
    elif args.action=='inspect':
        serial,_,_=material(unseal())
        print('已核对商户证书、私钥及支付公钥文件，序列号 '+serial)
        wechat_login(config)
        ram(config,args.existing_ram)
        print('已找到原 AppSecret 和 RAM 字段。尚未向平台发起请求。')
        return
    elif args.action in ('sms','sms-test'):
        login=wechat_login(config) if args.action=='sms' else None
        ak=ram(config,args.existing_ram)
        normal=args.provider=='sms'
        sign=args.sign or (None if normal else DEFAULTS['SMS_SIGN'])
        template=args.template or (None if normal else DEFAULTS['SMS_TEMPLATE'])
        require(sign and sign.strip() and not re.search(r'[\r\n]',sign) and
                re.fullmatch(r'SMS_[0-9]+' if normal else r'[a-zA-Z0-9_-]+',template or ''),
                '请核对短信签名和模板。普通 SMS 必须提供 --sign 和 --template SMS_数字')
        if args.action=='sms-test':
            print('本次仅发送一条真实测试短信，可能扣费。请输入本人或已获允许的号码。')
        phone=hidden('输入一个完整的短信测试手机号',r'1[3-9][0-9]{9}')
        options={**ak,
                'SMS_MODE':'allowlist','SMS_ALLOWLIST':phone,'SMS_PROVIDER':args.provider,
                'SMS_SIGN':sign.strip(),'SMS_TEMPLATE':template,
                'SMS_SCHEME':(config.get('SMS_SCHEME') or '') if not normal else '',
                'SMS_DAILY_LIMIT':config.get('SMS_DAILY_LIMIT') or DEFAULTS['SMS_DAILY_LIMIT'],
                'WX_PAY_TEST_ONLY':'1'}
        if args.action=='sms-test':
            return test_sms(options)
        update({**base,'WX_APP_SECRET':login,**options})
    elif args.action=='pay':
        doc=unseal()
        serial,cert,key=material(doc)
        v3=doc['v3']
        require(not config.get('WX_MCH_ID') or config['WX_MCH_ID']==DEFAULTS['WX_MCH_ID'],
                '原商户号不同，请先核实存量订单归属')
        allow=config.get('SMS_ALLOWLIST','')
        require(config.get('WX_APP_SECRET') and config.get('SMS_MODE')=='allowlist' and re.fullmatch('1[3-9][0-9]{9}',allow or ''),
                '请先完成 sms 步骤，设置单个真实测试号码')
        # 证书按序列号存放。旧配置在整组新文件就绪前仍指向原文件。
        certpath=PRIVATE/('cert-'+serial+'.pem')
        keypath=PRIVATE/('key-'+serial+'.pem')
        save(certpath,cert)
        save(keypath,key)
        update({**base,'WX_MCH_ID':DEFAULTS['WX_MCH_ID'],'WX_SERIAL':serial,
                'WX_PUBLIC_PATH':DEFAULTS['WX_PUBLIC_PATH'],'WX_PUBLIC_ID':DEFAULTS['WX_PUBLIC_ID'],
                'WX_CERT_PATH':str(certpath.relative_to(ROOT)),'WX_PRIVATE_PATH':str(keypath.relative_to(ROOT)),
                'WX_V3_KEY':v3,'WX_PAY_ENABLED':'1','WX_PAY_TEST_ONLY':'1'})
        print('已配置真实支付，仅限白名单登录手机号新建订单和拉起收银台。')
    elif args.action=='live':
        prev=dotenv_values(ENV,interpolate=False)
        require(prev.get('WX_PAY_ENABLED')=='1' and prev.get('SMS_MODE')=='allowlist',
                '请先完成短信与支付白名单联调')
        require(input('真实收款、回调、短信和资质均已验收？输入 LIVE 开放公众访问 ').strip()=='LIVE','已取消')
        update({'SMS_MODE':'live','WX_PAY_TEST_ONLY':'0'})
    elif args.action=='stop-pay':
        update({'WX_PAY_ENABLED':'0'})
    elif args.action=='stop-sms':
        update({'SMS_MODE':'off'})
    print('请按指南执行检查并重启 Web 服务。')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,zipfile.BadZipFile,TypeError) as e:
        raise SystemExit('配置未完成，请检查文件、格式、权限和证书类型。'+type(e).__name__) from None
