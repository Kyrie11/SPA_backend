"""仅在本地构造微信签名报文和阿里云 SDK 响应。无远程调用。"""
import base64
import json
import os
import re
import secrets
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID
from django.test import TestCase, override_settings
from django.utils import timezone as tz
from requests import Response

from . import auth, wechat, pnvs
from .models import Challenge, Customer, Order, Receipt, Token, Staff, Service


@patch.dict(os.environ, SMS_MODE='allowlist', SMS_ALLOWLIST='13800000000',
            SMS_SIGN='恒创联众', SMS_TEMPLATE='100001', SMS_SCHEME='舒禾登录',
            WX_APP_SECRET='offline-only', ALIBABA_CLOUD_ACCESS_KEY_ID='offline',
            ALIBABA_CLOUD_ACCESS_KEY_SECRET='offline')
class SmsTests(TestCase):
    phone = '13800000000'

    def setUp(self):
        p = patch('booking.auth.requests.get')
        self.login = p.start()
        self.addCleanup(p.stop)
        self.login.return_value.status_code = 200
        self.login.return_value.json.return_value = dict(openid='openid-test-1')
        p = patch.object(pnvs.Client, 'call_api')
        self.sdk = p.start()
        self.addCleanup(p.stop)
        self.sdk.side_effect = self.respond
        self.result = 'PASS'

    def respond(self, params, req, runtime):
        self.assertFalse(runtime.autoretry)
        q = req.query
        self.assertEqual(q['PhoneNumber'], self.phone)
        self.assertEqual(q['SchemeName'], '舒禾登录')
        if params.action == 'SendSmsVerifyCode':
            self.assertEqual(q['TemplateCode'], '100001')
            self.assertEqual(json.loads(q['TemplateParam']), dict(code='##code##', min='5'))
            self.assertEqual(str(q['CodeLength']), '6')
            self.assertEqual(str(q['ReturnVerifyCode']).lower(), 'false')
            self.ref = q['OutId']
            model = dict(OutId=self.ref, BizId='offline')
        else:
            self.assertEqual(params.action, 'CheckSmsVerifyCode')
            self.assertEqual(q['VerifyCode'], '012345')
            self.assertEqual(q['OutId'], self.ref)
            model = dict(VerifyResult=self.result)
        return dict(statusCode=200, body=dict(Success=True, Code='OK', Model=model))

    def post(self, verify=False, phone=None):
        data = dict(phone=phone or self.phone, wxCode=secrets.token_hex(8))
        if verify:
            data['code'] = '012345'
        return self.client.post('/api/login' if verify else '/api/sms', data,
                                content_type='application/json')

    def test_sdk_login_replay_and_session(self):
        sent = self.post()
        self.assertEqual(sent.status_code, 200, sent.content)
        self.assertNotIn('code', sent.json())
        self.assertEqual(self.post().status_code, 429)
        self.assertNotIn('012345', Challenge.objects.get().digest)
        self.result = 'UNKNOWN'
        self.assertEqual(self.post(True).status_code, 403)
        self.assertFalse(Token.objects.exists())
        self.result = 'PASS'
        token = self.post(True).json()['token']
        self.assertEqual(self.client.get('/api/profile', HTTP_AUTHORIZATION='Bearer '+token).status_code, 200)
        self.assertEqual(self.post(True).status_code, 403)
        self.assertEqual(self.sdk.call_count, 3)
        self.assertEqual(Customer.objects.count(), 1)

    def test_owner_allowlist_attempts(self):
        self.assertEqual(self.post(phone='13900000000').status_code, 403)
        self.login.assert_not_called()
        self.assertEqual(self.post().status_code, 200)
        self.login.return_value.json.return_value = dict(openid='different-openid')
        self.assertEqual(self.post(True).status_code, 403)
        self.login.return_value.json.return_value = dict(openid='openid-test-1')
        self.result = 'FAIL'
        for _ in range(5):
            self.assertEqual(self.post(True).status_code, 403)
        self.result = 'PASS'
        self.assertEqual(self.post(True).status_code, 403)
        self.assertEqual(self.sdk.call_count, 6)
        self.assertFalse(Token.objects.exists())

    def test_timeout_never_issues_session(self):
        self.sdk.side_effect = TimeoutError('do not expose')
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(b'do not expose', response.content)
        self.assertEqual(self.post(True).status_code, 403)
        self.assertFalse(Token.objects.exists())

    def test_expired(self):
        self.assertEqual(self.post().status_code, 200)
        Challenge.objects.update(expires=tz.now()-timedelta(seconds=1))
        self.assertEqual(self.post(True).status_code, 403)
        self.assertEqual(self.sdk.call_count, 1)


@override_settings(API_DOMAIN='api.shuhe.invalidcn')
class MerchantTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.merchant = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.platform = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = serialization.Encoding.PEM
        (folder/'key').write_bytes(self.merchant.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        (folder/'pub').write_bytes(self.platform.public_key().public_bytes(
            pem, serialization.PublicFormat.SubjectPublicKeyInfo))
        cn = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '123')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(cn).issuer_name(cn)
                .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
                .public_key(self.merchant.public_key()).serial_number(0xABC)
                .sign(self.merchant, hashes.SHA256()))
        (folder/'cert').write_bytes(cert.public_bytes(pem))
        self.key = secrets.token_hex(16)
        env = patch.dict(os.environ, WX_APPID='wx'+'1'*16, WX_MCH_ID='123',
                         WX_PRIVATE_PATH=str(folder/'key'), WX_CERT_PATH=str(folder/'cert'),
                         WX_PUBLIC_PATH=str(folder/'pub'), WX_SERIAL='', WX_V3_KEY=self.key,
                         WX_PUBLIC_ID='PUB_KEY_ID_123', WX_PAY_ENABLED='1')
        env.start()
        self.addCleanup(env.stop)
        wechat.credentials.cache_clear()
        self.addCleanup(wechat.credentials.cache_clear)
        self.user = Customer.objects.create(phone='13800000000', openid='openid-test')
        Token.objects.create(digest=auth.digest('session','offline'),user=self.user,
                             expires=tz.now()+timedelta(hours=1))
        Service.objects.create(id='s1', price=298, name='按摩', minutes=60)
        Staff.objects.create(id='t01', name='技师')
        start = (tz.localtime()+timedelta(days=1)).replace(hour=11,minute=0,second=0,microsecond=0)
        self.fields = dict(staffId='t01', serviceId='s1', quantity=1, expectedCents=32200,
                           start=int(start.timestamp()*1000), requestId='offline-001',
                           address=dict(city='宁波市', district='海曙区', name='测试',
                                        phone=self.user.phone, detail='测试地址一号'))
        self.state = 'NOTPAY'
        p = patch('booking.wechat.requests.request', side_effect=self.transport)
        self.remote = p.start()
        self.addCleanup(p.stop)

    def post(self, action='', data=None):
        url = '/api/orders'+('/'+self.no+'/'+action if action else '')
        return self.client.post(url, data or {}, content_type='application/json',
                                HTTP_AUTHORIZATION='Bearer offline')

    def trade(self):
        return dict(out_trade_no=self.no, trade_state=self.state, transaction_id='tx-offline',
                    appid=os.environ['WX_APPID'], mchid='123', payer=dict(openid=self.user.openid),
                    amount=dict(total=32200,currency='CNY'))

    def signed(self, body):
        stamp = str(int(time.time()))
        sig = self.platform.sign((stamp+'\nabc\n').encode()+body+b'\n',padding.PKCS1v15(),hashes.SHA256())
        return {'Wechatpay-Serial':'PUB_KEY_ID_123','Wechatpay-Timestamp':stamp,
                'Wechatpay-Nonce':'abc','Wechatpay-Signature':base64.b64encode(sig).decode()}

    def transport(self, method, url, headers, data, **kwargs):
        host = 'https://api.mch.weixin.qq.com'
        self.assertTrue(url.startswith(host+'/v3/pay/transactions/'))
        parts = dict(re.findall(r'(\w+)="([^"]+)"', headers['Authorization']))
        self.assertEqual(parts['serial_no'], 'ABC')
        message = '\n'.join([method,url[len(host):],parts['timestamp'],parts['nonce_str'],'']).encode()+data+b'\n'
        self.merchant.public_key().verify(base64.b64decode(parts['signature']),message,
                                          padding.PKCS1v15(),hashes.SHA256())
        response = Response()
        response.status_code = 200
        if url.endswith('/jsapi'):
            req = json.loads(data)
            self.assertEqual(req['amount'], self.trade()['amount'])
            self.assertEqual(req['out_trade_no'], self.no)
            self.assertEqual(req['notify_url'], 'https://api.shuhe.invalidcn/api/pay/notify')
            response._content = b'{"prepay_id":"offline-prepay"}'
        elif url.endswith('/close'):
            response.status_code = 204
            response._content = b''
        else:
            self.assertEqual(method,'GET')
            self.assertTrue(url.endswith('/'+self.no+'?mchid=123'))
            response._content = json.dumps(self.trade()).encode()
        response.headers.update(self.signed(response.content))
        return response

    def begin(self):
        self.no = self.post(data=self.fields).json()['id']
        result = self.post('pay')
        self.assertEqual(result.status_code,200,result.content)
        args = result.json()
        self.assertEqual(args['appId'],os.environ['WX_APPID'])
        self.assertEqual(args['package'],'prepay_id=offline-prepay')
        message = '\n'.join([args[k] for k in ('appId','timeStamp','nonceStr','package')]+[''])
        self.merchant.public_key().verify(base64.b64decode(args['paySign']),message.encode(),
                                          padding.PKCS1v15(),hashes.SHA256())

    def notice(self, **updates):
        trade = dict(self.trade(),**updates)
        nonce = secrets.token_hex(6)
        enc = AESGCM(self.key.encode()).encrypt(nonce.encode(),json.dumps(trade).encode(),b'transaction')
        doc = dict(id='notice1',event_type='TRANSACTION.SUCCESS',resource=dict(
            algorithm='AEAD_AES_256_GCM', original_type='transaction',associated_data='transaction',
            nonce=nonce,ciphertext=base64.b64encode(enc).decode()))
        body = json.dumps(doc).encode()
        return self.client.post('/api/pay/notify',body,content_type='application/json',
                                headers=self.signed(body))

    def test_signed_callback_duplicate_and_tampered_fields(self):
        self.begin()
        self.state='SUCCESS'
        for change in [dict(mchid='999'),dict(appid='wrong'),dict(payer=dict(openid='other')),
                       dict(amount=dict(total=1,currency='CNY'))]:
            self.assertEqual(self.notice(**change).status_code,500)
        self.assertFalse(Receipt.objects.exists())
        self.assertEqual(self.notice().status_code,204)
        self.assertEqual(self.notice().status_code,204)
        self.assertEqual(Receipt.objects.get().channel,'notify')
        self.assertEqual(self.post('sync').json()['status'],'booked')
        self.assertEqual(self.post('pay').json(),{})

    def test_lost_callback_continue_checks_before_cashier(self):
        self.begin()
        self.state='SUCCESS'
        self.assertEqual(self.post('pay').json(),{})
        self.assertEqual(self.notice().status_code,204)
        self.assertEqual(Receipt.objects.get().channel,'query')
        self.assertEqual(self.post('cancel').json()['status'],'booked')

    def test_signed_close_and_lookup(self):
        self.begin()
        self.assertEqual(self.post('sync').json()['status'],'pending')
        self.assertEqual(self.post('cancel').json()['status'],'cancelled')
        self.assertEqual(self.remote.call_count,4)

    def test_unknown_signed_result_keeps_slot(self):
        self.begin()
        self.state='USERPAYING'
        self.assertEqual(self.post('cancel').status_code,409)
        self.assertEqual(Order.objects.get().status,'pending')

    def test_config_gate(self):
        with override_settings(API_DOMAIN='123.57.250.1'):
            self.assertEqual(self.post(data=self.fields).status_code,503)
        with patch.dict(os.environ,WX_SERIAL='FFFF'):
            self.assertEqual(self.post(data=self.fields).status_code,503)
        with patch.dict(os.environ,WX_PAY_ENABLED='0'):
            self.assertEqual(self.post(data=self.fields).status_code,503)
        self.assertFalse(Order.objects.exists())
        self.remote.assert_not_called()

    def test_expired_timer(self):
        from django.core.management import call_command
        self.begin()
        Order.objects.update(deadline=tz.now()-timedelta(minutes=1))
        call_command('reconcile')
        self.assertEqual(Order.objects.get().status,'expired')
        self.assertEqual(self.remote.call_count,3)

    def test_expired_but_paid_timer(self):
        from django.core.management import call_command
        self.begin()
        self.state='SUCCESS'
        Order.objects.update(deadline=tz.now()-timedelta(minutes=1))
        call_command('reconcile')
        self.assertEqual(Order.objects.get().status,'booked')
        self.assertEqual(Receipt.objects.get().channel,'query')

    def test_unsigned_query_does_not_cancel_or_book(self):
        self.begin()
        self.state='SUCCESS'
        with patch.object(self,'signed',return_value={}):
            self.assertEqual(self.post('cancel').status_code,502)
        self.assertEqual(Order.objects.get().status,'pending')
        self.assertFalse(Receipt.objects.exists())

    @patch.dict(os.environ, WX_PAY_TEST_ONLY='1', SMS_ALLOWLIST='13900000000')
    def test_restrict_existing_session_and_leave_callback_open(self):
        self.assertEqual(self.post(data=self.fields).status_code,403)
        self.assertFalse(Order.objects.exists())
        with patch.dict(os.environ, SMS_ALLOWLIST=self.user.phone):
            self.begin()
        self.assertEqual(self.post('pay').status_code,403)
        self.state='SUCCESS'
        with patch.dict(os.environ, WX_PAY_ENABLED='0'):
            self.assertEqual(self.notice().status_code,204)
            self.assertEqual(self.post('sync').json()['status'],'booked')
