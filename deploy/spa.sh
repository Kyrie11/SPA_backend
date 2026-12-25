#!/usr/bin/env bash
# 用法：bash deploy/spa.sh init | test | check | static | acl | install | web | payments
set -eo pipefail
umask 077
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $EUID != 0 ]] || fail '请直接以普通用户 admin 登录，不要用 sudo 运行此脚本。'
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
root=$(pwd -P)
cmd=${1:-help}
case "$cmd" in
  init)
    [[ -n ${CONDA_PREFIX:-} && -x "$CONDA_PREFIX/bin/python" ]] || fail '请先激活项目 Conda 环境。'
    base=$(conda info --base)
    [[ -r "$base/etc/profile.d/conda.sh" ]] || fail '当前 Conda 安装缺少 etc/profile.d/conda.sh。'
    "$CONDA_PREFIX/bin/python" -c 'import django, gunicorn, MySQLdb, dotenv; print("Django", django.get_version())'
    [[ ! -L private ]] || fail 'private 不能是符号链接。'
    mkdir -p private
    chmod 700 private
    [[ ! -L private/app.env ]] || fail '请将配置保存为普通文件。'
    "$CONDA_PREFIX/bin/python" - <<'PY'
from pathlib import Path
import secrets
p=Path('private/app.env')
if not p.exists():
    template=Path('deploy/app.env.example').read_text(encoding='utf-8')
    lines=[('DJANGO_SECRET_KEY='+secrets.token_hex(48)) if line=='DJANGO_SECRET_KEY=' else line for line in template.splitlines()]
    with p.open('x',encoding='utf-8') as f:
        f.write('\n'.join(lines)+'\n')
    print('已生成 private/app.env；请配置 MySQL 连接。已有系统迁移时请保留旧密钥。')
else:
    print('保留原有 private/app.env，没有重置密码或密钥。')
p.chmod(0o600)
PY
    tmp=$(mktemp private/conda.XXXXXX)
    printf '%s\n%s\n' "$base" "$CONDA_PREFIX" >"$tmp"
    mv -f -- "$tmp" private/conda.paths
    printf '已记录 Conda 环境：%s\n' "$CONDA_PREFIX"
    exit 0 ;;
  acl)
    worker=${2:-www-data}
    [[ $worker =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || fail 'worker 用户名不合法。'
    id "$worker" >/dev/null
    command -v setfacl >/dev/null || fail '缺少 setfacl；请管理员安装 acl，或按 README 使用单独的静态目录。'
    [[ "$root" == /home/admin/code/SPA_backend && -d staticfiles && ! -L staticfiles && -f staticfiles/admin/css/base.css ]] || fail '请在约定目录先收集静态文件。'
    setfacl -m "u:$worker:--x" /home/admin /home/admin/code "$root"
    find staticfiles -type d -exec setfacl -m "u:$worker:r-x" {} +
    find staticfiles -type f -exec setfacl -m "u:$worker:r--" {} +
    printf '已为 %s 配置父目录穿越及静态资源读取 ACL；没有修改 private。\n' "$worker"
    exit 0 ;;
  install|web|reconcile|test|static|check|payments) ;;
  *) echo 'bash deploy/spa.sh {init|test|check|static|acl [www-data]|install|web|payments|reconcile}'; exit 2 ;;
esac
[[ -r private/conda.paths ]] || fail '请先在正确的 Conda 环境执行 bash deploy/spa.sh init。'
mapfile -t paths < private/conda.paths
[[ ${#paths[@]} == 2 && -r "${paths[0]}/etc/profile.d/conda.sh" && -x "${paths[1]}/bin/python" ]] || fail 'Conda 目录失效，请重新执行 init。'
source "${paths[0]}/etc/profile.d/conda.sh"
conda activate "${paths[1]}"
cd -- "$root"
py="${paths[1]}/bin/python"
export SPA_ENV="$root/private/app.env" DJANGO_SETTINGS_MODULE=spa.settings PYTHONDONTWRITEBYTECODE=1
case "$cmd" in
  test) exec "$py" manage.py test booking --settings=spa.test_settings -v 2 ;;
  check)
    "$py" manage.py check --database default
    "$py" manage.py shell -c 'from django.db import connection; c=connection.cursor(); c.execute("SELECT DATABASE()"); print("已连接数据库:", c.fetchone()[0]); c.close()' ;;
  static) exec "$py" manage.py collectstatic --noinput ;;
  web) exec "$py" -m gunicorn spa.wsgi:application --bind 127.0.0.1:8910 --workers 2 --threads 3 --timeout 45 --error-logfile - ;;
  reconcile) exec "$py" manage.py reconcile ;;
  install)
    [[ "$root" == "$HOME/code/SPA_backend" && "$root" == /home/admin/code/SPA_backend ]] || fail '请用 admin 登录，并将含 manage.py 的项目置于 /home/admin/code/SPA_backend。'
    if systemctl is-active --quiet shuhe.service; then fail '系统级 shuhe.service 仍在运行，请先安排切换，避免端口冲突。'; fi
    "$py" manage.py check --database default
    "$py" manage.py migrate --check
    [[ -f staticfiles/admin/css/base.css ]] || fail '请先执行 bash deploy/spa.sh static。'
    "$py" - <<'PY'
from pathlib import Path
import socket,subprocess
if subprocess.run(['systemctl','--user','is-active','--quiet','shuhe.service']).returncode:
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.bind(('127.0.0.1',8910))
        except OSError as e: raise SystemExit('8910 不可用，请先停止原有进程再切换：'+str(e))
PY
    units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
    mkdir -p "$units"
    for name in shuhe.service shuhe-reconcile.service shuhe-reconcile.timer; do
        [[ ! -L "$units/$name" ]] || fail "已有同名链接，请人工核对 $units/$name"
        install -m 600 "deploy/$name" "$units/$name"
    done
    systemctl --user daemon-reload
    systemctl --user enable shuhe.service
    systemctl --user restart shuhe.service
    for ((i=0; i<25; i++)); do
        if curl --noproxy '*' --max-time 2 -fsS -H 'X-Forwarded-Proto: https' http://127.0.0.1:8910/api/health 2>/dev/null | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true' && systemctl --user is-active --quiet shuhe.service; then
            echo 'Web 服务已启动，数据库健康检查正常。此命令不会启用对账定时器。'; exit 0
        fi
        sleep 1
    done
    fail '未通过健康检查，请执行 journalctl --user -u shuhe.service -n 60 --no-pager。' ;;
  payments)
    if systemctl is-active --quiet shuhe-reconcile.timer || systemctl is-active --quiet shuhe-reconcile.service; then fail '旧系统对账任务仍在运行，不能开启第二套。'; fi
    "$py" manage.py preflight --only pay
    systemctl --user enable --now shuhe-reconcile.timer ;;
esac
