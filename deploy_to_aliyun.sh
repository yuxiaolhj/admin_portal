#!/bin/bash
# 飞书行政门户 - 阿里云部署脚本

set -e

SERVER_IP="39.104.26.162"
SERVER_PORT="22"
SERVER_USER="root"
SERVER_PASSWORD="YXM19910728yxm"
SERVER_URL="root@${SERVER_IP}"

echo "=== 飞书行政门户部署 ==="
echo "服务器: $SERVER_IP"

# Helper function to run command via SSH
run_ssh() {
    expect -c "
        set timeout 120
        spawn ssh -p $SERVER_PORT $SERVER_URL $1
        expect {
            \"password:\" { send \"$SERVER_PASSWORD\r\"; exp_continue }
            \"yes/no\" { send \"yes\r\"; exp_continue }
            eof
        }
    " 2>/dev/null
}

# Helper function to run command via SCP
run_scp() {
    expect -c "
        set timeout 300
        spawn scp -P $SERVER_PORT $1 $SERVER_URL:$2
        expect {
            \"password:\" { send \"$SERVER_PASSWORD\r\"; exp_continue }
            \"yes/no\" { send \"yes\r\"; exp_continue }
            eof
        }
    " 2>/dev/null
}

# 1. 打包代码
echo "[1/6] 打包代码..."
mkdir -p /tmp/admin_portal_deploy
cd /tmp/admin_portal_deploy
rm -rf *
cp -r /Users/imabit/my-video/backend backend
cp -r /Users/imabit/my-video/frontend frontend
tar -czf admin_portal.tar.gz backend frontend
echo "打包完成"

# 2. 传输到服务器
echo "[2/6] 传输代码到服务器..."
run_scp "/tmp/admin_portal_deploy/admin_portal.tar.gz" "/tmp/"
echo "传输完成"

# 3. 服务器配置 - 解压和安装
echo "[3/6] 服务器配置..."
run_ssh "mkdir -p /opt/admin_portal/backend/logs /opt/admin_portal/frontend && cd /opt/admin_portal && tar -xzf /tmp/admin_portal.tar.gz && echo '解压完成'"

# 创建虚拟环境
run_ssh "cd /opt/admin_portal/backend && if [ ! -d '/opt/admin_portal/venv' ]; then python3 -m venv /opt/admin_portal/venv; fi && echo '虚拟环境创建完成'"

# 安装 Python 依赖
run_ssh "/opt/admin_portal/venv/bin/pip install --upgrade pip && /opt/admin_portal/venv/bin/pip install -r /opt/admin_portal/backend/requirements.txt && echo 'Python依赖安装完成'"

# 创建 .env 文件
run_ssh "cat > /opt/admin_portal/backend/.env << 'EOF'
APP_ID=cli_a97b7404b7fb5bc6
APP_SECRET=HmaHi4TEuHhKtRlayZcB2bsonDo3FQ7d
DATABASE_URL=sqlite:///./admin_portal.db
FRONTEND_DOMAIN=http://39.104.26.162
PORT=8000
EOF
echo '.env创建完成'"

# 4. 安装前端依赖并构建
echo "[4/6] 安装前端..."
run_ssh "cd /opt/admin_portal/frontend && npm install && npm run build && echo '前端构建完成'"

# 5. 启动后端
echo "[5/6] 启动后端..."
run_ssh "pkill -f uvicorn 2>/dev/null || true"
run_ssh "cd /opt/admin_portal/backend && nohup /opt/admin_portal/venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000 > /opt/admin_portal/backend.log 2>&1 &"
sleep 2
run_ssh "pgrep -f uvicorn && echo '后端运行中' || echo '后端未启动'"

# 6. 配置 Nginx
echo "[6/6] 配置 Nginx..."
run_ssh "apt-get update && apt-get install -y nginx && echo 'Nginx安装完成'"

run_ssh "cat > /etc/nginx/sites-available/admin_portal << 'NGINXEOF'
server {
    listen 80;
    server_name 39.104.26.162;
    root /opt/admin_portal/frontend/dist;
    index index.html;
    location / {
        try_files \$uri \$uri/ /index.html;
    }
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;
        proxy_set_header Host \$host;
    }
}
NGINXEOF"

run_ssh "ln -sf /etc/nginx/sites-available/admin_portal /etc/nginx/sites-enabled/ && nginx -t && systemctl restart nginx && echo 'Nginx配置完成'"

# 开放防火墙
run_ssh "ufw allow 80/tcp 2>/dev/null || true && ufw allow 443/tcp 2>/dev/null || true"

echo ""
echo "=== 部署完成 ==="
echo "前端地址: http://39.104.26.162"
echo "API地址: http://39.104.26.162/api/"
echo "后端日志: /opt/admin_portal/backend.log"