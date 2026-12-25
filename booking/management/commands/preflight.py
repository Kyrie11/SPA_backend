import os
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from booking import wechat, pnvs
from booking.auth import Problem


class Command(BaseCommand):
    help = '离线检查，不向微信或阿里云发送请求'

    def add_arguments(self, parser):
        parser.add_argument('--only', choices=('sms', 'pay', 'all'), default='all')
        parser.add_argument('--live', action='store_true', help='要求所选通道已对外开放')

    def handle(self, *args, **options):
        pay = options['only'] != 'sms'
        sms = options['only'] != 'pay'
        errors = []
        env = os.environ
        required = ['WX_APPID', 'WX_APP_SECRET']
        if pay:
            required.extend('WX_MCH_ID WX_CERT_PATH WX_PRIVATE_PATH WX_PUBLIC_PATH WX_PUBLIC_ID WX_V3_KEY'.split())
        if sms:
            required.extend('ALIBABA_CLOUD_ACCESS_KEY_ID ALIBABA_CLOUD_ACCESS_KEY_SECRET SMS_SIGN SMS_TEMPLATE'.split())
        for k in required:
            if not env.get(k, '').strip():
                errors.append('缺少 '+k)
        if len(settings.SECRET_KEY) < 50:
            errors.append('请使用强随机 DJANGO_SECRET_KEY')
        if not re.fullmatch('wx[0-9a-fA-F]{16}', env.get('WX_APPID', '')):
            errors.append('WX_APPID 格式不正确')
        for file in [settings.ENV_FILE] + ([env.get('WX_PRIVATE_PATH')] if pay else []):
            if file and Path(file).exists() and Path(file).stat().st_mode & 0o077:
                errors.append('环境文件和商户私钥应仅限所有者读取，检查 chmod 600')
        try:
            host = wechat.api_domain()
            self.stdout.write('API 主机 '+host)
        except Problem as e:
            errors.append(e.message)
        if pay:
            try:
                if not env.get('WX_CERT_PATH'):
                    raise Problem('需要配置商户证书路径',503)
                wechat.keys()
                cert = wechat.credentials()[0]
                self.stdout.write('证书配对通过，到期时间 '+cert.not_valid_after_utc.isoformat())
            except Problem as e:
                errors.append(e.message)
            scope=env.get('WX_PAY_TEST_ONLY','0')
            if scope=='1':
                self.stdout.write('支付范围为测试号码，成功支付将真实扣款')
                if not re.fullmatch(r'1[3-9][0-9]{9}(,1[3-9][0-9]{9})*',env.get('SMS_ALLOWLIST','')):
                    errors.append('支付白名单缺失或格式错误')
                if options['live']:
                    errors.append('支付仍处于白名单模式')
            elif scope!='0':
                errors.append('WX_PAY_TEST_ONLY 格式不正确')
            if env.get('WX_PAY_ENABLED') != '1':
                if options['live']:
                    errors.append('WX_PAY_ENABLED 未开启')
                else:
                    self.stdout.write('注意：新订单和拉起支付开关未开启')
        if sms:
            try:
                pnvs.validate()
                if pnvs.provider() == 'sms':
                    from booking import cloud_sms
                    cloud_sms.client()
                else:
                    pnvs.client()
                self.stdout.write('短信产品 '+pnvs.provider())
                self.stdout.write('短信模式 '+env['SMS_MODE'])
                if options['live'] and env['SMS_MODE'] != 'live':
                    errors.append('短信尚未切换至 live')
            except Problem as e:
                errors.append(e.message)
            except Exception as e:
                errors.append('短信 SDK 初始化失败 '+type(e).__name__)
        if errors:
            raise CommandError('请逐项检查\n- '+'\n- '.join(errors))
        self.stdout.write('离线检查通过。未验证微信公钥归属、远端授权、域名连通性或实际交易。')
