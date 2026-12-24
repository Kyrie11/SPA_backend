from django.contrib import admin
from django.urls import path
from booking import views as v
urlpatterns=[path('admin/',admin.site.urls),path('api/health',v.health),path('api/catalog',v.catalog),path('api/sms',v.send_sms),path('api/login',v.login),path('api/logout',v.logout),path('api/profile',v.profile),path('api/member',v.member),path('api/busy',v.busy),path('api/preview',v.preview),path('api/orders',v.orders),path('api/orders/<str:no>/<str:action>',v.operation),path('api/pay/notify',v.notify)]
