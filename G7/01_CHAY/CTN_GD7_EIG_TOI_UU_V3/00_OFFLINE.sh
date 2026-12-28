#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
python3 -B g7.py verify
python3 -B test_g7.py
python3 -B test_audit_t01.py
python3 -B test_attempts_t02.py
python3 -B test_restore_t03.py
python3 -B test_timing_t04.py
python3 -B test_campaign_t05.py
python3 -B test_metrics_t06.py
python3 -B test_model_t07.py
python3 -B test_history_t09.py
python3 -B test_lock_t10.py
python3 -B test_optimized.py
python3 -B test_likelihood_paired.py
python3 -B g7.py run --help
printf '%s\n' 'OFFLINE PASS. Cần pilot packet thật trước full.'
