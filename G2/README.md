# CTN Stage 2B — port-field experiments

Copy `probe-2b.py`, `analyze-2b.py` and `scripts/run-2b.sh` into the **existing** `ctn-ecmp-stage1` folder. Do not delete or redeploy the stage-1 topology. Requires running containers and the existing `ctn-host:stage1` image (Scapy installed).

```
cd ~/Downloads/ctn-ecmp-stage1
sudo bash scripts/run-2b.sh l3 sport
sudo bash scripts/run-2b.sh l3 dport
sudo bash scripts/run-2b.sh l4 sport
sudo bash scripts/run-2b.sh l4 dport
cat captures/2b/*-summary.txt
```

Each run sends 192 UDP packets (64 values * 3 repeats). Captures both R1 egress branches, and verifies sent-versus-captured counts using unique payload labels. `STATUS: PASS capture completeness` means all expected probes are captured exactly once; it does not prove network-wide absence of losses or an underlying hash algorithm.

The source IP and destination IP experiments require separate topology/routing preparations; do not change those fields without ensuring the addresses are valid and share equivalent forwarding policy. These scripts intentionally test **only ports**. Check Linux sysctl success and route snapshot before interpreting results.
