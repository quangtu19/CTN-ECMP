"""T03 tests. Fake router state, real signal dispatch only in test process."""
import copy
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import patch
import backend as B
import restoration as R
import experiment as E
from g7 import configs
from recover_lab import validate_identity,recover

def snapshot():return [dict(dst=B.C.DST_IP,protocol='static',flags=[],nexthops=[dict(**h,flags=[]) for h in B.expected_hops(4)])]
def knobs():return dict(fib_multipath_hash_fields='7',fib_multipath_hash_seed='12345',fib_multipath_hash_policy='0')

class Router:
    def __init__(self,fault=None):
        self.route=snapshot();self.values=knobs();self.calls=[];self.fault=fault
    def hit(self,name):
        self.calls.append(name)
        if self.fault==name:raise RuntimeError('injected '+name)
    def route_get(self):self.hit('route.readback');return copy.deepcopy(self.route)
    def sys_get(self,name):self.hit('read.'+name);return self.values[name]
    def sys_set(self,name,value):self.hit('write.'+name);self.values[name]=value
    def run_route(self,*args):self.hit('route.restore');self.route=snapshot()
    def close_capture(self):self.hit('capture.close')
    def restore(self,path):return R.restore_snapshot(snapshot(),knobs(),self.route_get,self.sys_get,self.sys_set,self.run_route,self.close_capture,path)

class RestoreTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory(prefix='CTN_T03_FIXTURE_');self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def test_supported_route_roundtrip_and_explicit_defaults(self):
        a=snapshot();a[0]['table']=254;a[0]['scope']='global';a[0]['type']='unicast'
        self.assertEqual(R.canonical_route(a),R.canonical_route(snapshot()))
        cmd=R.restore_command(a)
        self.assertIn('static',cmd);self.assertEqual(cmd.count('nexthop'),4)
        self.assertEqual(cmd[:5],['ip','-4','route','replace','unicast'])
    def test_unsupported_attributes_rejected_without_network_writes(self):
        for key,value in dict(prefsrc='10.0.12.1',metric=100,metrics={'mtu':1400},nhid=1,encap={},expires=1,tos=4,unknown=True).items():
            with self.subTest(key=key):
                route=snapshot();route[0][key]=value
                with self.assertRaises(ValueError):R.restore_command(route)
        for key,value in [('flags',['onlink']),('table','other'),('scope','link'),('type','blackhole')]:
            with self.subTest(key=key):
                route=snapshot();route[0][key]=value
                with self.assertRaises(ValueError):R.canonical_route(route)
        route=snapshot();route[0]['nexthops'][0]['flags']=['onlink']
        with self.assertRaises(ValueError):R.canonical_route(route)
    def test_each_cleanup_error_still_attempts_remaining_steps(self):
        faults=['capture.close','route.restore']+['write.'+n for n in R.SYSCTLS]+['route.readback']+['read.'+n for n in R.SYSCTLS]
        for index,fault in enumerate(faults):
            with self.subTest(fault=fault):
                router=Router(fault);path=self.root/f'report{index}.json'
                with self.assertRaises(R.RestoreError):router.restore(path)
                report=E.load(path);self.assertIs(report['restored'],False)
                self.assertEqual(len(router.calls),9)
                for name in R.SYSCTLS:self.assertIn('write.'+name,router.calls);self.assertIn('read.'+name,router.calls)
                self.assertTrue(report['errors'])
    def test_readback_detects_protocol_and_sysctl_mismatch(self):
        for what in ('protocol','sysctl'):
            router=Router()
            if what=='protocol':
                def write(*args):router.route[0]['protocol']='boot'
                router.run_route=write
            else:
                original=router.sys_get
                router.sys_get=lambda n:'999' if n.endswith('seed') else original(n)
            with self.assertRaises(R.RestoreError) as ctx:router.restore(self.root/(what+'.json'))
            self.assertFalse(ctx.exception.report['configuration_restored'])
    def test_success_report_and_capture_error_distinct_from_config(self):
        router=Router();report=router.restore(self.root/'ok.json')
        self.assertTrue(report['restored']);self.assertTrue(report['configuration_restored'])
        router=Router('capture.close')
        with self.assertRaises(R.RestoreError) as ctx:router.restore(self.root/'capture.json')
        self.assertTrue(ctx.exception.report['configuration_restored']);self.assertFalse(ctx.exception.report['restored'])
    def test_sigint_sigterm_during_cleanup_are_deferred_and_recorded(self):
        for sig in (signal.SIGINT,signal.SIGTERM):
            router=Router();old=signal.getsignal(sig)
            def close():os.kill(os.getpid(),sig)
            router.close_capture=close
            with self.assertRaises(R.RestoreError) as ctx:router.restore(self.root/(str(sig)+'.json'))
            self.assertEqual(ctx.exception.report['deferred_signals'],[signal.Signals(sig).name])
            self.assertTrue(ctx.exception.report['configuration_restored'])
            self.assertIs(signal.getsignal(sig),old)
    def test_prober_closes_second_capture_even_after_baseexception(self):
        calls=[]
        class Capture:
            def __init__(self,name):self.name=name
            def close(self):
                calls.append(self.name)
                if self.name=='first':raise KeyboardInterrupt('injected')
        probe=object.__new__(B.C.Prober);probe.rcap=Capture('first');probe.dcap=Capture('second')
        with self.assertRaises(RuntimeError):probe.close()
        self.assertEqual(calls,['first','second'])
    def test_snapshot_written_before_live_start_and_reject_unsupported_early(self):
        nodes=[dict(Id='id',Image='image')]
        def sh(args,**kw):
            class Result:stdout=json.dumps(nodes)
            return Result()
        with patch.object(B.C,'check_tools'),patch.object(B.C,'check_lab',return_value='src 10.0.1.2 via 10.0.1.1'),patch.object(B,'route_get',return_value=snapshot()),patch.object(B,'sys_get',side_effect=lambda n:knobs()[n]),patch.object(B.C,'sh',side_effect=sh):
            adapter=B.Live(self.root,configs('pilot')[0])
            saved=E.load(self.root/'recovery_snapshot.json')
            self.assertEqual(saved['r1_id'],'id');self.assertIsNone(adapter.prober)
        bad=snapshot();bad[0]['prefsrc']='10.0.12.1'
        with patch.object(B.C,'check_tools'),patch.object(B.C,'check_lab',return_value='src 10.0.1.2 via 10.0.1.1'),patch.object(B,'route_get',return_value=bad),patch.object(B,'sys_set') as write:
            with self.assertRaises(ValueError):B.Live(self.root,configs('pilot')[0])
            write.assert_not_called()
    def test_recovery_identity_guard_and_readonly_default(self):
        source=self.root/'interrupted';source.mkdir()
        snap=dict(format='CTN-G7-T03-RECOVERY',prefix=B.C.PREFIX,r1_id='id',r1_image='image',kernel='kernel',route=snapshot(),sysctls=knobs())
        node=dict(Id='id',Image='image',State=dict(Running=True))
        validate_identity(snap,node,'kernel')
        for field,value in [('Id','new'),('Image','new')]:
            bad=copy.deepcopy(node);bad[field]=value
            with self.assertRaises(ValueError):validate_identity(snap,bad,'kernel')
        with self.assertRaises(ValueError):validate_identity(snap,node,'other kernel')
        E.dump(source/'recovery_snapshot.json',snap)
        class Result:stdout=json.dumps([node])
        with patch('recover_lab.platform.release',return_value='kernel'),patch.object(B.C,'sh',return_value=Result()),patch.object(B,'route_get',return_value=snapshot()),patch.object(B,'sys_get',side_effect=lambda n:knobs()[n]),patch.object(B,'sys_set') as write,patch.object(B.C,'docker') as command:
            report=recover(source,self.root/'inspect')
            self.assertEqual(report['mode'],'INSPECT_ONLY');write.assert_not_called();command.assert_not_called()
    def test_real_signals_in_acquisition_preserve_failure_and_restore(self):
        for sig in (signal.SIGINT,signal.SIGTERM):
            for stage in ('start','configure','probe'):
                with self.subTest(signal=sig,stage=stage):
                    d=self.root/(str(sig)+'_'+stage);router=Router()
                    class Interrupted(B.Simulated):
                        def start(self):
                            if stage=='start':os.kill(os.getpid(),sig)
                        def configure(self):
                            if stage=='configure':os.kill(os.getpid(),sig)
                            return super().configure()
                        def probe(self,flow):
                            if stage=='probe':os.kill(os.getpid(),sig)
                            return super().probe(flow)
                        def close(self):
                            report=router.restore(d/'restoration.json');report['synthetic']=True;return report
                    handlers={s:signal.getsignal(s) for s in (signal.SIGINT,signal.SIGTERM)}
                    try:
                        B.C.install_interrupt_handling()
                        with patch.object(B,'Simulated',Interrupted),self.assertRaises(KeyboardInterrupt):E.run(d,configs('pilot')[0],True)
                    finally:
                        for s,handler in handlers.items():signal.signal(s,handler)
                    md=E.load(d/'metadata.json');report=E.load(d/'restoration.json')
                    self.assertEqual(md['status'],'FAILED');self.assertIn('Interrupted by signal',md['error'])
                    self.assertTrue(report['restored']);self.assertEqual(len(router.calls),9)
                    self.assertFalse((d/'FINISHED').exists())
    def test_experiment_preserves_restore_failure_report(self):
        d=self.root/'restore_failure';router=Router('route.restore')
        class Fails(B.Simulated):
            def start(self):raise ValueError('original acquisition failure')
            def close(self):return router.restore(d/'restoration.json')
        with patch.object(B,'Simulated',Fails),self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
        md=E.load(d/'metadata.json');report=E.load(d/'restoration.json')
        self.assertEqual(md['status'],'RESTORE_FAILED');self.assertIn('original acquisition failure',md['error'])
        self.assertFalse(report['restored']);self.assertTrue(report['errors']);self.assertFalse((d/'FINISHED').exists())
    def test_capture_shutdown_attempts_kill_join_and_log_after_error(self):
        calls=[]
        class Proc:
            running=True
            def poll(self):return None if self.running else 0
            def terminate(self):calls.append('terminate');raise RuntimeError('terminate failed')
            def wait(self,timeout):
                calls.append('wait')
                if self.running:raise B.C.subprocess.TimeoutExpired('capture',timeout)
            def kill(self):calls.append('kill');self.running=False
        class Thread:
            def join(self,timeout):calls.append('join')
            def is_alive(self):return False
        class Log:
            def close(self):calls.append('log.close')
        cap=object.__new__(B.C.Capture);cap.proc=Proc();cap.tout=Thread();cap.terr=Thread();cap.log=Log()
        with self.assertRaises(RuntimeError):cap.close()
        self.assertEqual(calls,['terminate','wait','kill','wait','join','join','log.close'])
    def test_recovery_apply_restores_snapshot_without_touching_run(self):
        source=self.root/'saved';source.mkdir();router=Router()
        snap=dict(format='CTN-G7-T03-RECOVERY',prefix=B.C.PREFIX,r1_id='id',r1_image='image',kernel='kernel',route=snapshot(),sysctls=knobs())
        E.dump(source/'recovery_snapshot.json',snap);saved=(source/'recovery_snapshot.json').read_bytes()
        class Result:stdout=json.dumps([dict(Id='id',Image='image',State=dict(Running=True))])
        with patch('recover_lab.platform.release',return_value='kernel'),patch.object(B.C,'sh',return_value=Result()),patch.object(B,'route_get',side_effect=router.route_get),patch.object(B,'sys_get',side_effect=router.sys_get),patch.object(B,'sys_set',side_effect=router.sys_set),patch.object(B.C,'docker',side_effect=lambda node,*args:router.run_route(*args)):
            report=recover(source,self.root/'recovery_result',True)
        self.assertTrue(report['restored']);self.assertEqual((source/'recovery_snapshot.json').read_bytes(),saved)
    def test_journal_close_error_does_not_skip_adapter_restoration(self):
        d=self.root/'journal_close';closed=[]
        original=Path.open
        class Handle:
            def __init__(self,wrapped):self.wrapped=wrapped
            def __getattr__(self,name):return getattr(self.wrapped,name)
            def close(self):self.wrapped.close();raise OSError('injected journal close failure')
        def opened(path,*args,**kwargs):
            handle=original(path,*args,**kwargs)
            return Handle(handle) if path.name=='packets.jsonl' and args and args[0]=='w' else handle
        class Fail(B.Simulated):
            def start(self):raise RuntimeError('acquisition stopped')
            def close(self):closed.append(True);return super().close()
        with patch.object(Path,'open',opened),patch.object(B,'Simulated',Fail),self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
        self.assertEqual(closed,[True]);self.assertEqual(E.load(d/'metadata.json')['status'],'RESTORE_FAILED')
        self.assertTrue(E.load(d/'restoration.json')['restored']);self.assertFalse((d/'FINISHED').exists())

if __name__=='__main__':unittest.main(verbosity=2)
