"""在服务器上合并现有配置，凭证不经过命令行、Git 或微信前端。"""
import argparse
import datetime as dt
import getpass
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
    with zipfile.ZipFile(Path(path).expanduser()) as z:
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['domain','sms','pay','live','stop-pay','stop-sms'])
    parser.add_argument('archive',nargs='?',help='新商户 API 证书 ZIP 的路径，仅 pay 使用')
    args=parser.parse_args()
    os.umask(0o077)
    require(not PRIVATE.is_symlink() and PRIVATE.is_dir(),'请先执行 bash deploy/spa.sh init')
    PRIVATE.chmod(0o700)
    base={key:DEFAULTS[key] for key in ('WX_APPID','SPA_API_DOMAIN')}
    if args.action=='domain':
        update(base)
    elif args.action=='sms':
        phone=hidden('输入一个完整的短信测试手机号',r'1[3-9][0-9]{9}')
        update({**base,'WX_APP_SECRET':hidden('新小程序 AppSecret'),
                'ALIBABA_CLOUD_ACCESS_KEY_ID':hidden('专用 RAM AccessKey ID'),
                'ALIBABA_CLOUD_ACCESS_KEY_SECRET':hidden('专用 RAM AccessKey Secret'),
                'SMS_MODE':'allowlist','SMS_ALLOWLIST':phone,
                'SMS_SIGN':DEFAULTS['SMS_SIGN'],'SMS_TEMPLATE':DEFAULTS['SMS_TEMPLATE'],
                'SMS_SCHEME':'','SMS_DAILY_LIMIT':DEFAULTS['SMS_DAILY_LIMIT']})
    elif args.action=='pay':
        require(args.archive,'请提供新商户 API 证书 ZIP 文件路径')
        serial,cert,key=cert_files(args.archive)
        v3=hidden('新 APIv3 密钥',r'[A-Za-z0-9]{32}')
        config=dotenv_values(ENV,interpolate=False)
        allow=config.get('SMS_ALLOWLIST','')
        require(config.get('SMS_MODE')=='allowlist' and re.fullmatch('1[3-9][0-9]{9}',allow),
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
