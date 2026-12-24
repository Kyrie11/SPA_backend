# 舒禾到家 | Ubuntu · admin · 现有 Conda 环境

目标位置：`/home/admin/code/SPA_backend`，本目录直接包含 manage.py。无需 /opt 下的项目、另建虚拟环境、新建 Linux 服务账号或以 root 执行 Django。使用 admin 本人直接登录 SSH，不要用 sudo 启动项目。本文中的命令都是 Bash。遇错请停下。旧部署说明仅存档，勿把本版的服务安装到系统级目录。

## 1. 更新文件与保留已有配置

旧站先备份代码、private、环境文件、迁移历史和数据库。先解压到临时目录核对差异。若服务器代码与上传原包一致，只需更新 spa/settings.py、deploy/ 下的同名文件和新脚本；README.md、docs/、.gitignore 可按需合并。不要删除旧的 booking/migrations/0001_initial.py，不要把 private/ 纳入版本库或打包分享。若目录属于 root，请让管理员一次性移交此项目的所有权，不要扩大整个 home 的权限。

如果以前已经有配置文件，**在 init 前**用已有读取权限迁移到项目 private/app.env，保留原 DJANGO_SECRET_KEY、数据库连接和商户参数。没有读取权限时请管理员安全移交，不要在聊天中粘贴。示例（源文件须可读，目标不存在）：

```bash
cd /home/admin/code/SPA_backend
install -d -m 700 private
test ! -e private/app.env && install -m 600 /实际可读的旧配置路径/app.env private/app.env
```

有微信支付文件时同样安全复制到 private/apiclient_key.pem 和 private/wechatpay_public.pem，权限 600，并把旧配置的 WX_PRIVATE_PATH、WX_PUBLIC_PATH 改为 deploy/app.env.example 中的相对路径。它们相对项目根目录解析；绝对路径也支持。不要复制系统 HTTPS 私钥到项目。若是新部署，直接从第 2 步开始。

## 2. 初始化（只需要已安装好的 Conda 和依赖）

```bash
cd /home/admin/code/SPA_backend
# 如未激活，请先执行 conda activate 实际环境名
whoami
python -c 'import sys; print(sys.executable)'
bash deploy/spa.sh init
bash deploy/spa.sh test
nano private/app.env
```

init 记录 Conda 根目录和当前环境前缀到 private/conda.paths；不会安装包，也不会替换现有 app.env。换 Conda 环境时重新 init 并重启用户服务。服务通过 conda.sh 激活记录的环境，直接执行该环境的 Python。新文件自动生成随机 Django 密钥。默认 SPA_DOMAIN=123.57.250.1（不含协议或路径），DB_HOST=127.0.0.1，DB_PORT=3306，DB_NAME=shuhe，DB_USER=shuhe。按实际修改这些项和 DB_PASSWORD。带空格或 # 的值按 dotenv 语法加引号。不要 source 这个文件。未配置微信、短信不影响后台浏览，但不能上线真实支付或短信。

直接使用 python manage.py 的默认配置是 private/app.env，显式环境变量优先；SPA_ENV 可指定另一个文件。脚本固定选择项目的 private/app.env。不要在 Conda、shell、systemd 用户环境中重复导出同名业务变量；切换前清除旧 SPA_ENV、DJANGO_SETTINGS_MODULE 并核对目标数据库。不要使用测试配置运行站点。

## 3. MySQL 和首次建表

使用现有 MySQL 8 InnoDB、utf8mb4_bin 和普通应用账号。没有数据库时请 DBA 先建立独立库与账号、配置时区数据。示例仅供 DBA 在 MySQL 管理客户端执行，已有库或用户不重复执行：

```sql
CREATE DATABASE shuhe CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER 'shuhe'@'127.0.0.1' IDENTIFIED BY '替换为单独生成的强密码';
GRANT SELECT,INSERT,UPDATE,DELETE,CREATE,ALTER,INDEX,DROP,REFERENCES ON shuhe.* TO 'shuhe'@'127.0.0.1';
```

```bash
cd /home/admin/code/SPA_backend
bash deploy/spa.sh check
python manage.py showmigrations booking
```

**新空库且代码中尚无迁移**，首次执行下面命令，生成文件须保存进版本管理：

```bash
python manage.py makemigrations booking
python manage.py migrate --plan
python manage.py migrate
python manage.py seed
python manage.py createsuperuser
```

**旧库**：先带回旧的迁移文件，查看 `python manage.py migrate --plan`。本次仅改部署配置，没有变更模型。不重复初始化，不对旧库重新生成初始迁移。旧库有表但迁移文件缺失时停止并恢复原迁移文件。正常只需 `python manage.py migrate --check`。首次建表后 DBA 可撤销 CREATE、ALTER、INDEX、DROP、REFERENCES，后续结构迁移单独授权。没有管理员账号时再运行 createsuperuser。

## 4. 静态文件和 Nginx

```bash
bash deploy/spa.sh static
python manage.py check --deploy
```

默认使用项目内 staticfiles/。如系统 Nginx 的工作进程以 www-data 运行，并且你确认允许它穿越这些父目录，可执行：

```bash
bash deploy/spa.sh acl www-data
```

该命令为指定用户授予 /home/admin、/home/admin/code、项目根目录的穿越权限，不赋予列举权限；对 staticfiles 内的目录和文件授予读取所需的 ACL。private 应保持 700。执行前核对已有 ACL，尤其是共享目录的权限掩码；若不允许授予 home 穿越权限，改用下面的替代法。若没有 setfacl，请管理员安装 acl，或采用替代法。重新收集静态资源后重复 acl 命令。禁止 chmod -R 777、禁止将项目根目录设为 Nginx root。不要用 root 加载指向普通用户可写 Nginx 配置的符号链接或 include。

**已有 HTTPS 站点**：继续使用原证书、续期任务、访问控制和代理设置。Gunicorn 仍在 127.0.0.1:8910。若已有根路径跳转，不要重复添加。管理员按需在原 HTTPS server 中修改对应项：

```nginx
location = / { return 302 /admin/; }
location /static/ {
    alias /home/admin/code/SPA_backend/staticfiles/;
    disable_symlinks on;
}
```

原代理须覆盖 Host、X-Forwarded-Proto、X-Real-IP 和 X-Forwarded-For，详见 deploy/nginx.conf。确认后由管理员执行 `nginx -t && systemctl reload nginx`。如果系统只安装了 Nginx 而还没有配置 HTTPS，先让管理员准备与访问 IP 匹配的可信证书。deploy/nginx.conf 可供独立新站参考，自包含，不需要另装 shuhe-proxy.inc；先核对证书、验证路径、默认站点和限流区是否冲突。不要禁用 HTTPS 或安全 Cookie。建议后台仅向管理网络开放，注意登录路径的单独 location，不能拦截微信支付回调。

**替代法（不穿越 home，或保留已有 alias）**：由管理员一次性准备单独的静态文件发布目录并授权给 admin 写入，Nginx 仅可读取，alias 指向该目录。每次收集后由 admin 执行 `rsync -rt --chmod=D755,F644 staticfiles/ /实际静态发布目录/`，无需对 home 执行 acl。仅同步静态资源，严禁同步 private。不需要同时做两种方案。

## 5. 启动和维护

```bash
bash deploy/spa.sh install
systemctl --user status shuhe.service --no-pager
loginctl show-user admin -p Linger
```

install 将三个 unit 复制到用户配置目录（默认 ~/.config/systemd/user/，同名普通文件会更新），仅启用和重启 Web，然后访问本机健康接口。不会修改系统服务、Nginx 或数据库表结构。若以前确实有系统级同名服务，先请管理员安排切换，避免两个 Web 进程占用同一端口、两套对账任务同时运行；有真实订单时应安排不中断的回调与查单处理。若旧系统服务依赖旧路径，在验收之前不要删除旧文件。

需要开机运行并在 SSH 退出后继续运行时，如 Linger=no，可执行 `loginctl enable-linger admin`，若策略不允许则请管理员一次性开通。若提示无法连接用户总线，直接以 admin SSH 登录并确认 systemd 用户会话可用。也可前台运行 `bash deploy/spa.sh web` 检查日志（仅限端口空闲，Ctrl+C 退出；不要和用户服务同时运行）。

```bash
systemctl --user restart shuhe.service
systemctl --user stop shuhe.service
systemctl --user start shuhe.service
journalctl --user -u shuhe.service -n 80 --no-pager
curl -fsS -H 'X-Forwarded-Proto: https' http://127.0.0.1:8910/api/health
curl -fsS -IL https://123.57.250.1/
curl -fsSI https://123.57.250.1/static/admin/css/base.css
```

预期本机健康接口返回 ok=true，公网根路径最终进入后台登录页，CSS 返回 200。公网测试可在电脑上运行。不需要向公网开放 8910 或 MySQL。不要把未脱敏日志或配置发给他人。

## 6. 对账与业务

新装仅看后台时不启用对账。正式业务前核实小程序 HTTPS 域名、商户和 AppID 绑定、微信公钥模式、短信权限、回调可达性以及加密备份，先在受控环境完整联调。配置无误并确认没有其他定时或手工对账进程后：

```bash
bash deploy/spa.sh payments
systemctl --user list-timers shuhe-reconcile.timer
journalctl --user -u shuhe-reconcile.service -n 50 --no-pager
```

payments 先执行 preflight，本地检查不证明远端权限正确。此命令只在 Web 服务安装完毕后运行。若是已上线的迁移，须及时切换旧定时器并核实运行。本项目 API 和表结构见 DATABASE.md，业务与验收细节参考 docs/legacy-deployment.md 第 7–9 节；不要使用其中的旧系统命令。
