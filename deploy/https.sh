#!/usr/bin/env bash
# 在 Ubuntu Nginx + Certbot 上执行。仅维护本站点的两个专用文件。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
host=shuqingjz.cn
webroot=/var/www/shuhe-acme
live=/etc/letsencrypt/live/$host
dir=/etc/nginx/conf.d
http="$dir/shuhe-domain-http.conf"
https="$dir/shuhe-domain-https.conf"
fail(){ printf '%s\n' "$*" >&2; exit 1; }
check_local(){
    sudo nginx -t
    sudo nginx -T 2>/dev/null | grep -E '(^# configuration file|server_name .*shuqingjz[.]cn|listen .*443|ssl_certificate |include .*/conf[.]d/|return 444)' || true
    echo "请核对根域名 A 记录为 123.57.250.1，若有 AAAA 必须同时支持 IPv6"
    getent ahosts "$host" | awk '{print $1}' | sort -u || true
    if command -v dig >/dev/null; then
        echo 'DNS A / AAAA'
        dig +short "$host" A
        dig +short "$host" AAAA
    fi
    echo "当前 443 证书（以 SNI 选择）"
    timeout 10 openssl s_client -connect 127.0.0.1:443 -servername "$host" </dev/null 2>/dev/null |
        openssl x509 -noout -subject -issuer -dates -ext subjectAltName || true
    if ! curl --noproxy '*' -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/api/health" | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true'; then
        echo '警告：当前本机域名证书或 API 健康检查未通过。nginx -t 成功只说明配置语法通过。' >&2
        return 1
    fi
    echo '域名证书和本机 API 健康检查通过'
}
put_site(){
    local src=$1 dst=$2 check
    if sudo test -e "$dst" || sudo test -L "$dst"; then
        sudo cmp -s "$src" "$dst" || fail "$dst 已存在且内容不同，请备份并手动合并"
    else
        sudo install -o root -g root -m 0644 "$src" "$dst"
        if ! check=$(sudo nginx -t 2>&1) || grep -Fqi 'conflicting server name "shuqingjz.cn"' <<<"$check"; then
            echo "$check" >&2
            sudo rm -f -- "$dst"
            fail '配置有冲突，已撤回本次新增的文件，未重载'
        fi
    fi
    check=$(sudo nginx -T 2>&1) || fail 'Nginx 配置检查失败'
    grep -Fq "# configuration file $dst:" <<<"$check" || fail "Nginx 未加载 $dst，请检查 http 上下文 conf.d 引入"
    if grep -Fqi 'conflicting server name "shuqingjz.cn"' <<<"$check"; then
        fail '已有同名虚拟主机，请手动合并'
    fi
    sudo systemctl reload nginx
}
verify(){
    local base="https://$host" reply
    curl --noproxy '*' -fsS --max-time 10 --resolve "$host:443:127.0.0.1" "$base/api/health" | grep -E '"ok"[[:space:]]*:[[:space:]]*true'
    curl --noproxy '*' -fsS --max-time 10 "$base/api/health" | grep -E '"ok"[[:space:]]*:[[:space:]]*true'
    reply=$(curl --noproxy '*' -sS --max-time 10 -w '|%{http_code}' -H 'Content-Type: application/json' -d '{}' "$base/api/pay/notify")
    [[ $reply == *'invalid notification'*'|400' ]] || fail '未签名通知预期 Django 返回 400 和 invalid notification，请检查回调转发'
    echo '本机 SNI 与本服务器域名请求正常，未签名通知被拒绝。仍需从外网检查和核对真实支付通知。'
}
probe(){
    sudo nginx -t
    sudo install -d -m 0755 "$webroot/.well-known/acme-challenge"
    if [[ ${1:-} != --existing-http ]]; then
        put_site shuqingjz-http.conf "$http"
    fi
    # 模拟真实挑战的 URL 和正文形态。随机值不包含任何账户凭据。
    token=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n')
    expected="$token.$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n')"
    file="$webroot/.well-known/acme-challenge/$token"
    url="http://$host/.well-known/acme-challenge/$token"
    trap 'sudo rm -f -- "$file"' EXIT
    printf '%s' "$expected" | sudo tee "$file" >/dev/null
    sudo chmod 0644 "$file"
    local reply
    reply=$(curl --noproxy '*' -sS --max-time 10 --resolve "$host:80:127.0.0.1" -w '|%{http_code}' "$url") ||
        fail '回环访问失败，请检查 80 端口和域名站点'
    [[ $reply == "$expected|200" ]] || fail "回环验证未通过，HTTP ${reply##*|}，检查 location 和目录权限"
    echo '回环验证通过。'
    reply=$(curl --noproxy '*' -sS --max-time 12 -w '|%{http_code}' "$url") || reply='|000'
    if [[ $reply != "$expected|200" ]]; then
        echo "从 ECS 按域名访问未通过，HTTP ${reply##*|}。检查 DNS、回环路由、代理或拦截。"
    else
        echo 'ECS 按域名访问通过，仍需独立外网确认。'
    fi
    if [[ $action == probe ]]; then
        printf '保持窗口打开。在另一网络运行以下命令（Windows 使用 curl.exe）\ncurl --noproxy "*" -i --max-time 15 "%s"\n预期 HTTP 200，正文精确匹配\n%s\n' "$url" "$expected"
        printf '在另一 SSH 窗口核对访问记录\nsudo grep -F -- "%s" /var/log/nginx/access.log | tail -10\n' "$token"
        read -r -p '外网测试结束后按回车清理临时文件 ' || true
    elif [[ $reply != "$expected|200" ]]; then
        fail '本次没有调用 Certbot。请执行 probe 分段检查。'
    fi
}
action=${1:-check}
case "$action" in
    check) check_local ;;
    probe|issue|trial)
        [[ $# -eq 1 || ( $# -eq 2 && $2 == --existing-http ) ]] || fail '可选参数仅支持 --existing-http'
        probe "${2:-}"
        if [[ $action != probe ]]; then
            command -v certbot >/dev/null || fail '请先安装 Certbot'
            opts=(--keep-until-expiring)
            if [[ $action == trial ]]; then opts=(--dry-run); fi
            sudo certbot certonly --webroot -w "$webroot" --cert-name "$host" -d "$host" "${opts[@]}"
            if [[ $action == trial ]]; then echo '测试 CA 验证完成，未保存正式证书。'
            else echo '证书申请完成，执行 bash deploy/https.sh enable'; fi
        fi ;;
    enable)
        sudo openssl x509 -in "$live/fullchain.pem" -noout -checkend 0
        sudo openssl x509 -in "$live/fullchain.pem" -noout -ext subjectAltName |
            grep -Eiq 'DNS:shuqingjz[.]cn([,[:space:]]|$)' || fail '证书 SAN 不含目标根域名'
        if [[ ${2:-} == --admin ]]; then
            [[ -f ../staticfiles/admin/css/base.css ]] || fail '缺少管理后台静态文件，请运行 bash deploy/spa.sh static 和 acl'
            site=$(mktemp)
            trap 'rm -f -- "$site"' EXIT
            sed -e '/^    location = \/ {/r admin-locations.inc' -e '/^    location = \/ {/,/^    }/d' shuqingjz.cn.conf > "$site"
            grep -Fq 'location /admin/' "$site" || fail '生成管理站点配置失败'
            put_site "$site" "$https"
        elif [[ $# == 1 ]]; then
            put_site shuqingjz.cn.conf "$https"
        else
            fail '只能指定 --admin 或不带额外参数'
        fi
        hook=/etc/letsencrypt/renewal-hooks/deploy/shuhe-nginx
        sudo install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
        if ! sudo test -e "$hook"; then
            sudo install -o root -g root -m 0755 reload-nginx.sh "$hook"
        fi
        verify ;;
    verify) verify ;;
    *) fail '用法 bash deploy/https.sh check | probe/issue/trial [--existing-http] | enable [--admin] | verify' ;;
esac
