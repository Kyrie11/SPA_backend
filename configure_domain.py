"""只在本地解压目录设置公开域名，不读取线上配置或私钥。"""
import argparse
import re
from pathlib import Path

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('domain', help='仅填 API 主机名，不带 https:// 或路径')
args = parser.parse_args()
host = args.domain.strip().lower()
if (len(host) > 253 or not re.fullmatch(
        r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host)
        or re.search(r'(^|\.)(example\.(com|org|net)|invalid|test|local|localhost|example)$', host)):
    parser.error('请输入真实域名，不能是 IP 或示例域名')
deploy = root / 'SPA-backend' / 'deploy'
frontend = root / 'SPA' / 'config.js'
config, n = re.subn(r"^const apiHost = '[^']*'$", f"const apiHost = '{host}'",
                    frontend.read_text(encoding='utf-8'), flags=re.M)
if n != 1:
    parser.error('config.js 格式已变更，请手动核对')
nginx = (deploy/'api-domain.conf.example').read_text(encoding='utf-8').replace('api.example.com',host)
example = deploy/'app.env.example'
updated, n = re.subn('^SPA_API_DOMAIN=.*$', 'SPA_API_DOMAIN='+host,
                     example.read_text(encoding='utf-8'), flags=re.M)
if n != 1:
    parser.error('请检查 deploy/app.env.example')
target = deploy / (host+'.conf')
if target.exists() and target.read_text(encoding='utf-8') != nginx:
    parser.error('已存在改动过的站点文件，请先备份后手动合并')
target.write_text(nginx,encoding='utf-8')
frontend.write_text(config,encoding='utf-8')
example.write_text(updated,encoding='utf-8')
print('已写入小程序和后端示例，已生成', target.name)
print('请在服务器 private/app.env 单独配置 SPA_API_DOMAIN='+host)
print('request 合法域名为 https://'+host)
print('微信支付回调为 https://'+host+'/api/pay/notify')
