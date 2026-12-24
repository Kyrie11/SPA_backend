from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.utils import timezone as tz
from datetime import timedelta
from booking.models import Order,Token,Challenge,Quota
from booking.payments import reconcile
class Command(BaseCommand):
    help='超时关单、漏回调补查与过期数据清理，仅允许单实例'
    def handle(self,*args,**kwargs):
        now=tz.now()
        pending=Order.objects.filter(status='pending')
        for no in pending.filter(deadline__lte=now).order_by('deadline').values_list('pk',flat=True).iterator(chunk_size=100):
            try:reconcile(no)
            except Exception as e:self.stderr.write('待人工核查 '+no+' '+type(e).__name__)
        for no in pending.filter(deadline__gt=now,attempted__lte=now-timedelta(minutes=1)).values_list('pk',flat=True).iterator(chunk_size=100):
            try:reconcile(no)
            except Exception as e:self.stderr.write('待补查 '+no+' '+type(e).__name__)
        Token.objects.filter(expires__lt=now).delete();Challenge.objects.filter(expires__lt=now).delete();Quota.objects.filter(until__lt=now-timedelta(days=1)).delete();call_command('clearsessions')
