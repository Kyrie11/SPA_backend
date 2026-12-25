import os
from datetime import timedelta
from django.utils import timezone as tz
from django.db import transaction
from .models import Customer,Order,Receipt
from .auth import need
from . import wechat as wx

def locked(no,uid=None):
    q=Order.objects.select_for_update().filter(pk=no)
    if uid is not None:q=q.filter(user_id=uid)
    o=q.first();need(o,'订单不存在',404);return o

def prepare(no,uid):
    wx.keys()
    # 调外部接口前提交尝试标记；即使进程中断，定时任务也会先查微信再处理。
    with transaction.atomic():
        o=locked(no,uid)
        if o.status in ('booked','done'):return {}
        need(o.status=='pending' and tz.now()<o.deadline,'订单已关闭或过期',409)
        if not o.prepay:
            need(o.deadline>tz.now()+timedelta(seconds=65),'付款窗口不足，请取消后重新下单',409)
            o.attempted=tz.now();o.save(update_fields=['attempted'])
    with transaction.atomic():
        o=locked(no,uid)
        if o.status in ('booked','done'):return {}
        need(o.status=='pending' and tz.now()<o.deadline,'订单状态已更新',409)
        # 恢复已调起的订单先查询，避免漏通知后再次打开收银台。
        if o.prepay:
            d=wx.query(o)
            need(d,'暂时无法确认原支付单，请稍后查单',409)
            check(o,d)
            if d.get('trade_state')=='SUCCESS':
                settle(o,d)
                return {}
            need(d.get('trade_state')=='NOTPAY','支付状态有变化，请先查单',409)
        else:
            o.prepay=wx.prepay(o)
            o.save(update_fields=['prepay'])
        return wx.arguments(o.prepay)

def check(o,d):
    need(d.get('out_trade_no')==o.pk and d.get('mchid')==os.environ['WX_MCH_ID'] and d.get('appid')==os.environ['WX_APPID'],'支付主体不匹配',409)

def settle(o,d,notice=None):
    # 调用方必须持有该订单的行锁。
    check(o,d);a=d.get('amount') or {};tx=d.get('transaction_id')
    need(d.get('trade_state')=='SUCCESS' and a.get('currency')=='CNY' and type(a.get('total')) is int and a['total']==o.total and isinstance(tx,str) and 0<len(tx)<=64 and (d.get('payer') or {}).get('openid')==o.user.openid,'支付金额或付款人不匹配',409)
    if o.status in ('booked','done'):
        need(o.transaction_id==tx,'交易冲突',409);return o
    need(o.status=='pending','订单状态异常，需人工对账',409)
    u=Customer.objects.select_for_update().get(pk=o.user_id)
    now=tz.now()
    if not u.first_paid:u.first_paid=now;u.save(update_fields=['first_paid'])
    o.transaction_id=tx;o.paid_at=now;o.status='booked';o.save(update_fields=['transaction_id','paid_at','status'])
    Receipt.objects.create(order=o,channel='notify' if notice else 'query',notice=notice)
    return o

@transaction.atomic
def accept(d,notice):
    o=locked(d['out_trade_no'])
    need(o.pk==d['out_trade_no'] and (o.attempted or o.transaction_id),'未提交过支付的订单',409)
    return settle(o,d,notice)

@transaction.atomic
def reconcile(no,uid=None,cancel=False):
    o=locked(no,uid)
    if o.status!='pending':return o
    expired=tz.now()>=o.deadline
    closing=cancel or expired
    if o.attempted:
        d=wx.query(o)
        if d is None:
            # 已有可用预支付单时不依据「不存在」释放，避免误判；无预支付单也留缓冲。
            need(not o.prepay and tz.now()-o.attempted>timedelta(seconds=60),'预支付确认中，请稍后再试',409)
        else:
            check(o,d);state=d.get('trade_state')
            if state=='SUCCESS':return settle(o,d)
            if state=='CLOSED':closing=True
            elif state=='NOTPAY' and closing:wx.close(o)
            elif state!='NOTPAY':
                need(False,'支付状态暂未确认，请稍后查单或联系客服',409)
    if closing:
        o.status='expired' if expired else 'cancelled';o.save(update_fields=['status'])
    return o
