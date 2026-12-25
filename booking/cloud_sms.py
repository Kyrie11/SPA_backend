"""阿里云国内短信 SendSms，仅用于含单个 code 变量的验证码模板。"""
import json
import logging
import os
import re
from alibabacloud_dysmsapi20170525.client import Client
from alibabacloud_dysmsapi20170525.models import SendSmsRequest
from alibabacloud_tea_openapi.utils_models import Config
from darabonba.runtime import RuntimeOptions
from .auth import Problem


def client():
    return Client(Config(
        access_key_id=os.environ['ALIBABA_CLOUD_ACCESS_KEY_ID'],
        access_key_secret=os.environ['ALIBABA_CLOUD_ACCESS_KEY_SECRET'],
        endpoint='dysmsapi.aliyuncs.com', region_id='cn-hangzhou',
    ))


def send(phone, out_id, code):
    request = SendSmsRequest(
        phone_numbers=phone, out_id=out_id, sign_name=os.environ['SMS_SIGN'],
        template_code=os.environ['SMS_TEMPLATE'], template_param=json.dumps({'code': code}),
    )
    try:
        res = client().send_sms_with_options(request, RuntimeOptions(
            connect_timeout=2500, read_timeout=5000, autoretry=False, max_attempts=1))
        if res.status_code == 200 and res.body.code == 'OK':
            return
        error = res.body.code
    except Exception as exc:
        error = getattr(exc, 'code', '')
    if not isinstance(error, str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,80}', error):
        error = '-'
    logging.warning('SendSms failed code=%s', error)
    raise Problem('短信服务未确认，请稍后再试', 502)
