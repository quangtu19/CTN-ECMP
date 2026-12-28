#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
python3 ctn_v6.py verify
python3 -m compileall -q .
python3 test_v6.py
python3 ctn_v6.py --help >/dev/null
python3 ctn_v6.py run --help >/dev/null
python3 ctn_v6.py analyze --help >/dev/null
printf '%s\n' 'OFFLINE PASS. Chưa phải kiểm chứng packet thật trên VM.'
