#!/usr/bin/env python3
"""CTN phase 4: observe ECMP egress and demonstrate adaptive Bayesian EIG probing.

Host-side Python only. Runs traffic generator and tcpdump in Docker containers'
network namespaces using nsenter. No Python or tcpdump required in containers.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import ipaddress
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HYPOTHESES = ("H_L3", "H_SPORT", "H_DPORT", "H_BOTH")
# A simplified TWO equal-cost/equal-weight next-hop observation model.
P_SWITCH_RELEVANT = 0.50
P_SWITCH_IRRELEVANT = 0.01
UDP_SENDER = r'''
import socket, sys
ip, sport, dport = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("0.0.0.0", sport))
s.sendto(b"CTN-PHASE4-UDP", (ip, dport))
s.close()
'''
IP_PATTERN = re.compile(r"\bIP\s+(?P<src>\d+(?:\.\d+){3})\.(?P<sport>\d+)\s+>\s+(?P<dst>\d+(?:\.\d+){3})\.(?P<dport>\d+):")
IF_PATTERN = re.compile(r"(?:^|\s)(?P<iface>\S+)\s+Out\s+IP\s+")


def run(cmd: list[str], *, check: bool = True, timeout: int = 12) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=check, timeout=timeout)


def get_pid(container: str) -> int:
    result = run(["docker", "inspect", "-f", "{{.State.Pid}}", container]); pid = int(result.stdout.strip())
    if pid <= 0:
        raise RuntimeError(f"Container {container} không chạy (PID={pid})")
    return pid


def in_netns(pid: int, *command: str) -> list[str]:
    return ["nsenter", "-t", str(pid), "-n", "--", *command]


def entropy(probs) -> float:
    return -sum(p * math.log2(p) for p in probs if p > 0)


def switch_prob(h: str, variation: str) -> float:
    src_changed = variation in ("sport", "both")
    dst_changed = variation in ("dport", "both")
    relevant = {"H_L3": False,
                "H_SPORT": src_changed,
                "H_DPORT": dst_changed,
                "H_BOTH": src_changed or dst_changed}[h]
    return P_SWITCH_RELEVANT if relevant else P_SWITCH_IRRELEVANT


def eig(posterior: dict[str, float], variation: str) -> float:
    conditional = [switch_prob(h, variation) for h in HYPOTHESES]
    p_switch = sum(posterior[h] * p for h, p in zip(HYPOTHESES, conditional))
    # Mutual information I(H; observation) = H(Y) - E_H[H(Y | H)].
    return entropy((p_switch, 1.0 - p_switch)) - sum(
        posterior[h] * entropy((p, 1.0 - p)) for h, p in zip(HYPOTHESES, conditional))


def update_posterior(posterior: dict[str, float], variation: str, switched: bool):
    likelihood = {h: (switch_prob(h, variation) if switched else (1 - switch_prob(h, variation)))
                  for h in HYPOTHESES}
    weights = {h: posterior[h] * likelihood[h] for h in HYPOTHESES}
    total = sum(weights.values())
    if total <= 0:
        raise RuntimeError("Bayesian posterior undefined: likelihood total = 0")
    return {h: weights[h] / total for h in HYPOTHESES}


class PacketCapture:
    def __init__(self, router_pid: int, dest_ip: str, allowed_ifaces: set[str], workdir: Path):
        self.events: queue.Queue = queue.Queue()
        self.ready = threading.Event()
        self.allowed = allowed_ifaces
        self.logpath = workdir / "tcpdump_raw.log"
        self.logfile = self.logpath.open("w", encoding="utf-8", buffering=1)
        cmd = in_netns(router_pid, "tcpdump", "-nn", "-l", "-U", "-i", "any", "-Q", "out",
                       f"udp and dst host {dest_ip}")
        self.proc = subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=1)
        self.stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self.stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self.stdout_thread.start()
        self.stderr_thread.start()

    def _read_stdout(self):
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.logfile.write(line)
            iface_m = IF_PATTERN.search(line)
            ip_m = IP_PATTERN.search(line)
            if iface_m and ip_m:
                row = dict(ip_m.groupdict())
                row["iface"] = iface_m.group("iface")
                row["raw"] = line.strip()
                if row["iface"] in self.allowed:
                    self.events.put(row)

    def _read_stderr(self):
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.logfile.write("# stderr: " + line)
            if "listening on" in line:
                self.ready.set()

    def await_ready(self):
        if not self.ready.wait(6.0):
            rc = self.proc.poll()
            raise RuntimeError("tcpdump không khởi động đúng (return code %s); xem %s" % (rc, self.logpath))
        if self.proc.poll() is not None:
            raise RuntimeError("tcpdump tự thoát. Xem " + str(self.logpath))

    def discard_prior(self):
        while True:
            try:
                self.events.get_nowait()
            except queue.Empty:
                break

    def wait_for(self, sport: int, dport: int, dest: str, timeout: float) -> dict | None:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                row = self.events.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                return None
            if int(row["sport"]) == sport and int(row["dport"]) == dport and row["dst"] == dest:
                return row
        return None

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill(); self.proc.wait(timeout=2)
        self.stdout_thread.join(timeout=1)
        self.stderr_thread.join(timeout=1)
        self.logfile.close()


def send_udp(source_pid: int, dst_ip: str, sport: int, dport: int):
    p = run(in_netns(source_pid, sys.executable, "-c", UDP_SENDER,
                     dst_ip, str(sport), str(dport)), timeout=10)
    if p.returncode:
        raise RuntimeError("Cannot send packet: " + p.stderr)


def make_candidates(base_sport: int, base_dport: int, rng: random.Random, per_group=80):
    # Distinct 5-tuples; stay below 65535 and above 1024.
    srcports = [p for p in range(40001, 61000) if p != base_sport]
    dstports = [p for p in range(34001, 57000) if p != base_dport]
    rng.shuffle(srcports); rng.shuffle(dstports)
    result = []
    for i in range(per_group):
        result.extend([("sport", srcports[i], base_dport),
                       ("dport", base_sport, dstports[i]),
                       ("both", srcports[i + per_group], dstports[i + per_group])])
    rng.shuffle(result)
    return result


def validate(args):
    if os.geteuid() != 0:
        raise RuntimeError("Chạy bằng sudo python3 phase4.py ... để nsenter và tcpdump có quyền")
    for binary in ("docker", "nsenter", "tcpdump", "ip"):
        if not shutil.which(binary):
            raise RuntimeError(f"Không tìm thấy {binary} trên Ubuntu host")
    if ipaddress.ip_address(args.dst_ip).version != 4:
        raise ValueError("Chỉ hỗ trợ IPv4 trong thí nghiệm này")
    if len(args.ifaces) != 2 or args.ifaces[0] == args.ifaces[1]:
        raise ValueError("Cần chính xác 2 egress interfaces khác nhau trên router ECMP")
    if "eth0" in args.ifaces:
        raise ValueError("Không được dùng eth0 management làm nhánh ECMP")
    if not (1024 <= args.base_sport <= 65000 and 1024 <= args.base_dport <= 65000):
        raise ValueError("base-sport và base-dport cần trong khoảng 1024..65000")
    if args.probes < 1 or args.probes > 80:
        raise ValueError("probes phải trong khoảng 1..80")


def main():
    p = argparse.ArgumentParser(description="CTN giai đoạn 4: ECMP probe + Bayesian EIG")
    p.add_argument("--source", required=True, help="Tên Docker container nguồn S")
    p.add_argument("--router", required=True, help="Container router đang thực hiện ECMP")
    p.add_argument("--dst-ip", required=True, help="IPv4 data-plane của node đích D (không phải eth0)")
    p.add_argument("--ifaces", nargs=2, required=True, metavar=("EGRESS1", "EGRESS2"))
    p.add_argument("--mode", choices=("eig", "random"), default="eig")
    p.add_argument("--probes", type=int, default=24)
    p.add_argument("--base-sport", type=int, default=40000)
    p.add_argument("--base-dport", type=int, default=33434)
    p.add_argument("--timeout", type=float, default=2.5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output", default="results-phase4")
    args = p.parse_args()
    validate(args)
    rng = random.Random(args.seed)
    source_pid, router_pid = get_pid(args.source), get_pid(args.router)
    for iface in args.ifaces:
        run(in_netns(router_pid, "ip", "link", "show", "dev", iface))
    routes = run(in_netns(router_pid, "ip", "-4", "route", "show")).stdout
    route_get = run(in_netns(router_pid, "ip", "-4", "route", "get", args.dst_ip), check=False).stdout
    source_route_get = run(in_netns(source_pid, "ip", "-4", "route", "get", args.dst_ip), check=False).stdout
    if not source_route_get.strip():
        raise RuntimeError("Source S không có route IPv4 đến D. Kiểm tra ip route trên S.")
    if re.search(r"\bdev eth0\b", source_route_get):
        raise RuntimeError("Source S đang định tuyến tới D bằng eth0 management: " + source_route_get.strip())
    if not route_get.strip() or re.search(r"\bdev eth0\b", route_get):
        raise RuntimeError("Router ECMP có route không hợp lệ/đi qua eth0 đến D: " + route_get.strip())
    policy_result = run(in_netns(router_pid, "sysctl", "-n", "net.ipv4.fib_multipath_hash_policy"), check=False)
    sysctl_policy = policy_result.stdout.strip() if policy_result.returncode == 0 else "UNAVAILABLE"

    workdir = Path(args.output).absolute() / args.mode
    workdir.mkdir(parents=True, exist_ok=True)
    metadata = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "source": args.source, "router": args.router, "dst_ip": args.dst_ip,
                "egress_ifaces": args.ifaces, "source_pid": source_pid, "router_pid": router_pid,
                "hash_policy": sysctl_policy, "kernel": os.uname().release, "mode": args.mode,
                "seed": args.seed, "probes": args.probes, "routes": routes, "route_get": route_get,
                "source_route_get": source_route_get,
                "model": {"hypotheses": HYPOTHESES, "p_flip_relevant": P_SWITCH_RELEVANT,
                          "p_flip_irrelevant": P_SWITCH_IRRELEVANT,
                          "assumption": "two equal-weight ECMP egress paths; illustrative Bayesian model"}}
    (workdir / "metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    print("ECMP router:", args.router, "| src:", args.source, "| dst:", args.dst_ip)
    print("egress interfaces:", ", ".join(args.ifaces), "| current ECMP hash policy:", sysctl_policy)
    print("Source route:\n" + source_route_get.strip())
    print("Router route check:\n" + route_get.strip())
    print("Lưu dữ liệu trong:", workdir)
    print("Lưu ý: đây là mô hình Bayesian thử nghiệm, không phải suy luận chính xác thuật toán hash.")

    capture = PacketCapture(router_pid, args.dst_ip, set(args.ifaces), workdir)
    rows = []
    try:
        capture.await_ready()
        # Baseline: identical 5-tuple must have stable egress before any inference.
        baseline_ifaces = []
        for rep in range(3):
            capture.discard_prior()
            send_udp(source_pid, args.dst_ip, args.base_sport, args.base_dport)
            observed = capture.wait_for(args.base_sport, args.base_dport, args.dst_ip, args.timeout)
            if not observed:
                raise RuntimeError("Không thấy UDP baseline trên các interface %s. "
                                   "Kiểm tra router ECMP, dst-ip, đường đi, interface và tcpdump_raw.log"
                                   % args.ifaces)
            baseline_ifaces.append(observed["iface"])
            time.sleep(0.15)
        if len(set(baseline_ifaces)) != 1:
            raise RuntimeError("Cùng 5-tuple có nhiều egress khác nhau %s. "
                               "Hãy kiểm tra routing, capture, ECMP per-packet trước khi chạy Bayesian."
                               % baseline_ifaces)
        base_iface = baseline_ifaces[0]
        print("Baseline ổn định (3/3):", base_iface)
        post = {h: 1.0 / len(HYPOTHESES) for h in HYPOTHESES}
        candidates = make_candidates(args.base_sport, args.base_dport, rng)
        for i in range(args.probes):
            if args.mode == "eig":
                best_ig = max(eig(post, c[0]) for c in candidates)
                best = [j for j, c in enumerate(candidates) if abs(eig(post, c[0]) - best_ig) < 1e-12]
                j = rng.choice(best)
            else:
                j = rng.randrange(len(candidates))
            variation, sport, dport = candidates.pop(j)
            ig_before = eig(post, variation)
            capture.discard_prior()
            send_udp(source_pid, args.dst_ip, sport, dport)
            observed = capture.wait_for(sport, dport, args.dst_ip, args.timeout)
            timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
            if observed is None:
                print(f"[{i+1:02d}/{args.probes}] KHÔNG BẮT ĐƯỢC packet: {sport} -> {dport}")
                rows.append({"i": i + 1, "timestamp_utc": timestamp, "variation": variation,
                             "src_port": sport, "dst_port": dport, "egress": "MISSING",
                             "flipped": "", "eig_bits": f"{ig_before:.6f}", "H_L3": post["H_L3"],
                             "H_SPORT": post["H_SPORT"], "H_DPORT": post["H_DPORT"],
                             "H_BOTH": post["H_BOTH"], "tcpdump": ""})
                continue  # Missing capture is NOT evidence for any hypothesis.
            flipped = observed["iface"] != base_iface
            post = update_posterior(post, variation, flipped)
            row = {"i": i + 1, "timestamp_utc": timestamp, "variation": variation,
                   "src_port": sport, "dst_port": dport, "egress": observed["iface"],
                   "flipped": int(flipped), "eig_bits": f"{ig_before:.6f}",
                   "H_L3": f"{post['H_L3']:.6f}", "H_SPORT": f"{post['H_SPORT']:.6f}",
                   "H_DPORT": f"{post['H_DPORT']:.6f}", "H_BOTH": f"{post['H_BOTH']:.6f}",
                   "tcpdump": observed["raw"]}
            rows.append(row)
            print(f"[{i+1:02d}/{args.probes}] {variation:5s} UDP {sport} -> {dport}, "
                  f"egress={observed['iface']}, changed={int(flipped)}, IG={ig_before:.3f} bit")
            time.sleep(0.08)
    finally:
        capture.close()
        fields = ["i", "timestamp_utc", "variation", "src_port", "dst_port", "egress",
                  "flipped", "eig_bits", "H_L3", "H_SPORT", "H_DPORT", "H_BOTH", "tcpdump"]
        with (workdir / "observations.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=fields)
            writer.writeheader(); writer.writerows(rows)
    summary = {"baseline_egress": base_iface, "baseline_repetitions": baseline_ifaces,
               "n_probes": args.probes, "n_observed": sum(r["egress"] != "MISSING" for r in rows),
               "posterior": post, "posterior_entropy_bits": entropy(post.values()),
               "note": "Posterior assumes simplified independent 2-path hash responses; repeat under controlled policies."}
    (workdir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n== TÓM TẮT ==")
    print("Quan sát được:", summary["n_observed"], "/", args.probes)
    print("Posterior:", ", ".join(f"{h}={post[h]:.3f}" for h in HYPOTHESES))
    print("Entropy còn lại: %.4f bit" % summary["posterior_entropy_bits"])
    print("Kết quả:", workdir / "observations.csv")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as e:
        print("LỖI:", str(e), file=sys.stderr)
        sys.exit(1)
