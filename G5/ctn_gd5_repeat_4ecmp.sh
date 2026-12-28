#!/usr/bin/env bash
# Usage: sudo bash ctn_gd5_repeat_4ecmp.sh {l3|l4|sport|dport|both} [repeats=3] [probe_budget=36]
set -Eeuo pipefail
[[ $EUID == 0 ]] || { echo 'Chay bang sudo bash ...' >&2; exit 2; }
cd "$(dirname "${BASH_SOURCE[0]}")"
profile="${1:-}"; repeats="${2:-3}"; budget="${3:-36}"
[[ "$profile" =~ ^(l3|l4|sport|dport|both)$ ]] || { echo 'Profile: l3|l4|sport|dport|both' >&2; exit 2; }
[[ "$repeats" =~ ^[1-9][0-9]*$ && "$budget" =~ ^[1-9][0-9]*$ ]] || exit 2
bash ./ctn_gd5_policy.sh "$profile"
root="results_gd5_${profile}_4ecmp"
mkdir -p "$root"
for (( i=1; i<=repeats; i++ )); do
    seed=$(printf '%03d' "$i")
    for mode in eig random; do
        dest="$root/seed_${seed}/$mode"
        if [[ -e "$dest/summary.json" ]]; then
          echo "BO QUA: $dest co ket qua, khong ghi de"
          continue
        fi
        if [[ -e "$dest" ]]; then
          echo "PHAT HIEN du lieu dang do dang: $dest; hay kiem tra va doi ten thu muc do truoc." >&2
          exit 1
        fi
        echo "=== profile=$profile seed=$seed mode=$mode ==="
        python3 ./ctn_gd5_probe_4ecmp.py --mode "$mode" --seed "$i" --probes "$budget" \
           --holdout-per-group 12 --output "$dest"
    done
done
printf '\nDA XONG. Phan tich bang:\n  python3 ./ctn_gd5_analyze_4ecmp.py --input %q\n' "$root"
