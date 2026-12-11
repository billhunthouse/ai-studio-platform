#!/usr/bin/env bash
# 文炫 17 项报告一键部署脚本
# 用法：./deploy_report.sh [SERVER_IP] [SSH_USER] [REPORT_HTML]
# 例：  ./deploy_report.sh 1.2.3.4 root "D:\testhub\aistudio_compare\文炫17项实现报告.html"
set -euo pipefail

SERVER_IP="${1:?请提供服务器 IP}"
SSH_USER="${2:-root}"
REPORT_HTML="${3:-文炫17项实现报告.html}"
REMOTE_DIR="/var/www/wenxuan"
NGINX_CONF="/etc/nginx/conf.d/wenxuan-report.conf"

echo "==> 1/5 上传报告到 ${SSH_USER}@${SERVER_IP}:${REMOTE_DIR}/index.html"
ssh "${SSH_USER}@${SERVER_IP}" "mkdir -p ${REMOTE_DIR}"
scp "${REPORT_HTML}" "${SSH_USER}@${SERVER_IP}:${REMOTE_DIR}/index.html"

echo "==> 2/5 检测服务器是否装了 nginx"
if ssh "${SSH_USER}@${SERVER_IP}" "command -v nginx >/dev/null 2>&1"; then
  echo "    发现 nginx，写配置"
  ssh "${SSH_USER}@${SERVER_IP}" "cat > ${NGINX_CONF}" <<'NGINX'
server {
    listen 80;
    server_name _;

    location /wenxuan/ {
        alias /var/www/wenxuan/;
        index index.html;
        gzip on;
        gzip_types text/html;
        gzip_min_length 1024;
        # 报告是单文件，图片 base64 内嵌，给个长缓存
        add_header Cache-Control "public, max-age=3600";
    }
}
NGINX

  echo "==> 3/5 校验并重载 nginx"
  ssh "${SSH_USER}@${SERVER_IP}" "nginx -t && nginx -s reload"

  echo "==> 4/5 放行 80 端口"
  ssh "${SSH_USER}@${SERVER_IP}" "
    if command -v firewall-cmd >/dev/null 2>&1; then
      firewall-cmd --permanent --add-service=http >/dev/null 2>&1 || true
      firewall-cmd --reload >/dev/null 2>&1 || true
    elif command -v ufw >/dev/null 2>&1; then
      ufw allow 80/tcp >/dev/null 2>&1 || true
    fi
  " || true

  URL="http://${SERVER_IP}/wenxuan/"
else
  echo "    没有 nginx，改用 python3 http.server 起 8088"
  ssh "${SSH_USER}@${SERVER_IP}" "
    cd ${REMOTE_DIR}
    pkill -f 'http.server 8088' >/dev/null 2>&1 || true
    nohup python3 -m http.server 8088 --bind 0.0.0.0 > /var/log/wenxuan.log 2>&1 &
    sleep 1
  "
  echo "==> 3/5 放行 8088 端口"
  ssh "${SSH_USER}@${SERVER_IP}" "
    if command -v firewall-cmd >/dev/null 2>&1; then
      firewall-cmd --permanent --add-port=8088/tcp >/dev/null 2>&1 || true
      firewall-cmd --reload >/dev/null 2>&1 || true
    elif command -v ufw >/dev/null 2>&1; then
      ufw allow 8088/tcp >/dev/null 2>&1 || true
    fi
  " || true

  URL="http://${SERVER_IP}:8088/index.html"
fi

echo "==> 5/5 验证可访问性"
if curl -fsS -o /dev/null -w "    HTTP %{http_code}  %{size_download} bytes  %{time_total}s\n" "${URL}"; then
  echo ""
  echo "部署完成，发给朋友的地址："
  echo "  ${URL}"
else
  echo "!! 访问失败，请检查服务器防火墙与安全组是否放行对应端口"
  echo "   预期地址：${URL}"
  exit 1
fi
