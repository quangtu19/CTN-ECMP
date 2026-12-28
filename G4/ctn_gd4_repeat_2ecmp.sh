#!/usr/bin/env bash
# Run paired EIG/random measurements without overwriting the original results.
set -euo pipefail
if [[ $# -lt 3 ]]; then
  echo "Cach dung: bash CTN_GD4_Bo_sung_v2/ctn_gd4_repeat_2ecmp.sh \"\$S\" \"\$R\" 10.0.99.2 [so_lan=3] [thu_muc=results-phase4-repeat]" >&2
  exit 2
fi
S="$1"; R="$2"; DIP="$3"; N="${4:-3}"; OUTPUT="${5:-results-phase4-repeat}"
[[ -f phase4.py ]] || { echo 'Hay chay trong thu muc chua phase4.py' >&2; exit 2; }
[[ "$N" =~ ^[1-9][0-9]*$ ]] || { echo 'so_lan phai la so nguyen duong' >&2; exit 2; }
[[ "$OUTPUT" != "results-phase4" ]] || { echo 'Khong dung thu muc results-phase4 cu' >&2; exit 2; }
for ((seed=1; seed<=N; seed++)); do
  for mode in eig random; do
    dest="$OUTPUT/seed_$(printf '%03d' "$seed")/$mode"
    if [[ -e "$dest/summary.json" ]]; then
      echo "DA CO $dest, bo qua de tranh ghi de."
      continue
    fi
    echo "== seed=$seed mode=$mode =="
    sudo python3 phase4.py \
      --source "$S" --router "$R" --dst-ip "$DIP" \
      --ifaces eth2 eth3 --mode "$mode" \
      --probes 24 --seed "$seed" \
      --output "$OUTPUT/seed_$(printf '%03d' "$seed")"
  done
done
printf '\nHoan thanh. Phan tich bang: python3 CTN_GD4_Bo_sung_v2/ctn_gd4_aggregate_2ecmp.py --input "%s"\n' "$OUTPUT"
