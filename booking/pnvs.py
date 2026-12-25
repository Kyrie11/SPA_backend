"""阿里云号码认证。验证码只由云端生成和裁决，不记录请求或验证码。"""
import json
import logging
import os
import re

from alibabacloud_dypnsapi20170525.client import Client
from alibabacloud_dypnsapi20170525.models import (
    SendSmsVerifyCodeRequest, CheckSmsVerifyCodeRequest,
)
from alibabacloud_tea_openapi.utils_models import Config
from darabonba.runtime import RuntimeOptions

from .auth import need, Problem


def provider():
    name = os.getenv('SMS_PROVIDER', 'pnvs')
    need(name in ('pnvs', 'sms'), '短信产品配置错误', 503)
    return name


def validate(phone=None):
    env = os.environ
    mode = env.get('SMS_MODE', 'off')
    need(mode in ('allowlist', 'live'), '短信登录暂未开放', 503)
    for key in ('ALIBABA_CLOUD_ACCESS_KEY_ID', 'ALIBABA_CLOUD_ACCESS_KEY_SECRET',
                'SMS_SIGN', 'SMS_TEMPLATE'):
        need(env.get(key, '').strip(), '短信服务配置不完整', 503)
    need(len(env.get('SMS_SCHEME', '')) <= 20 and
         re.fullmatch(r'[1-9][0-9]{0,6}', env.get('SMS_DAILY_LIMIT', '300')),
         '短信方案或每日限额配置有误', 503)
    if provider() == 'sms':
        need(re.fullmatch('SMS_[0-9]+', env['SMS_TEMPLATE']), '普通短信需审核通过的 SMS_ 模板', 503)
    else:
        need(not env['SMS_TEMPLATE'].startswith('SMS_'), '请使用号码认证模板', 503)
    if mode == 'allowlist':
        allowed = {v.strip() for v in env.get('SMS_ALLOWLIST', '').split(',') if v.strip()}
        need(allowed and all(re.fullmatch('1[3-9][0-9]{9}', v) for v in allowed),
             '请在服务端设置完整的短信测试号码', 503)
        need(phone is None or phone in allowed, '当前仅向指定测试号码开放', 403)


def client():
    env = os.environ
    return Client(Config(
        access_key_id=env['ALIBABA_CLOUD_ACCESS_KEY_ID'],
        access_key_secret=env['ALIBABA_CLOUD_ACCESS_KEY_SECRET'],
        endpoint='dypnsapi.aliyuncs.com', region_id='cn-hangzhou',
    ))


def _call(action, request):
    try:
        execute = getattr(client(), action + '_with_options')
        response = execute(request, RuntimeOptions(connect_timeout=2500, read_timeout=5000,
                                                   autoretry=False, max_attempts=1))
        body = response.body
        if response.status_code == 200 and body.success is True and body.code == 'OK':
            return body.model
        logging.warning('PNVS %s status=%s requestId=%s', action, body.code, body.request_id)
    except Exception as exc:
        # SDK 异常的完整字符串可能包含手机号或请求 URL。
        error_code = getattr(exc, 'code', '')
        if not isinstance(error_code, str) or not re.fullmatch('[a-zA-Z0-9_.-]{1,80}', error_code):
            error_code = '-'
        logging.warning('PNVS %s error=%s code=%s', action, type(exc).__name__, error_code)
    raise Problem('短信服务未确认，请稍后再试', 502)


def _common(phone, out_id):
    return dict(phone_number=phone, country_code='86', out_id=out_id,
                scheme_name=os.getenv('SMS_SCHEME') or None)


def send(phone, out_id):
    req = SendSmsVerifyCodeRequest(
        **_common(phone, out_id), sign_name=os.environ['SMS_SIGN'],
        template_code=os.environ['SMS_TEMPLATE'],
        template_param=json.dumps({'code': '##code##', 'min': '5'}),
        code_type=1, code_length=6, valid_time=300, interval=60,
        duplicate_policy=1, return_verify_code=False,
    )
    _call('send_sms_verify_code', req)


def verify(phone, out_id, code):
    req = CheckSmsVerifyCodeRequest(**_common(phone, out_id), verify_code=code)
    result = _call('check_sms_verify_code', req)
    return getattr(result, 'verify_result', None) == 'PASS'
