#!/usr/bin/env python3
"""Inspect first; explicitly restore only the saved same-container G7 snapshot."""
import argparse
import json
import platform
from pathlib import Path
import backend as B
import restoration as R
import audit_schema as S

def validate_identity(snapshot,current,kernel):
    S.require(snapshot['format']=='CTN-G7-T03-RECOVERY' and snapshot['prefix']==B.C.PREFIX,'Wrong recovery lab/format')
    S.require(snapshot['kernel']==kernel,'Kernel differs from snapshot; recreate/check lab separately')
    S.require(current['Id']==snapshot['r1_id'] and current['Image']==snapshot['r1_image'],'R1 identity changed; do not apply old snapshot')
    S.require(current['State']['Running'] is True,'R1 is not running')
    R.canonical_route(snapshot['route']);R.validate_sysctls(snapshot['sysctls'])

def recover(source,output,apply=False):
    source=Path(source).resolve();output=Path(output).resolve()
    S.require(not output.exists() and output!=source and source not in output.parents,'Recovery output must be new and outside input')
    snapshot=S.load(source/'recovery_snapshot.json')
    node=json.loads(B.C.sh(['docker','inspect',B.C.PREFIX+'r1']).stdout)[0]
    validate_identity(snapshot,node,platform.release())
    output.mkdir(parents=True)
    before=dict(route=B.route_get(),sysctls={n:B.sys_get(n) for n in R.SYSCTLS})
    R.durable_dump(output/'inspection.json',dict(apply_requested=apply,snapshot=snapshot,before=before))
    if not apply:
        return dict(mode='INSPECT_ONLY',configuration_matches=R.canonical_route(before['route'])==R.canonical_route(snapshot['route']) and before['sysctls']==snapshot['sysctls'])
    return R.restore_snapshot(snapshot['route'],snapshot['sysctls'],B.route_get,B.sys_get,B.sys_set,
                              lambda *args:B.C.docker('r1',*args),report_path=output/'recovery_result.json')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input',required=True,help='Interrupted run folder containing recovery_snapshot.json')
    ap.add_argument('--output',required=True,help='New evidence folder outside interrupted run')
    ap.add_argument('--apply',action='store_true',help='Restore saved route and sysctls after jobs/captures have stopped')
    args=ap.parse_args()
    B.C.check_tools()
    from g7 import lock
    with lock():result=recover(args.input,args.output,args.apply)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
