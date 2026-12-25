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
    echo "当前 443 证书（以 SNI 选择）"
    timeout 10 openssl s_client -connect 127.0.0.1:443 -servername "$host" </dev/null 2>/dev/null |
        openssl x509 -noout -subject -issuer -dates -ext subjectAltName || true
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
    local base="https://$host"
    curl -fsS --max-time 10 --resolve "$host:443:127.0.0.1" "$base/api/health" | grep -E '"ok"[[:space:]]*:[[:space:]]*true'
    curl -fsS --max-time 10 "$base/api/health" | grep -E '"ok"[[:space:]]*:[[:space:]]*true'
    local code
    code=$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{}' "$base/api/pay/notify")
    [[ $code == 400 ]] || fail "未签名通知预期 400，实得 $code"
    echo '本机 SNI 与公网域名健康检查正常，未签名通知被拒绝。仍需核对真实支付通知。'
}
case "${1:-check}" in
    check) check_local ;;
    issue)
        command -v certbot >/dev/null || fail '请先安装 Certbot'
        sudo nginx -t
        sudo install -d -m 0755 "$webroot/.well-known/acme-challenge"
        if [[ ${2:-} != --existing-http ]]; then
            put_site shuqingjz-http.conf "$http"
        fi
        token="spa-check-$(openssl rand -hex 12)"
        file="$webroot/.well-known/acme-challenge/$token"
        trap 'sudo rm -f -- "$file"' EXIT
        printf '%s' "$token" | sudo tee "$file" >/dev/null
        sudo chmod 0644 "$file"
        [[ $(curl -fsS --max-time 10 --resolve "$host:80:127.0.0.1" "http://$host/.well-known/acme-challenge/$token") == "$token" ]] ||
            fail '本地验证路径不可用，检查已有 80 站点'
        [[ $(curl -fsS --max-time 12 "http://$host/.well-known/acme-challenge/$token") == "$token" ]] ||
            fail '公网验证失败，请检查 DNS、80 端口及备案拦截。可从外网确认后手动执行 Certbot。'
        sudo certbot certonly --webroot -w "$webroot" --cert-name "$host" -d "$host" --keep-until-expiring
        echo '证书申请完成，执行 bash deploy/https.sh enable'
        ;;
    enable)
        sudo openssl x509 -in "$live/fullchain.pem" -noout -checkend 0
        sudo openssl x509 -in "$live/fullchain.pem" -noout -ext subjectAltName |
            grep -Eiq 'DNS:shuqingjz[.]cn([,[:space:]]|$)' || fail '证书 SAN 不含目标根域名'
        put_site shuqingjz.cn.conf "$https"
        hook=/etc/letsencrypt/renewal-hooks/deploy/shuhe-nginx
        sudo install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
        if ! sudo test -e "$hook"; then
            sudo install -o root -g root -m 0755 reload-nginx.sh "$hook"
        fi
        verify ;;
    verify) verify ;;
    *) fail '用法 bash deploy/https.sh check | issue [--existing-http] | enable | verify' ;;
esac
