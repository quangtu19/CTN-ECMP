#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if (( EUID != 0 )); then echo 'Chạy sudo bash 01_SETUP_LAB.sh'; exit 1; fi
for tool in python3 docker containerlab tcpdump nsenter ip flock; do
 command -v "$tool" >/dev/null || { echo "Thiếu: $tool"; exit 1; }
done
bash ctn_gd6_setup.sh
python3 ctn_v6.py check
