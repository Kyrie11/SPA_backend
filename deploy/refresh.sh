#!/usr/bin/env bash
# 适用于已通过本项目用户级服务安装的后台。在已激活的原项目 Conda 环境中运行。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
[[ $EUID != 0 && -n ${CONDA_PREFIX:-} ]] || { echo '请以原项目普通用户登录，先激活原 Conda 环境'; exit 1; }
[[ -f private/app.env && ! -L private/app.env && ! -L private ]] || { echo '缺少原服务器 private/app.env。先核对部署目录和配置文件位置。'; exit 1; }
[[ -z $(git ls-files -- private) ]] || { echo 'private 已被 Git 跟踪，请先处理'; exit 1; }
systemctl --user is-active --quiet shuhe.service || { echo '未检测到正在运行的用户级 shuhe.service，按文档使用原进程管理器'; exit 1; }
if [[ -e private/conda.paths ]]; then
    [[ "$(sed -n '2p' private/conda.paths)" == "$CONDA_PREFIX" ]] || { echo '请先激活 private/conda.paths 第二行记录的原环境'; exit 1; }
fi
"$CONDA_PREFIX/bin/python" -m pip install -r requirements.txt
"$CONDA_PREFIX/bin/python" -m pip check
bash deploy/spa.sh init
if [[ -f booking/test_rollout.py ]]; then echo "检测到额外的 booking/test_rollout.py，将与包内全部测试一起执行"; fi
bash deploy/spa.sh test
python manage.py check --database default
python manage.py migrate --check
python deploy/setup_site.py domain
systemctl --user restart shuhe.service
for ((i=0;i<20;i++)); do
    if curl --noproxy '*' -fsS --max-time 3 -H 'Host: shuqingjz.cn' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8910/api/health 2>/dev/null | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true'; then
        echo 'Django 本机健康检查通过，下一步检查 Nginx'
        exit 0
    fi
    sleep 1
done
echo '请运行 journalctl --user -u shuhe.service -n 40 --no-pager 排查'
exit 1
