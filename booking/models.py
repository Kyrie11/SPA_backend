from decimal import Decimal
from django.db import models as m
from django.utils import timezone as tz
from django.core.validators import MinValueValidator,MaxValueValidator
from django.core.exceptions import ValidationError

def yuan(label,low='0.01'):
    return m.DecimalField(label,max_digits=7,decimal_places=2,validators=[MinValueValidator(Decimal(low))])

class Customer(m.Model):
    phone=m.CharField('登录手机号',max_length=11,unique=True)
    openid=m.CharField('微信 OpenID',max_length=100,unique=True,db_collation=None)
    username=m.CharField('用户名',max_length=24,blank=True)
    address=m.JSONField('默认地址',null=True,blank=True)
    member=m.BooleanField('会员',default=False)
    joined=m.DateTimeField('注册时间',auto_now_add=True)
    first_paid=m.DateTimeField('首次确认付款',null=True,blank=True)
    def __str__(self):return f'{self.username or "客户"} · {self.phone[:3]}****{self.phone[-4:]}'
    class Meta:verbose_name=verbose_name_plural='客户档案'

class Token(m.Model):
    digest=m.CharField(primary_key=True,max_length=64)
    user=m.ForeignKey(Customer,on_delete=m.CASCADE)
    expires=m.DateTimeField(db_index=True)

class Challenge(m.Model):
    phone=m.CharField(max_length=11,primary_key=True)
    digest=m.CharField(max_length=64)
    owner=m.CharField(max_length=64)
    attempts=m.PositiveSmallIntegerField(default=0)
    expires=m.DateTimeField(db_index=True)

class Quota(m.Model):
    key=m.CharField(primary_key=True,max_length=64)
    until=m.DateTimeField(db_index=True)
    used=m.PositiveIntegerField(default=0)

class Service(m.Model):
    id=m.CharField('项目编号',primary_key=True,max_length=12)
    name=m.CharField('名称',max_length=32)
    minutes=m.PositiveSmallIntegerField('分钟',validators=[MinValueValidator(10),MaxValueValidator(240)])
    price=yuan('单价（元）')
    enabled=m.BooleanField('上架',default=True)
    def __str__(self):return self.name
    class Meta:verbose_name=verbose_name_plural='服务与价格'

class Staff(m.Model):
    id=m.CharField('技师编号',primary_key=True,max_length=12)
    name=m.CharField('姓名',max_length=24)
    enabled=m.BooleanField('可预约',default=True)
    def __str__(self):return self.name
    class Meta:verbose_name=verbose_name_plural='技师排班开关'

class Coupon(m.Model):
    title=m.CharField('首单券名称',max_length=24)
    amount=yuan('抵扣（元）')
    minimum=yuan('折前服务费满（元）','0')
    target=m.ForeignKey(Customer,on_delete=m.PROTECT,null=True,blank=True,verbose_name='指定新客（留空为全部新客）')
    starts=m.DateTimeField('生效时间',default=tz.now)
    ends=m.DateTimeField('截止时间（不含）',null=True,blank=True)
    enabled=m.BooleanField('启用',default=False)
    def clean(self):
        if self.ends and self.starts and self.ends<=self.starts:raise ValidationError('结束时间必须晚于开始时间')
    def __str__(self):return self.title
    class Meta:verbose_name=verbose_name_plural='首单优惠券'

class Order(m.Model):
    STATES=[('pending','待支付'),('booked','已支付待服务'),('done','已完成'),('cancelled','已取消'),('expired','已超时')]
    id=m.CharField('商户订单号',primary_key=True,max_length=32)
    user=m.ForeignKey(Customer,on_delete=m.PROTECT,verbose_name='客户')
    request_id=m.CharField('提交标识',max_length=64)
    service=m.ForeignKey(Service,on_delete=m.PROTECT,verbose_name='项目')
    staff=m.ForeignKey(Staff,on_delete=m.PROTECT,verbose_name='技师')
    service_name=m.CharField('项目快照',max_length=32)
    staff_name=m.CharField('技师快照',max_length=24)
    unit=m.PositiveIntegerField('单价（分）')
    quantity=m.PositiveSmallIntegerField('数量')
    start=m.DateTimeField('开始')
    end=m.DateTimeField('结束')
    address=m.JSONField('联系与定位快照')
    note=m.CharField('备注',max_length=150,blank=True)
    coupon=m.ForeignKey(Coupon,on_delete=m.PROTECT,null=True,blank=True,verbose_name='券规则')
    coupon_name=m.CharField('券名快照',max_length=24,blank=True)
    quote=m.JSONField('费用快照')
    total=m.PositiveIntegerField('应付（分）')
    status=m.CharField('状态',max_length=12,choices=STATES,default='pending')
    created=m.DateTimeField('下单时间',default=tz.now,db_index=True)
    deadline=m.DateTimeField('付款截止')
    attempted=m.DateTimeField('预下单尝试',null=True,blank=True)
    prepay=m.CharField(max_length=128,blank=True)
    transaction_id=m.CharField('微信支付交易号',max_length=64,unique=True,null=True,blank=True)
    paid_at=m.DateTimeField('确认收款时间',null=True,blank=True)
    def __str__(self):return self.pk
    class Meta:
        verbose_name=verbose_name_plural='全部订单'
        constraints=[m.UniqueConstraint(fields=['user','request_id'],name='customer_once'),m.CheckConstraint(condition=m.Q(total__gte=1),name='positive_total')]
        indexes=[m.Index(fields=['user','status']),m.Index(fields=['staff','status','start']),m.Index(fields=['status','deadline'])]

class Receipt(m.Model):
    order=m.OneToOneField(Order,on_delete=m.PROTECT,verbose_name='订单')
    channel=m.CharField('确认来源',max_length=12)
    notice=m.CharField('微信通知 ID',max_length=80,null=True,unique=True,blank=True)
    created=m.DateTimeField('入账时间',auto_now_add=True)
    class Meta:verbose_name=verbose_name_plural='支付确认记录'
    def __str__(self):return self.order_id
