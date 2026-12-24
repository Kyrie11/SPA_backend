from django.core.management.base import BaseCommand
from booking.models import Service,Staff,Coupon
class Command(BaseCommand):
    help='初始化项目、技师及未启用首单券，不覆盖已改过的价格'
    def handle(self,*args,**kwargs):
        for i,(name,m,p) in enumerate([('乐享舒适SPA',60,298),('古法泰式SPA',70,368),('优享芳香SPA',90,398),('疏经通络SPA',80,468),('尊享日式SPA',100,498)],1):
            Service.objects.get_or_create(pk='s'+str(i),defaults={'name':name,'minutes':m,'price':p})
        for i,name in enumerate('林知夏 苏晚晴 沈清禾 许听澜 叶星遥 顾南栀 温予安 江念初 乔依然'.split(),1):
            Staff.objects.get_or_create(pk=f't{i:02}',defaults={'name':name})
        for n in [100,200]:
            title='新客立减'+str(n)
            if not Coupon.objects.filter(title=title).exists():Coupon.objects.create(title=title,amount=n,minimum=0,enabled=False)
        self.stdout.write('初始化完成；请核对真实服务资料，手动开启所需优惠。')
