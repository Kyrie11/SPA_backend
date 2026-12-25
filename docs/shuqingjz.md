# shuqingjz.cn 上线操作单

适用本次提供的原生微信小程序、Django 后台、Ubuntu Nginx、Conda 和用户级 shuhe.service。操作示例按服务器工程目录 /home/admin/code/SPA_backend、Gunicorn 127.0.0.1:8910 编写。执行前核对实际路径、用户、端口和服务管理方式。每段命令逐条执行，遇到错误先停下检查。此包没有改动你的远端仓库、ECS 或生产数据库。

## 1　优先处理凭证与平台状态

- RAM 截图已显示完整长期凭证。立即登录[阿里云 RAM](https://ram.console.aliyun.com/)停用泄露的全权限 AccessKey，审计操作记录、权限变更、资源和费用。若有现网依赖，同步替换。新建仅用于短信认证的程序访问用户，使用 deploy/pnvs-ram.json 授予 dypns:SendSmsVerifyCode 和 dypns:CheckSmsVerifyCode。不要为原全权限用户再生成全权限密钥来运行本站。
- 更改已发出的服务器密码及其他复用密码，检查 SSH 登录与授权公钥。重置小程序 AppSecret。在[微信商户平台](https://pay.weixin.qq.com/)的账户中心 → API 安全，重新签发商户 API 证书、更新 APIv3 密钥，核对同一商户其他系统依赖并尽快作废已暴露的证书。密钥使用新的随机 32 位大小写字母和数字。核查交易与退款。不要将新凭证发到聊天或提交到 Git。
- 上传证书的商户号、序列号和私钥已核对匹配。证书主体为新疆沐遥货物运输有限公司。请在商户平台确认真实经营主体、服务类目、上门按摩场景、收款账户和交易类小程序履约要求。商户已关联小程序仍需检查产品中心的 JSAPI 支付权限（小程序场景），已开通即可，无需公众号网页授权目录。
- 阿里云域名截图显示实名还在注册局审核，不能据此确认已备案。先核实实名结果、域名持有人与备案主体、ICP备案/接入备案和小程序备案。中国内地服务器按适用要求办妥后再开展公网服务。根记录 @ 的 A 记录应指向 123.57.250.1。若使用 DNS 代理、CDN、负载均衡或 IPv6，TLS 证书必须在实际入口正确配置。此包默认 IPv4 直连。存在 AAAA 时要确认 IPv6 也能到达匹配的站点，避免错误解析。

## 2　核对已写入的公开参数

| 参数 | 已配置的值 |
|---|---|
| request 合法域名 | https://shuqingjz.cn |
| 小程序 API | https://shuqingjz.cn/api |
| 微信支付通知 | https://shuqingjz.cn/api/pay/notify |
| 原管理后台 | https://123.57.250.1/admin/ |
| 微信 AppID | wxc7509dfe67c4149b |
| 直连商户号 | 1013282847 |
| 微信支付公钥 ID | PUB_KEY_ID_0117544040432026122300292197004203 |
| 平台公钥 | deploy/wechat/pub_key.pub，取自上传的 pub_key.zip，保留 PEM 编码。公钥可解析且与商户公钥不同，文件与 ID 是否配对仍需微信实际签名响应确认 |
| 短信 | 号码认证服务 PNVS，恒创联众，模板 100001，默认方案，六位数字，有效期 5 分钟，60 秒重发，最多尝试 5 次 |
| 初始短信限额 | 全站每 24 小时 30 次发送尝试，单号码每 24 小时 8 次。放量前按预算调整 SMS_DAILY_LIMIT |

微信公众平台 → 开发管理 → 开发设置 → 服务器域名。request 栏只填写表中第一行，单域名不用分号、端口、/api 或回调路径。保存后在开发者工具重新获取项目信息，保持合法域名和证书校验开启。当前本地 PDF 未开启外网下载。其他网络域名可空，未来启用外部 guidePdf 再添加实际 downloadFile 域名。无需填写微信支付、微信登录和阿里云网关，这些由服务端访问。确认隐私保护指引包含手机号和定位用途。

## 3　开发电脑用 Git 提交更新

压缩包内 SPA 是完整可导入小程序。SPA-backend 是完整后台。两个 .patch 文件以这次上传的 SPA-Pay-PNVS(1).zip 为基线，分别在含 manage.py 和含 app.js 的仓库根目录应用。以下假设解压文件夹与仓库同级且叫 SPA-shuqingjz。补丁与复制文件二选一。不要把整个项目包推到小程序目录。

先确认 git status 工作区和暂存区干净。后端仓库执行以下命令。

```bash
git status --short
git apply --check ../SPA-shuqingjz/backend.patch
git apply --index ../SPA-shuqingjz/backend.patch
git diff --cached --stat
git ls-files -- private
git diff --cached --check
git commit -m "Configure shuqingjz.cn HTTPS, WeChat Pay and PNVS rollout"
git push
```

git ls-files -- private 必须无输出。如果补丁检查失败，先核对仓库基线和路径，不要强制覆盖。可用完整后端目录比对合并，保留 .git、原 private/、数据库迁移历史、静态目录和本地其他改动。目标仓库若比上传项目更早，尤其缺少 booking/pnvs.py 时，用完整目录合并。仅提交检查过的源码、部署配置和公开公钥。外层目录与工程同仓库时，分别从仓库根目录按路径执行 git apply --directory=SPA-backend 和 git apply --directory=SPA，前提是实际文件夹同名。

小程序单独仓库同样执行 git apply --check 和 git apply --index，补丁换成 miniapp.patch。也可以直接在微信开发者工具中导入新包 SPA 目录。发布前必须重新编译上传，后端 git pull 不会更新小程序。

## 4　云服务器拉取并检查 Django

先备份数据库、私有配置、依赖环境及 Nginx 站点。命令以原 admin 用户登录执行，激活原项目 Conda 环境，勿以 root 启动 Django。若项目此前已运行下列用户服务，执行以下步骤。

```bash
cd /home/admin/code/SPA_backend
git status --short
git pull --ff-only
systemctl --user status shuhe.service --no-pager
conda activate "$(sed -n '2p' private/conda.paths)"
bash deploy/refresh.sh
bash deploy/https.sh check
```

没有 private/conda.paths 时改用 conda activate 实际环境名。refresh.sh 针对已装用户服务和已有 private/app.env，执行安装依赖、离线测试、检查迁移、合并域名及 AppID、重启并验证本机接口。不会新建数据库、执行迁移或清空旧数据。若没有使用用户服务，跳过 refresh.sh，在原环境按顺序执行以下命令，然后用线上原有进程管理器重启。后续所有 systemctl --user 命令也相应替换，避免两套进程占端口或重复查单。

```bash
python -m pip install -r requirements.txt
python -m pip check
python manage.py test booking --settings=spa.test_settings
python manage.py check --database default
python manage.py migrate --check
python deploy/setup_site.py domain
```

若已有配置放在其他位置，先核实正在使用的 SPA_ENV，统一至项目 private/app.env 再用向导。保留原 DJANGO_SECRET_KEY 与数据库连接。不要在系统环境中重复设置同名变量。新装环境另见 README.md。原项目没有模型改动，现有库不要重建、强行标记迁移或重新执行 seed。

## 5　修正 HTTPS 和 Nginx

curl 60 表示服务器发送的证书不覆盖请求主机名。原 IP 站点为默认站点，遇到其他 Host 返回 444，会直接断开连接。给域名单独签发覆盖 shuqingjz.cn 的 TLS 证书，不能用商户 API 证书或只覆盖 IP、www 或泛域名的证书代替根域名证书。不要用 curl -k。

核对上一步 check 输出。确认 Nginx 在 http 上下文引入 /etc/nginx/conf.d/*.conf，安全组及防火墙允许 80/443，8910 及数据库不公开。以下按实际情况选择一条路线。

### A　只有原 IP 站点，没有明确的 shuqingjz.cn 站点

HTTP 能访问也可能是默认站点。先查现有 Certbot，已安装时不要重复安装另一套。

```bash
command -v certbot
# 仅未安装时执行以下两条
sudo apt-get update
sudo apt-get install -y certbot
# 先签发域名证书，再加载独立 HTTPS 站点
bash deploy/https.sh issue
bash deploy/https.sh enable
sudo certbot renew --cert-name shuqingjz.cn --dry-run
systemctl list-timers --all | grep -i certbot
```

按 Certbot 提示输入联系邮箱并确认条款。检查续期 timer 或 cron 已启用。apt 安装且存在 certbot.timer 时可执行 sudo systemctl enable --now certbot.timer。签发使用 HTTP-01，临时放置公开验证文件。新 80 站点将常规请求跳转至 HTTPS，证书签发前 HTTPS 尚未可用。已有证书且路径与站点模板一致时可直接 enable，核对 80 站点和续期方式即可。

### B　已经有域名的 80 站点

不要重复创建同名站点。按 check 输出找到实际 80 配置，备份并在其 server 内加以下段。已有全局 return 时把跳转放到 location / 中，验证路径要能直接访问。保留原 HTTP 站点已有业务。

```nginx
location ^~ /.well-known/acme-challenge/ {
    root /var/www/shuhe-acme;
    try_files $uri =404;
}
```

```bash
sudo nginx -t && sudo systemctl reload nginx
bash deploy/https.sh issue --existing-http
# 仅没有同名 443 站点时运行
bash deploy/https.sh enable
```

若服务器不能经自身公网 IP 回环访问，脚本可能在公网验证处停止。从外部网络确认 HTTP-01 验证目录可达后，可手动执行下列签发命令，再按实际 443 配置加载。

```bash
sudo certbot certonly --webroot -w /var/www/shuhe-acme --cert-name shuqingjz.cn -d shuqingjz.cn
```

### C　已经有域名的 443 站点，或入口为阿里云证书

不要新增冲突的 server。按实际证书位置修改原站点的 ssl_certificate 和 ssl_certificate_key。使用完整链与对应的 TLS 私钥。合并 deploy/shuqingjz.cn.conf 的代理头、/api/ 路由和通知路由。limit_req_zone 应在 http 上下文，不能写进 server。原有站点主页按需保留。域名站点不能继承只允许 IP Host 的 444 判断。若 IP 和域名共用一个 server，请先拆开保留原 IP 站点。负载均衡或 CDN 在前端终止 TLS 时，需要在其监听器配置域名证书及回源 Host。此路线自行维护续期与重载。

```bash
sudo nginx -t && sudo systemctl reload nginx
bash deploy/https.sh verify
```

verify 假设域名在本机 Nginx 直接终止 TLS。外部网关终止 TLS 时单独执行下节公网检查。不要把整个 deploy 目录加载到 Nginx，尤其不要再装一次原 nginx.conf。脚本新增文件位于 /etc/nginx/conf.d/shuhe-domain-http.conf 和 shuhe-domain-https.conf，续期重载钩子位于 /etc/letsencrypt/renewal-hooks/deploy/shuhe-nginx。

## 6　外网验证及短信联调

在开发电脑或其他网络也执行一次。Windows PowerShell 中将 curl 写作 curl.exe。

```bash
curl -i https://shuqingjz.cn/api/health
curl -i https://123.57.250.1/api/health
curl -i -H 'Content-Type: application/json' -d '{}' https://shuqingjz.cn/api/pay/notify
openssl s_client -connect shuqingjz.cn:443 -servername shuqingjz.cn </dev/null 2>/dev/null | openssl x509 -noout -dates -ext subjectAltName
```

两个健康检查预期 200 和 ok=true。无签名通知预期 400 和 invalid notification。域名 SAN 应含 DNS:shuqingjz.cn。独立新站点的根路径显示小程序服务入口，/admin/ 返回 404，后台仍从 IP 打开。若域名与 IP 返回不同的后端状态，检查 DNS、代理端口、Nginx 生效站点和服务器时间。不要将未经脱敏的 nginx -T 输出或日志发给他人。

在服务器后端根目录配置短信。按提示输入截图所用的完整测试号码、新 AppSecret、新专用 RAM ID 和 Secret，输入均不回显。原始密钥不经 Git 或命令行参数。

```bash
python deploy/setup_site.py sms
python manage.py preflight --only sms
systemctl --user restart shuhe.service
```

用真机体验版请求验证码，核对阿里云号码认证服务的发送记录和计费。先试错码，再用正确验证码登录，并检查同一码不能二次使用。登录依赖微信 code2session。如果失败，核对 AppID、AppSecret、服务器出站网络、微信错误码、阿里云套餐余额及 RAM 权限。这里只向指定手机开放短信，仍按真实服务计费。控制台快速测试成功不能替代小程序登录测试。

## 7　收款联调与正式开放

将重新签发的商户证书原始 ZIP 通过 SSH 私下传入服务器。压缩包应有 apiclient_cert.pem 和 apiclient_key.pem。服务器 private/ 已设为仅当前用户可读写。以下命令在开发电脑执行，按实际修改本地文件名。

```bash
scp ./merchant-new.zip admin@123.57.250.1:/home/admin/code/SPA_backend/private/merchant-new.zip
```

回到已激活原环境的服务器后端目录，执行下列命令。向导自动从证书读取序列号，核对商户号及私钥，按序列号存放文件。按提示输入新的 APIv3 密钥。切勿将短信 Secret 或小程序 AppSecret 填在这里。

```bash
chmod 600 private/merchant-new.zip
python deploy/setup_site.py pay private/merchant-new.zip
python manage.py preflight
systemctl --user restart shuhe.service
bash deploy/spa.sh payments
systemctl --user list-timers shuhe-reconcile.timer
journalctl --user -u shuhe-reconcile.service -n 30 --no-pager
```

payments 仅用于已按原 README 安装用户服务及定时任务的系统。其他环境每分钟单实例执行 python manage.py reconcile，避免重复启动。preflight 只检查本地配置，不能证明商户授权、APIv3 密钥或公钥 ID 与微信线上匹配。

- 白名单限制已登录账号的注册手机号，修改订单联系手机号不能获得支付权限。所有成功的测试支付都会真实扣款。原车费 24 元、会员折扣和优惠券逻辑保留。交易前核对真实服务内容、预约人员、应付金额及退款安排。
- 先退出收银台，订单应维持待支付。继续支付时会先查单。完成一笔授权真实订单后，在商户平台、后台订单和小程序三方核对订单号、交易号、金额及收款主体。确认支付通知成功返回 204 或查单完成补记。后台只应有一条支付确认。若记录来源为 query，仅证明查单成功，仍需在平台或网关验证回调链路。
- 微信通知不得跳转、要求登录、拦截或改写请求体。若已扣款，先查单，不能重复付款。已支付退款由商户平台人工办理并核账，本次未加自动退款、分账和结算对账。若微信要求单独的交易类履约上报，须另外完成，后台标记服务完成不会自动上传到微信。
- 已有公开业务或其他应用共用数据库时，注意白名单会限制原用户，按维护窗口切换。凭证更新会在 private/ 留下受限备份，核对新配置生效后妥善清理失效的备份及中转 ZIP。正常 git pull 不会替换 private/app.env，无需每次重跑向导。

确认业务资质、收款、退款流程和短信均已验收，核对 SMS_DAILY_LIMIT 及预算告警后，才在服务器执行以下命令。需手动输入 LIVE 确认。

```bash
python deploy/setup_site.py live
python manage.py preflight --live
systemctl --user restart shuhe.service
bash deploy/https.sh verify
```

如需暂停新收款，运行 python deploy/setup_site.py stop-pay 并重启 Web。暂停短信使用 stop-sms。暂停支付不会停止已产生订单的回调、补查及关单。保留交易记录和定时任务，不能用旧库覆盖新收入。

## 8　验证范围

本地通过 Django 22 项、小程序 Node.js 8 项测试，使用临时 RSA 证书、SQLite 和模拟的第三方响应。另在本地 Nginx 1.26.3 与 Django 上复现原域名校验错误，并验证新配置并存、域名与 IP 健康检查、未签名通知拒绝、HTTP 验证目录和跳转。测试使用临时证书、本机端口和本机路由。未在生产服务器签发证书、操作 MySQL 或发起真实交易。

[小程序支付接入](https://pay.wechatpay.cn/doc/v3/merchant/4015459512) · [微信密钥泄露处置](https://pay.wechatpay.cn/doc/v3/merchant/4012073693) · [阿里云短信认证](https://help.aliyun.com/zh/pnvs/user-guide/sms-authentication-service/) · [阿里云域名备案](https://help.aliyun.com/zh/icp-filing/basic-icp-service/support/for-the-record-domain-faq/) · [Nginx HTTPS](https://nginx.org/en/docs/http/configuring_https_servers.html) · [Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html)
