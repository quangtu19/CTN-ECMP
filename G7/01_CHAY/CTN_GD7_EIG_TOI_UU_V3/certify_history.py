#!/usr/bin/env python3
"""Read-only raw replay and aggregate reconciliation; preserve every source file."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from experiment import dump,hashes
import campaign_guard as G
from history_provenance import certify

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
    root=Path(a.input).expanduser().resolve();out=Path(a.output).expanduser().resolve();pkg=Path(__file__).resolve().parent
    G.verify_package(pkg,hashes)
    if out.exists() or out==root or root in out.parents:raise ValueError('Use a new output outside source data')
    process=subprocess.run([sys.executable,'-B',str(pkg/'history_analysis.py'),'--input',str(root),'--output',str(out)],
                           text=True,capture_output=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
    if out.exists():(out/'certify_replay.log').write_text(process.stdout+process.stderr)
    if process.returncode:raise ValueError('Historical raw replay failed; keep output/logs')
    receipt=certify(root,out,pkg);dump(out/'history_receipt.json',receipt)
    print('HISTORY CERTIFIED',receipt['source_files'],'source files;',len(receipt['tables']),'aggregate tables;',receipt['v6_runs'],'V6 runs')
if __name__=='__main__':main()
