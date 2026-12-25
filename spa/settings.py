from pathlib import Path
import os
from dotenv import load_dotenv
BASE_DIR=Path(__file__).resolve().parent.parent
from django.core.exceptions import ImproperlyConfigured

# 无论从哪个工作目录启动，都以项目根目录为基准。保留 SPA_ENV 和测试配置的覆盖能力。
def project_path(value):
    path=Path(value).expanduser()
    return path if path.is_absolute() else BASE_DIR/path

ENV_FILE=project_path(os.environ.get('SPA_ENV') or 'private/app.env')
load_dotenv(ENV_FILE,interpolate=False)
for field in ('WX_CERT_PATH','WX_PRIVATE_PATH','WX_PUBLIC_PATH'):
    if os.environ.get(field):
        os.environ[field]=str(project_path(os.environ[field]))
for field in ('DJANGO_SECRET_KEY','SPA_DOMAIN','DB_PASSWORD'):
    if not os.environ.get(field):
        raise ImproperlyConfigured(f'缺少 {field}，请检查 {ENV_FILE} 或进程环境变量')
SECRET_KEY=os.environ['DJANGO_SECRET_KEY']
DEBUG=False
DOMAIN=os.environ['SPA_DOMAIN']
API_DOMAIN=os.getenv('SPA_API_DOMAIN','').strip().lower()
ALLOWED_HOSTS=[DOMAIN,'127.0.0.1','localhost']+([API_DOMAIN] if API_DOMAIN else [])
# 原 IP 入口可选。只接受单一 IP，不能用通配符。域名与 IP 各自使用同源表单。
if os.getenv('SPA_ADMIN_IP','').strip():
    from ipaddress import IPv4Address
    ALLOWED_HOSTS.append(str(IPv4Address(os.environ['SPA_ADMIN_IP'].strip())))
CSRF_TRUSTED_ORIGINS=['https://'+DOMAIN]
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=3600
CSRF_COOKIE_SECURE=True
SESSION_COOKIE_SECURE=True
SESSION_COOKIE_AGE=28800
SESSION_EXPIRE_AT_BROWSER_CLOSE=True
ROOT_URLCONF='spa.urls'
INSTALLED_APPS=['django.contrib.admin','django.contrib.auth','django.contrib.contenttypes','django.contrib.sessions','django.contrib.messages','django.contrib.staticfiles','booking.apps.BookingConfig']
MIDDLEWARE=['django.middleware.security.SecurityMiddleware','django.contrib.sessions.middleware.SessionMiddleware','django.middleware.common.CommonMiddleware','django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware','django.contrib.messages.middleware.MessageMiddleware','django.middleware.clickjacking.XFrameOptionsMiddleware']
TEMPLATES=[{'BACKEND':'django.template.backends.django.DjangoTemplates','DIRS':[BASE_DIR/'templates'],'APP_DIRS':True,'OPTIONS':{'context_processors':['django.template.context_processors.request','django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages']}}]
AUTH_PASSWORD_VALIDATORS=[{'NAME':'django.contrib.auth.password_validation.'+s} for s in ['UserAttributeSimilarityValidator','MinimumLengthValidator','CommonPasswordValidator','NumericPasswordValidator']]
DATABASES={'default':{'ENGINE':'django.db.backends.mysql','NAME':os.getenv('DB_NAME','shuhe'),'USER':os.getenv('DB_USER','shuhe'),'PASSWORD':os.environ['DB_PASSWORD'],'HOST':os.getenv('DB_HOST','127.0.0.1'),'PORT':os.getenv('DB_PORT','3306'),'CONN_MAX_AGE':60,'CONN_HEALTH_CHECKS':True,'OPTIONS':{'charset':'utf8mb4','isolation_level':'read committed','init_command':"SET sql_mode='STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION'"}}}
DEFAULT_AUTO_FIELD='django.db.models.BigAutoField'
LANGUAGE_CODE='zh-hans'
TIME_ZONE='Asia/Shanghai'
USE_TZ=True
STATIC_URL='/static/'
STATIC_ROOT=BASE_DIR/'staticfiles'
DATA_UPLOAD_MAX_MEMORY_SIZE=131072
