#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
stage="${1:-pilot}"
base="${2:-$PWD/../CTN_GD6_V6_OUTPUT}"
case "$stage" in pilot|main|extended_states|mapping|calibration|ood|negative_control|sensitivity|missing_observation) ;; *) echo 'Sai tên stage'; exit 2;; esac
mkdir -p "$base"
base=$(realpath "$base")
python3 ctn_v6.py verify
sudo python3 ctn_v6.py run "$stage" --output "$base/$stage"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
python3 ctn_v6.py analyze --input "$base/$stage" --output "$base/${stage}_analysis_$stamp"
if [[ "$stage" == calibration ]]; then
 if [[ ! -f "$base/thresholds.json" ]]; then
  python3 ctn_v6.py calibrate --input "$base/calibration" --output "$base/thresholds.json"
 else
  echo 'Giữ thresholds.json hiện có; không tự hiệu chuẩn lại.'
 fi
fi
if [[ "$stage" == ood || "$stage" == negative_control ]]; then
 if [[ -f "$base/thresholds.json" ]]; then
  python3 ctn_v6.py assess --input "$base/$stage" --thresholds "$base/thresholds.json" --output "$base/${stage}_decisions_$stamp"
 else
  echo 'Chưa có thresholds: chạy calibration rồi dùng lệnh assess trong README.'
 fi
fi
