#!/usr/bin/env python3
"""仅供从旧版普通短信切换到 PNVS 的首次升级。以 admin、原 Conda Python 在项目目录运行。"""
import argparse, ast, os, shutil, stat, subprocess, sys, tempfile
from pathlib import Path
from dotenv import dotenv_values, set_key

src = Path(__file__).resolve().parent / 'SPA-backend'
app = Path.cwd().resolve()
priv = app/'private'
env = priv/'app.env'
next_env = priv/'app.env.next'
files = '''booking/auth.py booking/pnvs.py booking/views.py booking/payments.py booking/wechat.py
booking/management/commands/preflight.py booking/test_channels.py booking/test_notification.py
booking/tests.py booking/test_rollout.py spa/settings.py spa/test_settings.py requirements.txt
deploy/app.env.example deploy/pnvs-ram.json deploy/shuqingjz.cn.locations.example'''.split()

def require(ok,msg):
    if not ok: raise SystemExit(msg)

def read(p):
    return dotenv_values(p,interpolate=False)

def secure(p):
    require(not p.is_symlink() and p.is_file() and p.stat().st_uid==os.getuid() and not (p.stat().st_mode & 0o077), '请确认文件归本人所有、非链接且权限 600：'+str(p))

def replace_file(a,b):
    fd,t=tempfile.mkstemp(dir=b.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(a.read_bytes())
        os.chmod(t,0o600)
        os.replace(t,b)
    finally:
        Path(t).unlink(missing_ok=True)

def exclusive(a,b):
    with b.open('xb') as f: f.write(a.read_bytes())

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=['prepare','apply'])
args=parser.parse_args()
os.umask(0o077)
require(os.geteuid()!=0 and app==Path('/home/admin/code/SPA_backend') and app!=src and app not in src.parents,'请以 admin 在 /home/admin/code/SPA_backend 执行，解压到此目录之外。')
require((app/'manage.py').is_file() and (app/'booking/migrations/0001_initial.py').is_file(),'缺少线上项目或原迁移历史。先恢复原迁移，不可用新包替换。')
require(not priv.is_symlink() and priv.is_dir() and priv.stat().st_uid==os.getuid() and not priv.stat().st_mode & 0o077,'先核对 private 所有者及权限 700')
secure(env)
old=read(env)
example=read(src/'deploy/app.env.example')
require(all(old.get(k) for k in ['DJANGO_SECRET_KEY','DB_PASSWORD','SPA_DOMAIN']),'现有配置不完整，请人工合并。')
require(not (app/'booking/pnvs.py').exists() and old.get('WX_PAY_ENABLED')!='1','已有 PNVS 或支付已开启；请人工合并，勿重复执行首次升级。')
require(not any(old.get(k) for k in ['WX_MCH_ID','WX_V3_KEY','WX_SERIAL','WX_PUBLIC_ID','ALIBABA_CLOUD_ACCESS_KEY_ID','ALIBABA_CLOUD_ACCESS_KEY_SECRET','SMS_SIGN','SMS_TEMPLATE']), '旧站已有业务通道参数；请按指南人工合并，避免覆盖已有支付、短信或影响存量订单。')
require(old.get('SPA_DOMAIN') in ('123.57.250.1','shuqingjz.cn') and old.get('WX_APPID') in ('',None,example['WX_APPID']),'域名或小程序身份与预期不符，请人工核对。')
for f in files:
    require((src/f).is_file() and not (app/f).is_symlink() and (app/f).parent.resolve()==(app/f).parent,'缺少源码或目标为链接：'+f)
for f in ('booking/models.py','spa/urls.py'):
    tree=lambda p: ast.dump(ast.parse(p.read_text(encoding='utf8')))
    require(tree(app/f)==tree(src/f), f+' 和新包不同，请人工核对后再升级。')
if args.action=='prepare':
    require(not next_env.exists() and not next_env.is_symlink(),'app.env.next 已存在，不覆盖。请检查是否已生成。')
    exclusive(env,next_env)
    for k,v in example.items():
        if k.startswith('DB_') or k in ('DJANGO_SECRET_KEY','WX_APP_SECRET'): continue
        set_key(str(next_env), k, v or '',quote_mode='never')
    print('仅生成 private/app.env.next，未修改正在运行的配置。用 nano 在服务器填写，严禁发送给他人。')
    print('apply 将替换以下文件；请先对比原有定制：')
    print('\n'.join(files))
    sys.exit(0)
secure(next_env)
new=read(next_env)
for k in set(old)|set(new):
    if k.startswith('DB_') or k=='DJANGO_SECRET_KEY': require(new.get(k)==old.get(k),'不允许改动 '+k)
for k in ('SPA_DOMAIN','SPA_API_DOMAIN','SPA_ADMIN_IP','WX_APPID','WX_PAY_ENABLED','WX_PAY_SCOPE','SMS_MODE'):
    require(new.get(k)==example[k], '首次联调请使用示例中的 '+k)
require(new.get('WX_PUBLIC_ID')==example['WX_PUBLIC_ID'] and new.get('WX_MCH_ID')==example['WX_MCH_ID'],'公钥 ID 或商户号与包内预期不同，请人工核实。')
require(not any(k in os.environ for k in set(example)|{'DJANGO_SETTINGS_MODULE','SPA_ENV'}),'当前 Shell 有与项目重复的环境变量，请清理后再试。')
which=priv/'conda.paths'
paths=which.read_text().splitlines()
require(len(paths)==2 and Path(sys.prefix).resolve()==Path(paths[1]).resolve(),'先激活服务使用的 Conda 环境。')
run=lambda *cmd,**kw: subprocess.run(cmd,check=True,**kw)
run(sys.executable,'-m','pip','check')
# 旧用例测试的是未限制账号的路径；白名单逻辑由 test_rollout.py 自行覆盖并测试。
run(sys.executable,'manage.py','test','booking','--settings=spa.test_settings','-v','1',cwd=src,
    env={**os.environ,'WX_PAY_SCOPE':'live'})
# 只从专用候选配置加载。新包目录的测试不碰生产库。下方是在原项目目录查旧库的迁移状态。
run(sys.executable,'manage.py','migrate','--check',cwd=app)
run(sys.executable,'manage.py','preflight','--only','sms',cwd=src,env={**os.environ,'SPA_ENV':str(next_env)})
require(input('请确认备份完成、无未结订单且没有要保留的本地定制。输入 APPLY 继续：')=='APPLY','取消。')
backup=Path(tempfile.mkdtemp(prefix='shuqing-before-',dir=priv))
exclusive(env,backup/'app.env')
for f in files:
    if (app/f).exists():
        (backup/f).parent.mkdir(parents=True,exist_ok=True)
        exclusive(app/f,backup/f)
print('旧文件备份目录：',backup)
changed=[]
try:
    for f in files:
        replace_file(src/f,app/f)
        changed.append(f)
    replace_file(next_env,env)
    run(sys.executable,'manage.py','check','--database','default')
    run(sys.executable,'manage.py','migrate','--check')
    run(sys.executable,'manage.py','makemigrations','booking','--dry-run','--check')
    run(sys.executable,'manage.py','preflight','--only','sms')
except BaseException:
    replace_file(backup/'app.env',env)
    for f in changed:
        if (backup/f).exists(): replace_file(backup/f,app/f)
        else: (app/f).unlink(missing_ok=True)
    print('本次替换已回退；不包含依赖环境。')
    raise
next_env.unlink()
print('已合并，未运行数据库迁移，未重启服务。请按上线指南重启并验证。')
