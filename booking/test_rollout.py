from unittest.mock import patch
import os
from types import SimpleNamespace
from datetime import timedelta
from django.test import TestCase, override_settings
from django.utils.timezone import now
from . import auth, wechat
from .models import Challenge


class StagedChannels(TestCase):
    def test_legacy_session_cannot_place_order_during_pilot(self):
        with patch.dict(os.environ, WX_PAY_SCOPE='allowlist', SMS_ALLOWLIST='13800000001'):
            auth.allow_checkout('13800000001')
            with self.assertRaises(auth.Problem):
                auth.allow_checkout('13800000002')
        with patch.dict(os.environ, WX_PAY_SCOPE='live'):
            auth.allow_checkout('13800000002')

    def test_sending_is_not_expired_or_usable(self):
        number='13800000001'
        def simulated_send(phone, out_id):
            Challenge.objects.filter(expires__lt=now()).delete()
            self.assertEqual(Challenge.objects.get(pk=phone).digest, 'sending:'+out_id)
            self.assertFalse(Challenge.objects.filter(digest__startswith='pn1:').exists())
        with patch('booking.pnvs.validate'), patch('booking.auth.identity',return_value=(number,'example-openid')), patch('booking.pnvs.send',side_effect=simulated_send):
            self.assertTrue(auth.send({'phone':number},'local')['sent'])
        self.assertTrue(Challenge.objects.get(pk=number).digest.startswith('pn1:'))

    @override_settings(API_DOMAIN='shuqingjz.cn')
    def test_prepay_notify_url(self):
        o=SimpleNamespace(pk='SH'+'A'*28,total=22200,service_name='示例',deadline=now()+timedelta(minutes=15),user=SimpleNamespace(openid='offline-only'))
        with patch.dict(os.environ,WX_APPID='offline-app',WX_MCH_ID='123'),patch('booking.wechat.call',return_value={'prepay_id':'offline'}) as call:
            self.assertEqual(wechat.prepay(o),'offline')
            self.assertEqual(call.call_args.args[2]['notify_url'],'https://shuqingjz.cn/api/pay/notify')
