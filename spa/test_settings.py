import os
os.environ.update(SPA_ENV='/dev/null',DJANGO_SECRET_KEY='offline-test-only-not-for-production',SPA_DOMAIN='testserver',DB_PASSWORD='unused',WX_APPID='test-app',WX_MCH_ID='123',WX_APP_SECRET='',ALIBABA_CLOUD_ACCESS_KEY_ID='')
from .settings import *
DATABASES={'default':{'ENGINE':'django.db.backends.sqlite3','NAME':':memory:'}}
MIGRATION_MODULES={'booking':None}
SECURE_SSL_REDIRECT=False
