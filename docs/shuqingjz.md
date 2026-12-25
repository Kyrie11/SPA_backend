# shuqingjz.cn 部署与真机验收

按当前机器的 Ubuntu、admin、Conda、用户级 shuhe.service、MySQL 和 127.0.0.1:8910 编写。下面用 Bash，Windows 开发电脑可使用 Git Bash。每个代码块逐行执行，异常时先处理原因。不要在 HTTP 页面提交管理密码。短信单测可以先于 HTTPS 配置进行。

## 1　故障判断

| 现象 | 结论和行动 |
|---|---|
| refresh 最后出现 FAILED (errors=2) | 服务器多出 booking/test_rollout.py。压缩包里的 22 项测试与服务器的 25 项不同。保留服务器测试，修复旧会话白名单和发送中记录可能被 reconcile 删除的问题。以最后的 OK 或 FAILED 判断，测试刻意制造的 400、403、429、500、502 后面有 ok 属正常。原脚本失败后没有继续更新域名和重启服务。 |
| nginx -t 成功，SAN 只列 IP | 已加载域名 80 站点。443 默认站点仍是 IP 证书，域名校验失败，Host 不符还会触发 444。要在同一 IP 上增加独立域名证书与 443 站点。微信商户证书与 HTTPS 无关。 |
| Let's Encrypt 对正确 IP 报 HTTP 403 | 当次请求至少到达了一个 HTTP 入口。旧脚本先在 ECS 上两次取到临时文件才调用 Certbot，不能据此认定独立外网也能成功。可能是备案或接入拦截、WAF/CDN、外网访问策略，也可能是 Nginx 站点或文件权限。先做第 4 节对照测试。 |
| 截图显示实名认证成功 | 域名实名已通过。截图没有证明网站 ICP 备案或阿里云接入已经完成。中国内地 ECS 请在阿里云 ICP 备案控制台核实网站备案、接入状态及适用的小程序备案。 |

## 2　电脑推送，ECS 拉取

解压工程包后的目录叫 SPA-shuqingjz-fixed。以下默认它与已有的后端 Git 仓库同级。在含 manage.py 的本机 Git 仓库根目录执行。此处使用的是新包内的增量补丁，基线为本次上传的 SPA-backend。外层的 SPA 是完整小程序，配置已经匹配，前端无需应用补丁。

```bash
git status --short
git ls-files -- private
git apply --check --index ../SPA-shuqingjz-fixed/backend.patch
git apply --index ../SPA-shuqingjz-fixed/backend.patch
git diff --cached --check
git diff --cached --stat
git ls-files -- private '*.key' '*.pem' '*.p12' '*.env'
git commit -m "Repair checkout and SMS, deploy HTTPS and sealed channel settings"
git push
```

第一条和两次 git ls-files 应为空。若是单仓库，在其根目录给两条 git apply 增加 --directory=SPA-backend，路径按本地实际位置调整。如果只有旧文档不同，在尚未应用补丁的干净工作区，给两条 git apply 命令都增加 --exclude=README.md --exclude=docs/shuqingjz.md 即可跳过文档。若仍失败，不要强制覆盖。先比对完整 SPA-backend 和本地同名文件，合并差异，只提交代码、模板、公开公钥和 deploy/site.sealed。服务器特有的 booking/test_rollout.py 和数据库迁移均保留。

**单独传一次解密文件。** 下载的 shuqingjz.key 放在仓库外，下面假定在 ~/Downloads。密文用随机 AES-256-GCM 密钥加密。这个文件可以解开所有随包凭据，勿推送、分享或放入小程序。传输前核对 SSH 主机指纹。服务器上本来就有 private/app.env，以下只写单独的解密文件。

```bash
chmod 600 ~/Downloads/shuqingjz.key
ssh admin@123.57.250.1 'cd /home/admin/code/SPA_backend && test -f private/app.env && test ! -L private && chmod 700 private && test ! -L private/shuqingjz.key && umask 077 && cat > private/shuqingjz.key && chmod 600 private/shuqingjz.key' < ~/Downloads/shuqingjz.key
ssh admin@123.57.250.1
```

在服务器执行。先用原有流程备份数据库。下面备份环境文件与站点，均在仓库外。若 git status 显示服务端有自己的改动，先保存并合并。原配置文件不应被 Git 跟踪。

```bash
cd /home/admin/code/SPA_backend
umask 077
backup="$HOME/shuhe-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup"
cp -p private/app.env "$backup/app.env"
sudo tar -C /etc -czf - nginx > "$backup/nginx.tar.gz"
git rev-parse HEAD > "$backup/commit"
git status --short
git ls-files -- private
git pull --ff-only
git check-ignore private/app.env private/shuqingjz.key
source "$HOME/miniconda3/etc/profile.d/conda.sh"
conda activate "$(sed -n '2p' private/conda.paths)"
systemctl --user is-active shuhe.service
bash deploy/refresh.sh
```

如用户服务和路径与日志一致，刷新会安装依赖、运行所有测试、检查迁移、写域名、重启并验证数据库健康。没有自动迁移或清库。若仍失败，查看完整 traceback 和以下命令输出。没有 private/conda.paths 时用原 Conda 环境名激活，先执行 bash deploy/spa.sh init。不要同时启动第二套 Gunicorn。

```bash
git status --short -- booking/test_rollout.py
python manage.py test booking --settings=spa.test_settings -v 2
journalctl --user -u shuhe.service -n 40 --no-pager
```

之后每次新登录都需要回到后端目录并激活原环境。以后常规更新仅需 git pull --ff-only 和 bash deploy/refresh.sh，现有 private 不随 Git 更新。

## 3　先测试阿里云短信

在阿里云控制台确认购买的是哪一个产品。下面两条路线选一条，各发送一条真实短信，可能产生费用。只输入已获同意的测试手机号和收到的六位验证码。命令使用数据库限流，无需域名证书、微信登录或小程序 AppSecret。不写入客户、不产生登录会话，不会切换线上短信模式。不要与小程序同时向同一号码请求验证码。

**A　号码认证服务 PNVS → 短信认证**。原工程使用此方式。确认控制台已开通、余额可用、赠送签名“恒创联众”和模板 100001 可用。若实际不同，加 --sign 和 --template 指定控制台配对值。

```bash
python deploy/setup_site.py sms-test
```

**B　短信服务 SMS → 国内短信**。需要已通过审核的验证码签名和对应模板，当前支持模板中仅有一个变量 `${code}`，有效期文案应为 5 分钟。按实际值输入以下两个非密钥参数。同一终端保留 SIGN 与 TEMPLATE 供第 5 节使用。

```bash
read -r -p '已审核的签名名称（不带方括号） ' SIGN
read -r -p '验证码模板 CODE（SMS_开头） ' TEMPLATE
python deploy/setup_site.py sms-test --provider sms --sign "$SIGN" --template "$TEMPLATE"
```

RAM 默认读取密文中的截图转录值。若遇 InvalidAccessKeyId 或 SignatureDoesNotMatch，核对原 CSV 与服务器时间，勿连续试发。可将阿里云原始 CSV 通过 SSH 放到 private/ram.csv 并 chmod 600，脚本将优先读取 CSV。若服务器原 app.env 已有准确的两项 RAM 值，在 sms-test、inspect、sms 命令后添加 --existing-ram 即可直接复用。所有选项都不要求输入新的 RAM 密钥。权限错误查对应产品授权，模板错误查签名、模板及变量。短信发出后等至少 60 秒再在小程序请求新验证码。

## 4　定位 HTTP 403 并启用 HTTPS

先确认 @ 的 A 为 123.57.250.1，存在 AAAA 时 IPv6 必须能访问同一站点，本包模板默认只监听 IPv4。检查安全组、防火墙允许公网 TCP 80、443。只将 8910 和数据库用于内部。按提供的 nginx -T 结果，域名 80 站点已经存在，使用 --existing-http。不要再创建第二个同名 80 站点。

```bash
bash deploy/https.sh check
```

首次域名未配置时新版 check 会明确报错并返回非零，这是诊断结果。继续核对已有站点和上次真实请求的日志。

```bash
sudo cat /etc/nginx/conf.d/shuhe-domain-http.conf
sudo diff -u /etc/nginx/conf.d/shuhe-domain-http.conf deploy/shuqingjz-http.conf
sudo grep -F '/.well-known/acme-challenge/' /var/log/nginx/access.log | tail -20
sudo tail -40 /var/log/nginx/error.log
sudo nginx -t && sudo systemctl reload nginx
bash deploy/https.sh probe --existing-http
```

diff 相同则无输出。保持 probe 窗口打开，把它打印的 curl 命令复制到独立外网电脑上，例如用手机热点，Windows 用 curl.exe。按脚本提示在另一个 SSH 窗口搜索同一随机串，对照来源 IP 和时间。完成后回车清理。旧的 Certbot 随机路径已失效，不能用旧路径复测。

| 结果 | 后续操作 |
|---|---|
| 回环失败 | 确认 80 虚拟主机和下面的 location，检查 namei -l /var/www/shuhe-acme/.well-known/acme-challenge 与 Nginx 错误日志。目录要允许 worker 穿越，文件应可读。 |
| 回环 200，外网 403，源站无对应外网记录 | 先确认该站点开启了访问日志和实际路径，再看外网返回页面是否有备案提示，核实阿里云备案、接入、WAF、防火墙、代理及地区策略。无日志本身不能证明备案拦截。 |
| Nginx 记录外网 403 | 根据 error.log 区分权限拒绝、访问控制、错误 location 和安全模块，仅修正验证目录。 |
| 外网 200 且正文完全一致，CA 仍 403 | 对照 CA 实际请求时间及 token、所有 A/AAAA、CDN 各节点和境外访问限制。使用下方测试 CA，必要时改用 DNS 验证。 |

若已有 80 模板不同，保留业务，在对应 server 内合并这段，普通跳转放在 location / 内。之后 nginx -t、reload 并重新 probe。

```nginx
location ^~ /.well-known/acme-challenge/ {
    root /var/www/shuhe-acme;
    try_files $uri =404;
}
```

**HTTP-01 首选路径**。仅外网检查通过后执行，trial 通过再正式签发。

```bash
bash deploy/https.sh trial --existing-http
bash deploy/https.sh issue --existing-http
```

**DNS-01 备用路径**。若 HTTP 验证受限，可改用以下命令证明域名控制权。两条签发路径选一种。DNS 签发不能解除网站备案阻断或解决 443 访问问题。不要给 Certbot 配置全权限 RAM 密钥。

```bash
sudo certbot certonly --manual --preferred-challenges dns --cert-name shuqingjz.cn -d shuqingjz.cn
```

在阿里云云解析 DNS 为 shuqingjz.cn 增加 TXT，主机记录 _acme-challenge，值按本次 Certbot 提示。在另一终端执行以下命令，确认公网 TXT 与提示一致后回原终端按回车。签发后清理此次 TXT。手动 DNS 模式没有验证钩子不能无人值守续期，需在证书到期前提前重做 DNS 签发并重载，或改用自动化方案。

```bash
dig +short TXT _acme-challenge.shuqingjz.cn
```

**两种路径签发成功后**，先核对证书路径，以下按需要从域名打开管理后台编写。--admin 会公开该域名的后台登录入口并将根路径跳转到 /admin/，保留原 IP 入口。若只希望域名服务小程序，跳过 static 和 acl 并把 enable --admin 改为 enable，此时域名 /admin/ 返回 404。首次启用选好模式，已有不同内容的站点不会被覆盖。

```bash
sudo certbot certificates
bash deploy/spa.sh static
bash deploy/spa.sh acl www-data
bash deploy/https.sh enable --admin
bash deploy/https.sh check
bash deploy/https.sh verify
systemctl list-timers --all | grep -i certbot
```

www-data 为 Ubuntu 默认 Nginx worker，按实际用户替换。缺少 setfacl 时先运行 sudo apt-get install -y acl。仅 HTTP 自动续期路线再执行下列测试。原 IP 证书日志显示到 2026-12-30 21:56:44 UTC 截止，应独立核对原 IP 证书续期与 Nginx 重载，新增域名不会延长 IP 证书有效期。

```bash
sudo certbot renew --cert-name shuqingjz.cn --dry-run
```

在外网电脑执行。预期 SAN 包含 DNS:shuqingjz.cn，健康接口返回 200 和 ok=true，未签名通知返回 400 与 invalid notification。如 ECS 无法通过自身公网地址回环，在外网核对并检查本机 --resolve 结果，不要跳过证书校验。

```bash
openssl s_client -connect shuqingjz.cn:443 -servername shuqingjz.cn </dev/null 2>/dev/null | openssl x509 -noout -dates -ext subjectAltName
curl -i https://shuqingjz.cn/api/health
curl -i https://shuqingjz.cn/api/catalog
curl -i -H 'Content-Type: application/json' -d '{}' https://shuqingjz.cn/api/pay/notify
```

## 5　真机短信登录

微信公众平台 → 开发管理 → 开发设置 → 服务器域名，在 request 合法域名中只填写 https://shuqingjz.cn 。开发者工具导入 SPA 目录，用 AppID wxc7509dfe67c4149b，重新获取项目信息并编译，保持域名与证书校验开启。真机预览或上传体验版并配置体验成员。界面需要定位时按实际用途配置隐私保护指引和接口权限。

```bash
python deploy/setup_site.py inspect
```

inspect 不请求第三方。优先使用 private/app.env 的 WX_APP_SECRET，或当前进程中已经设置的同名变量，也支持 private/wx_app_secret 中仅包含原值的文件。附件未包含该值。若服务器也没有，从开发电脑已有的原值文件传一次，无需手输新密钥。如果原值从未保存且服务器没有，微信登录会停在这里。AppID、APIv3 密钥和支付私钥无法代替它。以下仅在缺失时从电脑执行，文件名按实际改。

```bash
ssh admin@123.57.250.1 'cd /home/admin/code/SPA_backend && umask 077 && test ! -e private/wx_app_secret && cat > private/wx_app_secret' < ~/Downloads/wx_app_secret
```

回到服务器，选第 3 节相同的一种模式。只会要求输入完整白名单手机号。切换后其他号码无法新登录、下单或拉起支付。若有现网业务，先安排维护窗口。

```bash
# A，号码认证
python deploy/setup_site.py sms
```

```bash
# B，普通短信，SIGN 和 TEMPLATE 使用第 3 节的值
python deploy/setup_site.py sms --provider sms --sign "$SIGN" --template "$TEMPLATE"
```

```bash
python manage.py preflight --only sms
systemctl --user restart shuhe.service
systemctl --user is-active shuhe.service
bash deploy/https.sh verify
journalctl --user -u shuhe.service -f
```

真机“我的 → 注册 / 登录”，输入白名单手机号，获取验证码，输入最新六位验证码登录，再检查“我的订单”。Ctrl+C 结束看日志。独立测试收到的验证码不能用于微信登录，必须在小程序重新获取。每次请求使用新的 wx.login 临时码。遇到微信身份校验失败，检查 AppID、对应原 AppSecret、服务器出网以及日志中的微信 errcode。若返回 403 核对测试号码，429 等待限流窗口，不要反复点击。默认同号码每分钟一次、每 24 小时 8 次，全站新配置 30 次，保留服务器已有的总额度。登录与微信 OpenID 绑定。

## 6　微信支付与回调

先在商户平台核对直连商户号 1013282847、AppID 关联、JSAPI/小程序支付权限、实际收款主体和经营类目。核对经授权的真实订单金额与退款安排。白名单是访问限制，成功支付会真实扣款。原定价保留 24 元车费、会员折扣及优惠券，没有改成一分钱。服务或技师列表为空时先在管理后台核对启用状态和价格。

| 项目 | 生效位置 |
|---|---|
| 商户 API 证书序列号 | 650FA0D234455AC091892AC7A40852ACBB1BB6AE |
| 商户签名证书和私钥 | pay 命令写入 private/cert-序列号.pem 和 private/key-序列号.pem，权限 600 |
| 微信支付平台公钥 | deploy/wechat/pub_key.pub，已与 pub_key.zip 比对 |
| 平台公钥 ID | PUB_KEY_ID_0117544040432026122300292197004203，需商户平台核对归属 |
| APIv3 密钥、RAM 和微信登录配置 | private/app.env，按步骤合并，旧值在 private/app.env.bak-* |
| 回调地址 | https://shuqingjz.cn/api/pay/notify，由服务器预下单时传入 |

证书 ZIP 中的 PEM 用于商户签名，APIv3 密钥用于解密通知。无需上传 P12。确认系统时钟同步、原用户对账任务已经安装。若已经有其他对账计划，避免启动两套。

```bash
timedatectl status
python deploy/setup_site.py pay
python manage.py preflight
systemctl --user restart shuhe.service
systemctl --user cat shuhe-reconcile.timer
bash deploy/spa.sh payments
systemctl --user list-timers --all shuhe-reconcile.timer
bash deploy/https.sh verify
```

若原用户服务缺少 timer，且服务目录、环境和管理方式与本指南一致，安装这两个单元后重新执行 payments。

```bash
mkdir -p "$HOME/.config/systemd/user"
install -m 600 deploy/shuhe-reconcile.service deploy/shuhe-reconcile.timer "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
bash deploy/spa.sh payments
```

1. 真机登录后选择已启用的服务、技师和可用时段，填写宁波市完整地址及联系人，检查实际应付金额。下单后退出收银台，查看订单仍为“待支付”。
2. 在同一订单继续支付。核对收款商户和金额后，仅对本人授权的真实订单确认一次。已经扣款但状态未更新时先查单，不要重复支付。
3. 对照微信商户平台、小程序和 Django 后台，核对订单号、交易号、金额。预期状态 booked，支付确认记录只有一条。查看以下日志及数据库摘要。输入商户订单号，不输入密码或支付密钥。

```bash
sudo tail -20 /var/log/nginx/shuhe-notify.log
journalctl --user -u shuhe-reconcile.service -n 30 --no-pager
journalctl --user -u shuhe.service -n 40 --no-pager
read -r -p '本次 SH 开头的商户订单号 ' ORDER_NO
ORDER_NO="$ORDER_NO" python manage.py shell -c 'import os; from booking.models import Order,Receipt; n=os.environ["ORDER_NO"]; print(Order.objects.filter(pk=n).values("id","status","total","transaction_id","paid_at").first()); print(list(Receipt.objects.filter(order_id=n).values("channel","created")))'
```

total 单位为分。通知日志仅记录时间、方法和 HTTP 状态，正常签名通知预期 POST 204 204。verify 产生的 400 是故意发出的无签名请求。channel 为 notify 表示通知先确认，为 query 表示查单先确认，仍需独立核实回调 204。出现 400 检查公钥 ID、平台公钥、时间、APIv3 密钥和代理是否原样转发，500 检查金额、付款人、商户和订单状态。若需退款在商户平台办理并核账，当前代码没有自动退款。

## 7　暂停测试与保管

如需暂停，用以下命令按需停用。不要关掉回调与已产生订单的查单任务，切勿用旧数据库覆盖新交易。

```bash
python deploy/setup_site.py stop-pay
python deploy/setup_site.py stop-sms
systemctl --user restart shuhe.service
```

解密文件只在 inspect、导入和相应的测试命令使用，正常 Web 与查单服务不读取它。验收后可将它移至仓库外的受限离线存储。请单独保管含密钥的备份，切勿上传或打印 app.env、CSV、密钥文件和原始请求。已展示的全权限 RAM 凭据暴露风险很高，建议审计操作记录和费用、尽快缩减权限并轮换已披露的密钥，以上测试步骤没有强制重置。项目附有用于 PNVS 或普通短信的最小权限策略示例 deploy/pnvs-ram.json 和 deploy/sms-ram.json。

## 8　验证范围和官方参考

本地以 SQLite、模拟第三方接口和隔离配置测试。没有登录 ECS 或第三方控制台，未签发真实证书、发送短信或扣款。脚本的本地检查无法确认公网是否被拦截、截图识别值是否能通过阿里云认证、微信公钥 ID 是否对应上传的公钥或 APIv3 密钥是否线上有效。

[阿里云备案阻断排查](https://help.aliyun.com/zh/icp-filing/basic-icp-service/web-site-for-the-record-to-block-1) · [Let’s Encrypt 验证方式](https://letsencrypt.org/zh-cn/docs/challenge-types/) · [Certbot 手册](https://eff-certbot.readthedocs.io/en/stable/using.html) · [Nginx HTTPS](https://nginx.org/en/docs/http/configuring_https_servers.html) · [阿里云短信选型](https://help.aliyun.com/zh/sms/product-overview/selection-guide-for-short-message-service-and-sms-verification-service) · [PNVS 短信认证](https://help.aliyun.com/zh/pnvs/user-guide/sms-authentication-service/) · [微信小程序支付下单](https://pay.wechatpay.cn/doc/v3/merchant/4012791897)
