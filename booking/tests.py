from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone as tz
from . import commerce as shop,payments,auth
from .models import Order,Service,Staff,Customer,Coupon,Receipt,Challenge

class BookingTest(TestCase):
    def setUp(self):
        self.u=Customer.objects.create(phone='13800000000',openid='customer1')
        self.v=Customer.objects.create(phone='13800000001',openid='customer2')
        self.s=Service.objects.create(pk='s1',name='测试',price=Decimal('298.00'),minutes=60)
        Staff.objects.create(pk='t01',name='测试')
        self.c=Coupon.objects.create(title='新客',minimum=0,amount=100,enabled=True)
        start=(tz.localtime()+timedelta(days=1)).replace(hour=11,minute=0,second=0,microsecond=0)
        self.d=dict(staffId='t01',serviceId='s1',requestId='abcdefgh',quantity=1,expectedCents=22200,couponId=self.c.pk,start=int(start.timestamp()*1000),address=dict(city='宁波市',district='海曙区',detail='示例地址一号',name='测试',phone=self.u.phone))
    def paid(self,o):
        return dict(mchid='123',appid='test-app',trade_state='SUCCESS',transaction_id='tx1',out_trade_no=o.pk,payer={'openid':self.u.openid},amount=dict(currency='CNY',total=o.total))
    def test_price_and_slots(self):
        with self.assertRaises(auth.Problem):shop.create(self.u.pk,dict(self.d,expectedCents=1))
        o=shop.create(self.u.pk,self.d);self.assertEqual(o.total,22200)
        self.assertEqual(o.pk,shop.create(self.u.pk,self.d).pk)
        with self.assertRaises(auth.Problem):shop.create(self.v.pk,self.d)
        with self.assertRaises(auth.Problem):payments.reconcile(o.pk,self.v.pk,True)
        payments.reconcile(o.pk,self.u.pk,True);shop.create(self.v.pk,self.d)
    def test_payment(self):
        o=shop.create(self.u.pk,self.d);o.attempted=tz.now();o.save();d=self.paid(o)
        with self.assertRaises(auth.Problem):payments.accept(dict(d,amount={'currency':'CNY','total':1}),'bad')
        payments.accept(d,'n1');payments.accept(d,'n1');self.assertEqual(Receipt.objects.count(),1)
        self.u.refresh_from_db();self.assertTrue(self.u.first_paid);self.assertEqual(len(shop.choices(self.u,self.d)[1]),1)
        self.assertEqual(payments.reconcile(o.pk,self.u.pk,True).status,'booked')
    def test_price_lock(self):
        o=shop.create(self.u.pk,self.d);self.s.price=Decimal('500');self.s.save();o.refresh_from_db();self.assertEqual(o.total,22200)
    def test_coupons(self):
        self.u.member=True;self.u.save();self.assertEqual(shop.choices(self.u,self.d)[1][0]['quote']['cents'],20710)
        self.c.target=self.v;self.c.save();self.assertEqual(len(shop.choices(self.u,self.d)[1]),1)
    def test_no_release_on_failure(self):
        o=shop.create(self.u.pk,self.d);o.attempted=tz.now();o.prepay='fake';o.save()
        with patch('booking.wechat.query',side_effect=auth.Problem('network')):
            with self.assertRaises(auth.Problem):payments.reconcile(o.pk,self.u.pk,True)
        o.refresh_from_db();self.assertEqual(o.status,'pending')
    @patch.dict('os.environ',SMS_MODE='live',SMS_SIGN='test',SMS_TEMPLATE='100001',
                ALIBABA_CLOUD_ACCESS_KEY_ID='test',ALIBABA_CLOUD_ACCESS_KEY_SECRET='test')
    def test_otp_once(self):
        p=self.u.phone;oid=self.u.openid
        Challenge.objects.create(phone=p,owner=auth.digest('owner',oid),expires=tz.now()+timedelta(minutes=5),digest='pn1:offline-test')
        with patch('booking.auth.identity',return_value=(p,oid)),patch('booking.pnvs.verify',side_effect=[False,True]) as verify:
            with self.assertRaises(auth.Problem):auth.authenticate({'phone':p,'code':'999999'},'local')
            self.assertEqual(Challenge.objects.get().attempts,1)
            self.assertIn('token',auth.authenticate({'phone':p,'code':'003212'},'local'))
            with self.assertRaises(auth.Problem):auth.authenticate({'phone':p,'code':'003212'},'local')
            self.assertEqual(verify.call_count,2)
    def test_unauthorized(self):
        self.assertEqual(self.client.get('/api/orders').status_code,401)
        self.assertEqual(self.client.post('/api/pay/notify',{},content_type='application/json').status_code,400)
    def test_dashboard(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_superuser('operator','x@example.com','offline-test-pass'))
        self.assertContains(self.client.get('/admin/'),'今日确认收款')
