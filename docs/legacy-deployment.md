> 历史归档，已停用。请勿按下文部署或配置短信、密钥。当前说明见包内《上线指南.md》和 README.md。

# 历史资料｜原系统级部署与联调

> 本文件仅归档旧版文档。当前压缩包中的服务模板已改为用户级，不能再用旧命令安装到系统级目录！请按根目录 README.md 操作。第 7–9 节的业务规则、验收清单仍可参考，运维命令和路径以新文档为准。

与 SPA-小程序-联调版.zip 配套。普通直连商户、微信支付公钥模式、单城市、同机 MySQL。没有 Node、Redis、Celery 依赖。以下是 Ubuntu 24.04 + Python 3.12 + 现有 MySQL 8.0.11 以上（InnoDB）的新站示例，命令使用 Bash。若是 Alibaba Cloud Linux、宝塔、Docker、已有 Nginx 或 MySQL 远端部署，不要覆盖已有配置，先做快照，检查系统、域名、端口和备份策略。不要把后端包导入微信开发者工具。

## 1. 准备

- 用自己的域名代替 spa.example.com，添加 A 记录指向 123.57.250.1。确认服务器对外域名、备案、微信类目及交易管理要求，配好 HTTPS，再用真实设备。安全组仅为此站开放 80/443，SSH 仅限管理来源；不要对外开放 MySQL 或 8910。确保时间同步。
- 微信小程序：核实 project.config.json 的 AppID，取得 AppSecret，开通位置接口、如实填写隐私保护指引。配置 request 合法域名为 HTTPS 域名（不含 /api）。
- 微信支付：开通 JSAPI/小程序支付且绑定 AppID。准备普通商户号、商户 API 证书序列号（不是公钥 ID）、商户 API 私钥、32 字节 APIv3 密钥、微信支付公钥及其 PUB_KEY_ID_...。必须确认公钥模式已生效；旧平台证书模式或过渡期混合回调不适用本包。不要将聊天里未核验来源的公钥直接作为信任根。从商户平台重新下载核对。后端下单会传入 https://你的域名/api/pay/notify ，不带结尾斜杠，保持回调公网可达，不得拦截微信支付头或重写报文。
- 阿里云短信：开通国内短信，完成资质、签名报备和验证码模板审核；模板只含一个变量，如 ${code}，验证码 6 位、有效 5 分钟。仅给专用 RAM 身份授予实际所需 SendSms 权限，启用余额、频次和防盗刷告警。若购买的是短信认证产品而非 Dysmsapi，请勿混用。

## 2. 上传（在自己电脑上，修改 SSH 用户和文件路径）

```bash
scp 'SPA-Django后台.zip' ubuntu@123.57.250.1:~/shuhe.zip
ssh ubuntu@123.57.250.1 'umask 077; mkdir -p ~/shuhe-keys; chmod 700 ~/shuhe-keys'
scp apiclient_key.pem wechatpay_public.pem ubuntu@123.57.250.1:~/shuhe-keys/
ssh ubuntu@123.57.250.1
```

## 3. 在服务器上执行（首装，分段执行，遇错停止）

```bash
cat /etc/os-release
mysql --version
timedatectl status
sudo ss -lntp
sudo apt-get update
sudo apt-get install -y python3-venv python3-dev build-essential default-libmysqlclient-dev pkg-config nginx unzip certbot python3-certbot-nginx openssl
sudo useradd --system --home-dir /opt/shuhe --shell /usr/sbin/nologin shuhe
sudo install -d -o root -g root -m 755 /opt/shuhe
sudo unzip -n ~/shuhe.zip -d /opt/shuhe
sudo chown -R root:root /opt/shuhe
sudo chmod -R a+rX /opt/shuhe
cd /opt/shuhe
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install --upgrade pip
sudo .venv/bin/python -m pip install -r requirements.txt
sudo .venv/bin/python -m pip check
.venv/bin/python -m pip freeze | sudo tee /opt/shuhe/requirements.lock >/dev/null
.venv/bin/python manage.py test booking --settings=spa.test_settings -v 2
```

测试使用内存 SQLite，不发短信、不访问微信。测试失败先修复，不要跳过；这不能替代 MySQL 并发、真机、商户联调。依赖首次按版本范围解析，安装后保留生成的 requirements.lock 和整个部署快照。

## 4. 新建独立库和应用账号

以下假设 `sudo mysql` 能以本地 DBA 身份连接。若实际需密码，用 `mysql -u root -p` 交互登录并手动执行对应 SQL；不要在命令行写密码。若库或用户已存在，先检查，勿重复执行本段。脚本不删除已有数据库。先确认默认引擎为 InnoDB。

```bash
sudo mysql -e "SELECT VERSION(), @@default_storage_engine, CONVERT_TZ(NOW(),'+00:00','Asia/Shanghai');"
# 如果时间转换结果为 NULL，先与 DBA 确认再按 MySQL 指引加载时区表；新装同机 MySQL 可用：
# mysql_tzinfo_to_sql /usr/share/zoneinfo | sudo mysql mysql
sudo install -d -o root -g shuhe -m 750 /etc/shuhe
sudo install -o root -g shuhe -m 640 deploy/app.env.example /etc/shuhe/app.env
sudo install -o root -g shuhe -m 640 ~/shuhe-keys/apiclient_key.pem /etc/shuhe/apiclient_key.pem
sudo install -o root -g shuhe -m 640 ~/shuhe-keys/wechatpay_public.pem /etc/shuhe/wechatpay_public.pem
DBPASS="$(openssl rand -hex 24)Aa7!"
DJKEY=$(openssl rand -hex 48)
sudo mysql <<SQL
CREATE DATABASE shuhe CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER 'shuhe'@'127.0.0.1' IDENTIFIED BY '${DBPASS}';
GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,ALTER,INDEX,DROP,REFERENCES ON shuhe.* TO 'shuhe'@'127.0.0.1';
SQL
sudo sed -i '/^DB_PASSWORD=/d; /^DJANGO_SECRET_KEY=/d' /etc/shuhe/app.env
printf '\nDB_PASSWORD=%s\nDJANGO_SECRET_KEY=%s\n' "$DBPASS" "$DJKEY" | sudo tee -a /etc/shuhe/app.env >/dev/null
unset DBPASS DJKEY
sudoedit /etc/shuhe/app.env
sudo chown root:shuhe /etc/shuhe/app.env
sudo chmod 640 /etc/shuhe/app.env
```

填写 SPA_DOMAIN（纯域名，不加协议、端口、路径），WX_APP_SECRET、WX_MCH_ID、WX_SERIAL（十六进制不带冒号）、WX_PUBLIC_ID、WX_V3_KEY、RAM Key 和 Secret、SMS_SIGN（不加方括号）、SMS_TEMPLATE、SMS_CODE_FIELD。其余变量参见 deploy/app.env.example。域名不能是示例值。用单引号包裹含空格或 # 的值。不要把配置、私钥或日志发到聊天或代码仓库。妥善保存本地加密备份后删除服务器 home 目录中转密钥。若暂缺外部凭证可以先建库查看后台，但不能进行相应真实业务。上线前必须执行 preflight。

## 5. 建表、管理员与进程

```bash
cd /opt/shuhe
sudo .venv/bin/python manage.py makemigrations booking
sudo .venv/bin/python manage.py migrate --plan
sudo .venv/bin/python manage.py migrate
sudo .venv/bin/python manage.py seed
sudo .venv/bin/python manage.py createsuperuser
sudo .venv/bin/python manage.py collectstatic --noinput
sudo .venv/bin/python manage.py check --deploy
sudo -u shuhe .venv/bin/python manage.py preflight
sudo mysql -e "REVOKE CREATE,ALTER,INDEX,DROP,REFERENCES ON shuhe.* FROM 'shuhe'@'127.0.0.1';"
sudo cp deploy/shuhe.service deploy/shuhe-reconcile.service deploy/shuhe-reconcile.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now shuhe.service shuhe-reconcile.timer
sudo systemctl status shuhe.service shuhe-reconcile.timer --no-pager
curl -H 'X-Forwarded-Proto: https' http://127.0.0.1:8910/api/health
```

首次自动按 booking/models.py 生成 booking/migrations/0001_initial.py；必须保留并纳入此部署的版本管理，不要在每台服务器独立重复生成。更新时先备份，只短时恢复所需 DDL 权限，执行 migrate 后撤销。`check --deploy` 的 HSTS 子域及预加载选项请根据整个域名体系评估，不要盲目打开。创建的管理员自行设置强密码，无预设账号。通过应用权限分配日常运营账户，不要多人共用超级管理员。

## 6. Nginx 和 TLS

```bash
cd /opt/shuhe
DOMAIN=spa.example.com  # 必须替换成刚才 SPA_DOMAIN 的真实值
getent ahostsv4 "$DOMAIN"
sudo install -m 644 deploy/shuhe-proxy.inc /etc/nginx/shuhe-proxy.inc
sed "s/spa.example.com/$DOMAIN/g" deploy/nginx.conf | sudo tee /etc/nginx/sites-available/shuhe >/dev/null
sudo ln -s /etc/nginx/sites-available/shuhe /etc/nginx/sites-enabled/shuhe
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d "$DOMAIN" --redirect
sudo nginx -t && sudo systemctl reload nginx
sudo certbot renew --dry-run
curl -fsS "https://$DOMAIN/api/health"
curl -fsS "https://$DOMAIN/api/catalog"
```

已有证书请使用原运维流程配置 HTTPS，不要重复申请；如使用 CDN/WAF，须另行正确设置受信代理真实来源、保留支付头和原始通知体。建议在 Nginx 对 `/admin/` 与优先匹配的 `/admin/login/` 同时加管理 IP 白名单或走 VPN。不要限制支付回调。后台入口 `https://你的域名/admin/`。Nginx 模板仅用于新站。若不用 Debian 的 sites-enabled 布局应按现有站点结构调整。

## 7. 小程序

在开发电脑解压 SPA-小程序-联调版.zip，只导入含 project.config.json 的根目录。编辑 config.js：api 写 `https://真实域名/api`，不带末尾斜杠。核对 project.config.json、后台 AppID 与商户绑定一致，配置热线、在线客服。公众平台填 request 合法域名和位置权限；如实披露手机号、位置、联系信息用途、保存期限及删除/纠正途径。打开域名校验，真机预览。地址页点使用当前位置，确认地图点并补门牌；不授权可手填完整区县，如鄞州区。坐标为 GCJ-02；区县白名单与坐标粗范围不是严格电子围栏，不自动派单。上传前核实 data/staff.js、图像授权、客服、指引图片、服务范围与人员。示例技师只用于初始化，真实资料两端保持一致。

## 8. 运营规则

- 后台服务与价格按元输入，可批量编辑并保存上下架。服务列表重新进入、结算页重新显示或数量变动时重新询价。创建订单时核对客户所见金额；已创建订单锁价。车费 24 元；免费开通会员服务费 95 折。规则在 booking/commerce.py。
- 首单券默认关闭。可编辑两个示例或新增，设面额、折前服务费门槛、生效区间、指定客户（空为全部新客），勾选启用。面额不能超过折后服务费，车费不抵扣。首次结算可用券按金额降序，默认选最大，可切换或不使用。不是每人发两张可叠加券。一个账号限一个待付单；无论用不用券，首次确认付款后不再享有新客资格，未付取消/确认关闭不消耗。按手机号与本小程序 OpenID 一对一绑定，不是实名去重；旧演示数据不会导入，历史真实客户请上线前完成首付记录迁移。
- 管理员可按手机号、订单号、日期或技师查询；详情查看地址、备注和定位。操作菜单可单笔查单、将已结束且已支付订单置为已完成。没有手动改为已支付的按钮。首页金额是本地确认收款的订单总额，不是商户净结算。未包含自动退款、微信发货管理上报、自动派单、路程缓冲、实时技师 GPS、跨账号换绑。退款需商户平台与人工对账流程，后台不自动回写退款；首单资格不自动恢复。若平台要求交易履约上报，请另行完成后再发布。

## 9. 验收与维护

1. 真机检查拒绝定位后可手填、正常定位点选、门牌、地址快照、个人用户名修改及重新登录；验证短信后台签名与模板，检查错误次数、过期、一次性登录。测试短信及付款会产生实际费用。
2. 首单券分别开 100、200 两档；298 元项目未入会加 24 元车费，抵 100 后应付 222，抵 200 后应付 122。会员抵 100 后应付 207.10。测试改价后确认、重复提交、两个用户抢同一时段；未付取消应释放，断网或验签失败不应误报成功。
3. 受控真实小额订单验证调起、取消、付款、回调、查单、定时关单及第二单无券。对照微信支付交易号、订单号、金额、后台支付确认记录；回调须返回 204。回调延迟后查单可以补记。过期时如果微信状态不明，宁可保留占用，由管理员核查。微信公钥、证书轮换须先规划兼容窗口。不要关闭验签来排错。
4. 监控下方日志、异常待支付记录、短信余额与数据库空间，安排加密异地备份和恢复演练。对手机号、地址、定位、备注、订单明细按实际要求执行授权、审计、保存期限和到期删除；本实现数据库中业务字段可读，需要限制 DBA、加密磁盘和备份。

```bash
sudo journalctl -u shuhe -u shuhe-reconcile --since today --no-pager
sudo systemctl list-timers shuhe-reconcile.timer
sudo systemctl restart shuhe.service
sudo systemctl start shuhe-reconcile.service
cd /opt/shuhe
sudo -u shuhe .venv/bin/python manage.py changepassword 你的管理用户名
umask 077
sudo mysqldump --single-transaction --no-tablespaces shuhe | gzip > "$HOME/shuhe-$(date +%F-%H%M%S).sql.gz"
```

修改配置后重启 Web 服务。定时器每轮运行结束约 60 秒后重启；避免与手工批处理重复。维护时先停止新单入口，确保旧单继续查单、确认支付，切勿直接用旧数据库覆盖已有付款记录。
