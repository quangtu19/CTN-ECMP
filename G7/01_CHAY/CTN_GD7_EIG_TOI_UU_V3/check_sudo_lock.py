#!/usr/bin/env python3
"""Run in user Terminal before setup: validate the user-owned /tmp lock via sudo."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from lab_lock import lock,LOCK_PATH

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True);a=ap.parse_args()
    out=Path(a.output).resolve()
    if out.exists():raise ValueError('Use new lock-check output')
    pkg=Path(__file__).resolve().parent
    if os.geteuid()==0:raise ValueError('Launch as ordinary user; this script invokes sudo for its two checks')
    child='from lab_lock import lock;\nwith lock():print("ROOT LOCK ACQUIRED")'
    args=['sudo','-n',sys.executable,'-B','-c',child]
    with lock():
        blocked=subprocess.run(args,cwd=pkg,capture_output=True,text=True)
    if blocked.returncode==0 or 'locked by another' not in blocked.stderr:
        raise RuntimeError('Root did not encounter the same held lock: '+blocked.stderr)
    acquired=subprocess.run(args,cwd=pkg,capture_output=True,text=True)
    if acquired.returncode!=0:raise RuntimeError('Root cannot open released existing lock: '+acquired.stderr)
    # Confirm root-created 0644 locks are readable by ordinary users, too.
    import tempfile
    with tempfile.TemporaryDirectory(prefix='ctn_lock_cross_uid_') as td:
        temp=Path(td);temp.chmod(0o777);path=temp/'root_created.lock'
        code='from lab_lock import lock;import sys;\nwith lock(sys.argv[1]):pass'
        created=subprocess.run(['sudo','-n',sys.executable,'-B','-c',code,str(path)],cwd=pkg,capture_output=True,text=True)
        if created.returncode:raise RuntimeError(created.stderr)
        with lock(path):pass
        path.unlink()
    report=dict(result='PASS',real_cross_user_check=True,lock=str(LOCK_PATH),root_blocked_while_user_holds=True,root_acquired_after_release=True,user_acquired_root_created_0644=True)
    out.write_text(json.dumps(report,indent=2)+'\n');print('CROSS-USER LOCK PASS')
if __name__=='__main__':main()
