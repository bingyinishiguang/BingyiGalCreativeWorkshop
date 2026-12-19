#!/usr/bin/env bash
# 一条命令把反馈服务装上：systemd 单元 + nginx 反代 + 自检。
# 需要 root：
#   sudo bash /opt/bgcw/server/deploy_feedback.sh
set -euo pipefail

ROOT=/opt/bgcw
UNIT=/etc/systemd/system/bgcw-update.service

echo "== 1/4 安装 systemd 单元"
install -m 644 "$ROOT/server/bgcw-update.service" "$UNIT"
systemctl daemon-reload
systemctl enable bgcw-update >/dev/null
systemctl restart bgcw-update
sleep 1

echo "== 2/4 本机 8788 自检"
curl -fsS http://127.0.0.1:8788/health
echo

echo "== 3/4 nginx 校验并 reload"
nginx -t
systemctl reload nginx
sleep 1

echo "== 4/4 公网自检"
curl -fsS https://xiaoyizhuji.top/bgcw/health
echo
echo "OK 反馈服务已上线：https://xiaoyizhuji.top/bgcw/feedback"
