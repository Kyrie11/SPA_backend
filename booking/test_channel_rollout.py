"""覆盖服务器日志中的两种回归，保留服务器原 test_rollout.py。"""
import json
import os
from unittest.mock import patch
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from . import auth, cloud_sms
from .models import Challenge, Token


@patch.dict(os.environ, SMS_MODE='allowlist', SMS_ALLOWLIST='13800000000',
            SMS_SIGN='offline', SMS_TEMPLATE='100001', ALIBABA_CLOUD_ACCESS_KEY_ID='offline',
            ALIBABA_CLOUD_ACCESS_KEY_SECRET='offline')
class RolloutTests(TestCase):
    number = '13800000000'
    identity = (number, 'offline-user')

    def test_legacy_session_cannot_place_order_during_pilot(self):
        with self.assertRaises(auth.Problem) as ctx:
            auth.allow_checkout('13800000001')
        self.assertEqual(ctx.exception.status, 403)
        auth.allow_checkout(self.number)

    def test_sending_is_not_expired_or_usable(self):
        def in_flight(phone, out_id):
            call_command('reconcile')
            c = Challenge.objects.get(pk=phone)
            self.assertEqual(c.digest, 'sending:'+out_id)
            self.assertGreater(c.expires, timezone.now())
            with self.assertRaises(auth.Problem):
                auth.authenticate({'phone':phone,'code':'012345'},'local')
        with patch.object(auth,'identity',return_value=self.identity), \
                patch('booking.pnvs.send',side_effect=in_flight), patch('booking.pnvs.verify') as verify:
            self.assertTrue(auth.send({'phone':self.number},'local')['sent'])
            verify.assert_not_called()
            self.assertTrue(Challenge.objects.get().digest.startswith('pn1:'))

    def test_old_sender_cannot_replace_newer_attempt(self):
        def supersede(phone, out_id):
            Challenge.objects.filter(pk=phone).update(digest='sending:other')
        with patch.object(auth,'identity',return_value=self.identity), \
                patch('booking.pnvs.send',side_effect=supersede), self.assertRaises(auth.Problem):
            auth.send({'phone':self.number},'local')
        self.assertEqual(Challenge.objects.get().digest, 'sending:other')

    @patch.dict(os.environ, SMS_PROVIDER='sms', SMS_TEMPLATE='SMS_123456')
    def test_sms_send_login_and_replay(self):
        data = {'phone':self.number,'code':'012345'}
        with patch.object(auth,'identity',return_value=self.identity), \
                patch('booking.auth.secrets.randbelow',return_value=12345), \
                patch.object(cloud_sms.Client,'call_api',return_value=dict(statusCode=200,body={'Code':'OK'})) as api:
            self.assertTrue(auth.send(data,'local')['sent'])
            params,req,runtime=api.call_args.args
            self.assertEqual(params.action,'SendSms')
            self.assertFalse(runtime.autoretry)
            self.assertEqual(req.query['PhoneNumbers'],self.number)
            self.assertEqual(json.loads(req.query['TemplateParam']),{'code':'012345'})
            self.assertEqual(Challenge.objects.get().digest,auth.sms_digest(*self.identity,'012345'))
            with self.assertRaises(auth.Problem):
                auth.authenticate(dict(data,code='000000'),'local')
            self.assertIn('token',auth.authenticate(data,'local'))
            with self.assertRaises(auth.Problem):
                auth.authenticate(data,'local')
            self.assertEqual(Token.objects.count(),1)

    @patch.dict(os.environ, SMS_PROVIDER='sms', SMS_TEMPLATE='SMS_123456')
    def test_send_failure_invalidates_challenge(self):
        with patch.object(auth,'identity',return_value=self.identity), \
                patch.object(cloud_sms.Client,'call_api',side_effect=TimeoutError), self.assertRaises(auth.Problem):
            auth.send({'phone':self.number},'local')
        self.assertFalse(Challenge.objects.exists())
