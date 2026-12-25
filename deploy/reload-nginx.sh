#!/bin/sh
set -eu
case " ${RENEWED_DOMAINS:-} " in
    *" shuqingjz.cn "*) nginx -t && systemctl reload nginx ;;
esac
