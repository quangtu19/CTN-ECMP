#!/usr/bin/env bash
# Idempotent lab deployment/config. Run via sudo bash ./setup_lab.sh
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
if (( EUID != 0 )); then echo 'Hay dung: sudo bash ./setup_lab.sh' >&2; exit 2; fi
for bin in docker containerlab; do command -v "$bin" >/dev/null || { echo "Thieu $bin" >&2; exit 2; }; done
TOPO='ctn-g7.clab.yml'
# The helper holds the exact same flock as g7.py and recover_lab.py.
exec python3 -B lab_lock.py -- bash setup_lab_locked.sh
