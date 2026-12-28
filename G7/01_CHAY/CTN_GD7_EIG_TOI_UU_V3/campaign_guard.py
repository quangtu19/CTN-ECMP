"""Campaign identity: stable environment fields, no temporary container IDs."""
import json
import platform
import sys
import backend as B
import audit_schema as S

def verify_package(root,hashes):
    expected=S.load(root/'MANIFEST.json')
    S.require(expected==hashes(),'Package differs from MANIFEST; stop before changing output/lab')
    return expected

def signature(env,synthetic):
    if synthetic:
        return dict(kind='SYNTHETIC',kernel=env['kernel'],python=env['python'],model=env['model'])
    docker=json.loads(env['docker'])
    return dict(kind='REAL',kernel=env['kernel'],python=env['python'],
                images={n:rows[0]['Image'] for n,rows in sorted(env['nodes'].items())},
                docker_server=docker['Server']['Version'],containerlab=env['containerlab'].strip())

def current_environment(synthetic):
    if synthetic:return signature(dict(kernel=platform.release(),python=platform.python_version(),model='SHA256 software checks only'),True)
    B.C.check_tools();B.C.check_lab()
    env=dict(kernel=platform.release(),python=platform.python_version(),
        nodes={n:json.loads(B.C.sh(['docker','inspect',B.C.PREFIX+n]).stdout) for n in ('s','r1','r2','r3','r4','r5','d')},
        docker=B.C.sh(['docker','version','--format','{{json .}}']).stdout,
        containerlab=B.C.sh(['containerlab','version']).stdout)
    return signature(env,False)

def require_environment(expected,actual):
    S.require(expected==actual,'Environment changed: kernel/Python/image/tool versions; keep data and use a new campaign')
