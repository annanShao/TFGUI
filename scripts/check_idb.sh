#!/usr/bin/env bash
set -euo pipefail
UDID="${TFGUI_UDID:-D0B71B33-9506-4D9A-BCC5-DDAD6EDAEADA}"
echo "== list-targets =="; idb list-targets
echo "== describe-all (前5行) =="; idb ui describe-all --udid "$UDID" 2>&1 | head -5
echo "== describe-point 100,300 =="; idb ui describe-point 100 300 --udid "$UDID" 2>&1 | head -5
echo "== tap 烟测 (点屏幕中上部, 安全区域) =="; idb ui tap 100 100 --udid "$UDID" && echo "tap OK"
