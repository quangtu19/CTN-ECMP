#!/usr/bin/env python3
"""CTN Giai doan 3 (v2): controlled UDP ECMP probing and PCAP-based audit.

Run on the Ubuntu Docker host (not inside a container). Requires:
  sudo apt install -y python3-scapy tcpdump iproute2 util-linux
  sudo /usr/bin/python3 ecmp_g3.py run --source clab-LAB-h1 --router clab-LAB-r1 \
      --dst 10.0.2.2 --egress eth2 eth3 --out ./runs/policy0

Works via nsenter -n, so Scapy and tcpdump need only be installed on Ubuntu,
not into the container images. No network or router settings are changed.
"""
import argparse
import ipaddress
import collections
import csv
import json
import math
import os
from pathlib import Path
import random
import re
import signal
import subprocess
import sys
import time

IP_ID = 0x3C7E
PAYLOAD = b"CTN-G3-ECMP"


def shell(args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def pid_of(container):
    try:
        result = shell(["docker", "inspect", "-f", "{{.State.Pid}}", container])
        pid = int(result)
        if pid <= 0:
            raise ValueError("container not running")
        return pid
    except (ValueError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"Unable to find running container {container}: {exc}") from exc


def ns(pid, *args):
    return ["nsenter", "-t", str(pid), "-n", *args]


def create_plan(args, src_ip):
    ipaddress.IPv4Address(src_ip)
    ipaddress.IPv4Address(args.dst)
    if not (1 <= args.count <= 500):
        raise ValueError("--count must be in 1..500")
    if not (1 <= args.repeat <= 100):
        raise ValueError("--repeat must be in 1..100")
    if not (1 <= args.sport <= 65535 and 1 <= args.dport <= 65535):
        raise ValueError("--sport and --dport must each be in 1..65535")
    flows = [{"group": "baseline", "flow_id": "base", "sport": args.sport, "dport": args.dport}]
    flows.extend({"group": "source_port", "flow_id": f"s{i:03}", "sport": 20000+i, "dport": args.dport}
                 for i in range(args.count))
    flows.extend({"group": "destination_port", "flow_id": f"d{i:03}", "sport": args.sport, "dport": 40000+i}
                 for i in range(args.count))
    keys = [(f["sport"], f["dport"]) for f in flows]
    if len(keys) != len(set(keys)):
        raise ValueError("Port ranges overlap. Choose a different --sport/--dport.")
    if max(20000 + args.count - 1, 40000 + args.count - 1) > 65535:
        raise ValueError("Port range exceeds 65535")
    sends = [i for i in range(len(flows)) for _ in range(args.repeat)]
    random.Random(args.seed).shuffle(sends)
    return {
        "src_ip": src_ip, "dst_ip": args.dst, "router": args.router,
        "source": args.source, "egress": args.egress,
        "repeat": args.repeat, "count_per_field": args.count,
        "seed": args.seed, "gap_seconds": args.gap,
        "ip_id": IP_ID, "payload_ascii": PAYLOAD.decode(),
        "flows": flows, "send_order": sends
    }


def emit(args):
    # Internal mode: this process is executed within the SOURCE network namespace.
    try:
        from scapy.all import IP, UDP, Raw, send, conf
    except ImportError as exc:
        raise RuntimeError("Scapy missing. Install with: sudo apt install python3-scapy") from exc
    conf.verb = 0
    plan = json.loads(Path(args.plan).read_text())
    for index in plan["send_order"]:
        flow = plan["flows"][index]
        pkt = (IP(src=plan["src_ip"], dst=plan["dst_ip"], id=IP_ID, ttl=64)
               / UDP(sport=flow["sport"], dport=flow["dport"])
               / Raw(PAYLOAD))
        send(pkt, verbose=False)
        if plan["gap_seconds"]:
            time.sleep(plan["gap_seconds"])
    print(f"SENT {len(plan['send_order'])} UDP probes")


def wilson(k, n, z=1.96):
    if not n:
        return (None, None)
    p = k / n
    den = 1 + z*z/n
    mid = (p + z*z/(2*n)) / den
    half = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / den
    return (round(max(0, mid-half), 4), round(min(1, mid+half), 4))


def analyze(folder):
    from scapy.all import IP, UDP, PcapReader
    folder = Path(folder)
    plan = json.loads((folder / "plan.json").read_text())
    observed = collections.defaultdict(collections.Counter)
    for iface in plan["egress"]:
        path = folder / f"egress_{iface}.pcap"
        if not path.exists():
            raise FileNotFoundError(f"Missing capture: {path}")
        with PcapReader(str(path)) as packets:
            for pkt in packets:
                if IP not in pkt or UDP not in pkt:
                    continue
                ip, udp = pkt[IP], pkt[UDP]
                if (ip.src != plan["src_ip"] or ip.dst != plan["dst_ip"]
                        or ip.id != plan["ip_id"]):
                    continue
                observed[(int(udp.sport), int(udp.dport))][iface] += 1
    records = []
    for f in plan["flows"]:
        counts = observed[(f["sport"], f["dport"])]
        total = sum(counts.values())
        if total == 0:
            status, choice = "MISSING", ""
        elif total != plan["repeat"]:
            status, choice = "COUNT_MISMATCH", ""
        elif len(counts) != 1:
            status, choice = "PATH_UNSTABLE", ""
        else:
            status, choice = "OK", next(iter(counts))
        records.append({
            **f, "observed_packets": total,
            "expected_packets": plan["repeat"],
            "counts_per_egress": json.dumps(dict(counts), sort_keys=True),
            "path": choice, "status": status
        })
    out = folder / "flows.csv"
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)

    baseline = records[0]
    print(f"\nRun: {folder}")
    print(f"Baseline path: {baseline['path'] or 'NOT VALID'} [{baseline['status']}]")
    print(f"Captured {sum(r['observed_packets'] for r in records)} "
          f"of {len(plan['send_order'])} expected egress observations")
    summaries = []
    for group in ["source_port", "destination_port"]:
        items = [r for r in records if r["group"] == group]
        valid = [r for r in items if r["status"] == "OK"]
        if baseline["status"] == "OK":
            changed = sum(r["path"] != baseline["path"] for r in valid)
            fraction = round(changed/len(valid), 4) if valid else None
            ci_lo, ci_hi = wilson(changed, len(valid))
        else:
            changed, fraction, ci_lo, ci_hi = None, None, None, None
        summaries.append({
            "group": group,
            "valid_flows": len(valid), "total_flows": len(items),
            "changed_path": changed,
            "changed_fraction": fraction,
            "wilson95_low": ci_lo, "wilson95_high": ci_hi
        })
        print(f"{group:17} valid={len(valid):3}/{len(items):3}, "
              f"changed={changed}, fraction={fraction}, Wilson95=[{ci_lo}, {ci_hi}]")
    with (folder / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
    bad = [r for r in records if r["status"] != "OK"]
    if bad:
        print(f"WARNING: {len(bad)} flows invalid; inspect flows.csv and tcpdump logs.")
    if baseline["status"] != "OK":
        print("DO NOT INFER hash fields until the baseline capture is valid.")
    print(f"Saved: {out} and {folder/'summary.csv'}")


def run(args):
    if os.geteuid() != 0:
        raise RuntimeError("Use sudo for 'run' (network namespaces and raw sockets require privileges).")
    if len(args.egress) < 2 or len(set(args.egress)) != len(args.egress):
        raise ValueError("Specify at least 2 different --egress interfaces")
    if args.gap < 0:
        raise ValueError("--gap cannot be negative")
    ipaddress.IPv4Address(args.dst)
    if args.src_ip:
        ipaddress.IPv4Address(args.src_ip)
    source_pid, router_pid = pid_of(args.source), pid_of(args.router)
    for iface in args.egress:
        shell(ns(router_pid, "ip", "link", "show", "dev", iface))
    src_route = shell(ns(source_pid, "ip", "-4", "route", "get", args.dst))
    match = re.search(r"\bsrc\s+(\d+\.\d+\.\d+\.\d+)", src_route)
    if not match and not args.src_ip:
        raise RuntimeError(f"Could not extract source IP from: {src_route}. Supply --src-ip")
    src_ip = args.src_ip or match.group(1)
    print("SOURCE route:", src_route)
    before_route = shell(ns(router_pid, "ip", "-4", "route", "show", "table", "main"))
    try:
        hash_policy = shell(ns(router_pid, "sysctl", "-n", "net.ipv4.fib_multipath_hash_policy"))
    except subprocess.CalledProcessError:
        hash_policy = "UNKNOWN"
    try:
        ip_forward = shell(ns(router_pid, "sysctl", "-n", "net.ipv4.ip_forward"))
    except subprocess.CalledProcessError:
        ip_forward = "UNKNOWN"
    print("ROUTER fib_multipath_hash_policy:", hash_policy)
    print("ROUTER ip_forward:", ip_forward)
    print("ROUTER routes:\n", before_route)
    if ip_forward == "0":
        raise RuntimeError("Router has ip_forward=0; forwarding is disabled")
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {out}")
    out.mkdir(parents=True, exist_ok=True)
    plan = create_plan(args, src_ip)
    plan_path = out / "plan.json"
    plan_path.write_text(json.dumps(plan, indent=2) + "\n")
    (out / "router_routes_before.txt").write_text(before_route + "\n")
    (out / "environment.json").write_text(json.dumps({
        "source_pid": source_pid, "router_pid": router_pid,
        "hash_policy_before": hash_policy, "ip_forward": ip_forward,
        "source_route": src_route, "uname": shell(["uname", "-r"]),
        "started_epoch": time.time()
    }, indent=2) + "\n")
    capturers = []
    try:
        for iface in args.egress:
            dest = out / f"egress_{iface}.pcap"
            log = (out / f"tcpdump_{iface}.log").open("w")
            capture_args = ns(router_pid,
                "tcpdump", "-i", iface, "-Q", "out", "-U", "-nn", "-s", "0",
                "-w", str(dest),
                "ip", "and", "udp", "and", "src", "host", src_ip,
                "and", "dst", "host", args.dst,
                "and", "ip[4:2]", "=", "0x3c7e")
            proc = subprocess.Popen(capture_args, stdout=subprocess.DEVNULL, stderr=log)
            capturers.append((proc, log))
        time.sleep(1.5)
        for proc, _ in capturers:
            if proc.poll() is not None:
                raise RuntimeError("tcpdump failed to start. Read tcpdump_*.log")
        print(f"Capturing {len(args.egress)} interfaces; sending {len(plan['send_order'])} UDP packets...")
        subprocess.run(ns(source_pid, sys.executable, str(Path(__file__).resolve()),
                          "_emit", "--plan", str(plan_path)), check=True)
        time.sleep(1.0)
    finally:
        for proc, _ in capturers:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
        for proc, log in capturers:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            log.close()
    after_route = shell(ns(router_pid, "ip", "-4", "route", "show", "table", "main"))
    (out / "router_routes_after.txt").write_text(after_route + "\n")
    if before_route != after_route:
        print("WARNING: Router routes changed during capture; investigate before interpreting results.")
    analyze(out)


def main():
    p = argparse.ArgumentParser(description="CTN Stage 3 ECMP probes")
    commands = p.add_subparsers(dest="command", required=True)
    r = commands.add_parser("run", help="Generate UDP probes and capture egress paths")
    r.add_argument("--source", required=True, help="Source full Docker container name")
    r.add_argument("--router", required=True, help="ECMP router full Docker container name")
    r.add_argument("--dst", required=True, help="Reachable destination IPv4")
    r.add_argument("--src-ip", help="Override automatically detected source IP")
    r.add_argument("--egress", required=True, nargs="+", help="Router ECMP outgoing interfaces")
    r.add_argument("--out", required=True, help="New results directory")
    r.add_argument("--sport", type=int, default=12000)
    r.add_argument("--dport", type=int, default=33434)
    r.add_argument("--count", type=int, default=32, help="Unique variants per field")
    r.add_argument("--repeat", type=int, default=5, help="Packets per flow")
    r.add_argument("--gap", type=float, default=0.025, help="Delay between packets")
    r.add_argument("--seed", type=int, default=2026)
    a = commands.add_parser("analyze", help="Rebuild CSV from saved PCAP")
    a.add_argument("--dir", required=True)
    e = commands.add_parser("_emit", help=argparse.SUPPRESS)
    e.add_argument("--plan", required=True)
    args = p.parse_args()
    try:
        if args.command == "run":
            run(args)
        elif args.command == "analyze":
            analyze(args.dir)
        elif args.command == "_emit":
            emit(args)
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError, ImportError) as ex:
        print(f"ERROR: {ex}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
