#!/usr/bin/env bash
# Explicitly invoked full campaign; no installs, no changes to old labs.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
base="${1:-$PWD/../CTN_GD6_V6_OUTPUT}"
bash 00_CHECK_OFFLINE.sh
sudo python3 ctn_v6.py check
for stage in pilot main extended_states mapping calibration ood negative_control sensitivity missing_observation; do
 bash RUN_STAGE.sh "$stage" "$base"
done
printf '%s\n' 'Hoàn thành các campaign V6. Đọc integrity_issues, scores, paired_ci và decisions.'
