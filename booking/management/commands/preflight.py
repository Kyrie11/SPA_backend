from django.core.management.base import BaseCommand,CommandError
from django.conf import settings
from booking.wechat import keys
import os,re
class Command(BaseCommand):
    help='离线检查配置，不会扣款或发短信'
    def handle(self,*args,**kwargs):
        for k in 'WX_APPID WX_APP_SECRET WX_MCH_ID WX_SERIAL WX_PUBLIC_ID WX_PRIVATE_PATH WX_PUBLIC_PATH WX_V3_KEY ALIBABA_CLOUD_ACCESS_KEY_ID ALIBABA_CLOUD_ACCESS_KEY_SECRET SMS_SIGN SMS_TEMPLATE'.split():
            if not os.getenv(k):raise CommandError('未配置 '+k)
        if len(settings.SECRET_KEY)<50 or 'example.com' in settings.DOMAIN:raise CommandError('请修改域名和 Django 密钥')
        try:
            keys()
            from alibabacloud_dysmsapi20170525.client import Client
            from alibabacloud_tea_util.models import RuntimeOptions
            from alibabacloud_tea_openapi.models import Config
        except Exception as e:raise CommandError('证书或 SDK 配置异常：'+type(e).__name__) from None
        self.stdout.write('本地文件和必要字段已读取，未验证商户绑定、密钥归属或远端权限。')
