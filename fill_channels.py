#!/usr/bin/env python3
"""在原项目下本地录入更新后的凭据，仅写 private/app.env.next，绝不上传。"""
import getpass, os, re, sys, tempfile, warnings
from pathlib import Path
from dotenv import dotenv_values, set_key


def check(cond, message):
    if not cond:
        raise SystemExit(message)


def read(label, name, regex=None, hidden=True, optional=False):
    while True:
        v=(getpass.getpass if hidden else input)(label+('（隐藏）' if hidden else '')+'：').strip()
        if not v and optional:
            return ''
        if not v and existing.get(name):
            v=existing[name]
        if v and len(v)<=256 and all(c.isprintable() for c in v) and not any(c in v for c in ("'",'\\')) and (not regex or re.fullmatch(regex,v)):
            return v
        print(name+' 未填写或格式不正确，特殊字符可用本地编辑器处理。')


os.umask(0o077)
warnings.simplefilter('error',getpass.GetPassWarning)
check(os.geteuid()!=0 and sys.stdin.isatty() and sys.stderr.isatty(),'请用 admin 在私密的 SSH 交互终端运行，不接受管道。')
base=Path.cwd().resolve()
check(base==Path('/home/admin/code/SPA_backend'),'先进入 /home/admin/code/SPA_backend')
folder=base/'private'
f=folder/'app.env.next'
for obj in [folder,f]:
    check(not obj.is_symlink() and obj.exists() and obj.stat().st_uid==os.getuid() and not (obj.stat().st_mode & 0o077),'请先执行 upgrade.py prepare 并检查 private 700、app.env.next 600。')
check(f.is_file(),'候选配置不是普通文件。')
existing=dotenv_values(f,interpolate=False)
check(existing.get('WX_PAY_ENABLED')=='0' and existing.get('SMS_MODE')=='allowlist' and existing.get('WX_PAY_SCOPE')=='allowlist','仅适用于本包的首次白名单联调。')
print('不会向云端发送请求。请先停用截图中的 AccessKey，在本机填一对新凭证。Ctrl+C 可取消。')
check(input('已核实 RAM 身份且准备好未披露的新凭证？输入 YES 继续：')=='YES','未确认，未修改。')
fields={}
fields['WX_APP_SECRET']=read('小程序 AppSecret（已配置未泄露的有效值可直接回车）','WX_APP_SECRET',r'\S+')
fields['ALIBABA_CLOUD_ACCESS_KEY_ID']=read('新 RAM AccessKey ID','ALIBABA_CLOUD_ACCESS_KEY_ID',r'[A-Za-z0-9]+')
fields['ALIBABA_CLOUD_ACCESS_KEY_SECRET']=read('同一对新 AccessKey Secret','ALIBABA_CLOUD_ACCESS_KEY_SECRET',r'\S+')
fields['SMS_SIGN']=read('PNVS 赠送签名，不含方括号','SMS_SIGN',r'[^【】\[\]]+',False)
fields['SMS_TEMPLATE']=read('PNVS 数字模板编号（回车保留当前编号，首次为 100001）','SMS_TEMPLATE',r'[0-9]+',False)
fields['SMS_SCHEME']=read('PNVS 方案名（默认方案请直接回车）','SMS_SCHEME',r'.{1,20}',False,True)
fields['SMS_ALLOWLIST']=read('联调用的登录手机号，多个用英文逗号分隔','SMS_ALLOWLIST',r'1[3-9][0-9]{9}(?:,1[3-9][0-9]{9})*')
payment=read('微信商户 APIv3 密钥（32 位字母数字，暂不配置可回车）','WX_V3_KEY',r'[a-zA-Z0-9]{32}',True,True)
if payment:
    fields['WX_V3_KEY']=payment
fd,tmp=tempfile.mkstemp(dir=folder,prefix='.candidate-')
try:
    with os.fdopen(fd,'wb') as stream:
        stream.write(f.read_bytes())
    for k,v in fields.items():
        set_key(tmp,k,v,quote_mode='always')
    check(dotenv_values(tmp,interpolate=False)=={**existing,**fields},'写入校验不一致，未替换候选配置。')
    os.chmod(tmp,0o600)
    os.replace(tmp,f)
finally:
    Path(tmp).unlink(missing_ok=True)
print('完成：只更新了 private/app.env.next，未修改正式配置，也未重启服务。')
