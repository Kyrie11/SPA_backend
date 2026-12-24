from django.contrib import admin,messages
from django.db.models import Count,Sum,Q
from django.utils import timezone as tz
from .models import Customer,Order,Receipt,Coupon,Staff,Service
from .commerce import money
from . import payments

admin.site.site_header='舒禾到家 · 运营中心'
admin.site.site_title='舒禾运营'
admin.site.index_title='经营概览'
admin.site.site_url=None
admin.site.index_template='operations.html'
base_index=admin.site.index

def index(request,extra_context=None):
    ctx=dict(extra_context or {})
    if request.user.has_perm('booking.view_order'):
        today=tz.localtime().replace(hour=0,minute=0,second=0,microsecond=0)
        data=Order.objects.aggregate(new=Count('pk',filter=Q(created__gte=today)),waiting=Count('pk',filter=Q(status='pending')),booked=Count('pk',filter=Q(status='booked')),gross=Sum('total',filter=Q(paid_at__gte=today)))
        data['gross']=money(data['gross'] or 0);ctx['metrics']=data
        ctx['upcoming']=Order.objects.filter(status='booked').order_by('start')[:6]
    return base_index(request,ctx)
admin.site.index=index

class Keep(admin.ModelAdmin):
    def has_delete_permission(self,request,obj=None):return False
    def has_add_permission(self,request):return False

@admin.register(Service)
class Services(Keep):
    list_display=('id','name','price','minutes','enabled')
    list_editable=('price','enabled')
    readonly_fields=('id','name','minutes')

@admin.register(Staff)
class People(Keep):
    list_display=('id','name','enabled');list_editable=('enabled',);readonly_fields=('id','name')

@admin.register(Customer)
class Customers(Keep):
    list_display=('id','username','masked','member','first_paid','joined')
    list_filter=('member','joined');search_fields=('=phone','username');exclude=('openid',)
    readonly_fields=('phone','username','member','joined','first_paid','address')
    def has_change_permission(self,request,obj=None):return False
    @admin.display(description='手机号')
    def masked(self,obj):return obj.phone[:3]+'****'+obj.phone[-4:]

@admin.register(Coupon)
class Coupons(admin.ModelAdmin):
    list_display=('title','amount','minimum','target','starts','ends','enabled');list_filter=('enabled',);list_editable=('enabled',)
    autocomplete_fields=('target',);search_fields=('title',)
    def has_delete_permission(self,request,obj=None):return False

@admin.register(Order)
class Orders(Keep):
    list_display=('id','user','service_name','staff_name','start','amount','coupon_name','status','created');list_select_related=('user',)
    search_fields=('=id','=transaction_id','=user__phone','user__username','staff_name')
    list_filter=('status','service','staff','created','start');ordering=('-created',);list_per_page=30
    fields=('id','status','user','contact','location','note','staff_name','start','end','service_name','quantity','unit','coupon_name','quote','amount','created','deadline','attempted','paid_at','transaction_id')
    readonly_fields=fields
    actions=('finish','sync')
    @admin.display(description='应付（元）',ordering='total')
    def amount(self,o):return money(o.total)
    @admin.display(description='上门地址')
    def contact(self,o):
        a=o.address;return ' · '.join([a['name'],a['phone'],a['city']+a['district']+a['detail']])
    @admin.display(description='确认点 GCJ-02')
    def location(self,o):
        p=o.address.get('point');return f"{p['label']} · {p['latitude']}, {p['longitude']}" if p else '手填地址'
    def save_model(self,request,obj,form,change):pass
    @admin.action(description='标记已完成（仅已支付且已结束）',permissions=['change'])
    def finish(self,request,queryset):
        count=0
        for o in queryset.filter(status='booked',end__lte=tz.now()):
            if Order.objects.filter(pk=o.pk,status='booked').update(status='done'):
                self.log_change(request,o,'标记完成');count+=1
        self.message_user(request,f'完成 {count} 单')
    @admin.action(description='微信查单（一次只选一单）',permissions=['change'])
    def sync(self,request,queryset):
        if queryset.count()!=1:return self.message_user(request,'请只选一单',messages.ERROR)
        try:
            o=payments.reconcile(queryset.first().pk);self.log_change(request,o,'微信查单');self.message_user(request,o.get_status_display())
        except Exception:self.message_user(request,'微信状态未能确认，请查看日志或在商户平台核对',messages.ERROR)

@admin.register(Receipt)
class Receipts(Keep):
    list_display=('order','channel','notice','created');search_fields=('=order__id','=notice');list_filter=('channel','created')
    def has_change_permission(self,request,obj=None):return False
