    location = / { return 302 /admin/; }
    location /static/ {
        alias /home/admin/code/SPA_backend/staticfiles/;
        disable_symlinks on;
    }
    location = /admin/login/ {
        limit_req zone=shuhe_api_auth burst=4 nodelay;
        proxy_pass http://127.0.0.1:8910;
    }
    location /admin/ { proxy_pass http://127.0.0.1:8910; }
