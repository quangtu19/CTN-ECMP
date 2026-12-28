"""Fault injection through Live/Prober, with fake send/capture only."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import backend as B
import experiment as E
from audit import audit_run
from g7 import configs

CASES=('before_send','sender_timeout_unknown','sender_error_ack','sender_missing_ack',
       'after_send','missing_r1','missing_d','mismatch','inactive_branch','interrupt_after_send')

def fake_live(case):
    class Capture:
        def __init__(self,which):self.which=which
        def drain(self):
            if case=='before_send' and self.which=='r1':raise RuntimeError('before send')
        def wait(self,*args):
            if self.which=='r1':
                if case=='after_send':raise RuntimeError('after confirmed send')
                if case=='interrupt_after_send':raise KeyboardInterrupt('interrupted after send')
                return None if case=='missing_r1' else dict(iface='eth5' if case=='inactive_branch' else 'eth2')
            return None if case=='missing_d' else dict(iface='eth2' if case=='mismatch' else 'eth1')
        def close(self):pass
    def send(*args,**kwargs):
        if case=='sender_timeout_unknown':raise subprocess.TimeoutExpired('fake_sender',10,output=b'',stderr=b'timeout')
        if case=='sender_error_ack':raise subprocess.CalledProcessError(1,'fake_sender',output=B.C.SEND_ACK+'\n',stderr='error after send')
        return subprocess.CompletedProcess('fake_sender',0,'' if case=='sender_missing_ack' else B.C.SEND_ACK+'\n','')
    class Live(B.Live):
        calls=0;closed=0
        def __init__(self,out,cfg):self.cfg=cfg;self.environment=dict(FAULT_INJECTION=True)
        def start(self):
            self.prober=object.__new__(B.C.Prober);self.prober.src=999
            self.prober.rcap=Capture('r1');self.prober.dcap=Capture('d');self.prober.timeout=.01
        def configure(self):return B.Simulated.configure(self)
        def inspect_state(self):return self.configure()
        def probe(self,flow):
            type(self).calls+=1
            with patch.object(B.C,'sh',side_effect=send):return super().probe(flow)
        def close(self):type(self).closed+=1;return dict(restored=True,fixture=True)
    return Live

def inject(folder,case):
    adapter=fake_live(case);cfg=configs('pilot')[0]
    with patch.object(B,'Live',adapter),contextlib.redirect_stdout(io.StringIO()):
        try:E.run(folder,cfg,False)
        except (Exception,KeyboardInterrupt):pass
    return adapter

class AttemptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='CTN_G7_T02_SYNTHETIC_');self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def test_ten_live_path_faults_are_preserved_and_not_retried(self):
        for case in CASES:
            with self.subTest(case=case):
                folder=self.root/case;adapter=inject(folder,case)
                md=E.load(folder/'metadata.json');events=[json.loads(s) for s in (folder/'attempts.jsonl').read_text().splitlines()]
                self.assertEqual([r['event'] for r in events],['START','END'])
                end=events[-1];self.assertEqual(end['outcome'],'FAILED');self.assertIsNotNone(end['error'])
                self.assertEqual((adapter.calls,adapter.closed),(1,1))
                self.assertEqual(md['status'],'FAILED');self.assertFalse((folder/'FINISHED').exists())
                self.assertEqual(md['probe_counts']['attempted'],1);self.assertEqual(md['probe_counts']['failed'],1)
                self.assertEqual(md['probe_counts']['valid_observations'],0)
                if case=='before_send':
                    self.assertEqual(end['send_state'],'NOT_SENT');self.assertEqual(md['physical_probes'],0)
                elif case in ('sender_timeout_unknown','sender_missing_ack'):
                    self.assertEqual(end['send_state'],'UNKNOWN');self.assertIsNone(md['physical_probes'])
                else:
                    self.assertEqual(end['send_state'],'CONFIRMED');self.assertEqual(md['physical_probes'],1)
                if case in ('missing_r1','missing_d','mismatch','inactive_branch'):
                    self.assertIsNotNone(end['observation'])
                    self.assertNotEqual(end['observation']['status'],'OK')
                if case=='sender_error_ack':self.assertEqual(end['sender']['stderr'],'error after send')
                with self.assertRaises(ValueError):audit_run(folder)
    def test_stale_send_evidence_is_reset(self):
        class FailSecond(B.Simulated):
            calls=0
            def probe(self,flow):
                self.calls+=1
                if self.calls==2:raise RuntimeError('second attempt fails before returning')
                return super().probe(flow)
        d=self.root/'second'
        with patch.object(B,'Simulated',FailSecond),self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
        events=[json.loads(s) for s in (d/'attempts.jsonl').read_text().splitlines()]
        self.assertIsNone(events[-1]['observation']);self.assertEqual(E.load(d/'metadata.json')['probe_counts']['valid_observations'],1)
    def test_success_attempts_reconcile_and_tampering_fails(self):
        d=self.root/'valid'
        with contextlib.redirect_stdout(io.StringIO()):E.run(d,configs('pilot')[0],True)
        self.assertEqual(len(audit_run(d)),15)
        original=(d/'attempts.jsonl').read_text();md=E.load(d/'metadata.json')
        self.assertEqual(md['probe_counts']['simulated'],195)
        for case in ('remove_end','unknown_send','wrong_tuple','failed_end','changed_counter'):
            with self.subTest(case=case):
                x=self.root/case;shutil.copytree(d,x)
                rows=[json.loads(s) for s in original.splitlines()]
                if case=='remove_end':rows.pop()
                elif case=='unknown_send':rows[1]['send_state']='UNKNOWN'
                elif case=='wrong_tuple':rows[1]['sport']+=1
                elif case=='failed_end':rows[1]['outcome']='FAILED'
                else:
                    data=E.load(x/'metadata.json');data['probe_counts']['failed']=1;E.dump(x/'metadata.json',data)
                (x/'attempts.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
                with self.assertRaises(ValueError):audit_run(x)
    def test_start_is_persisted_before_adapter_call(self):
        d=self.root/'start_first'
        class Check(B.Simulated):
            def probe(self,flow):
                rows=[json.loads(s) for s in (d/'attempts.jsonl').read_text().splitlines()]
                assert rows[-1]['event']=='START'
                raise RuntimeError('checked durable start')
        with patch.object(B,'Simulated',Check),self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
    def test_failure_during_training_keeps_previous_attempts(self):
        d=self.root/'training_failure'
        class FailTraining(B.Simulated):
            calls=0
            def probe(self,flow):
                self.calls+=1
                if self.calls==11:raise RuntimeError('failure on second training probe')
                return super().probe(flow)
        with patch.object(B,'Simulated',FailTraining),self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
        events=[json.loads(s) for s in (d/'attempts.jsonl').read_text().splitlines()]
        md=E.load(d/'metadata.json')
        self.assertEqual(len(events),22)
        self.assertEqual((events[-1]['phase'],events[-1]['step'],events[-1]['seq']),('training',2,11))
        self.assertEqual(md['probe_counts']['attempted'],11)
        self.assertEqual(md['probe_counts']['valid_observations'],10)
        self.assertEqual(md['probe_counts']['failed'],1)
        self.assertEqual(len((d/'packets.jsonl').read_text().splitlines()),10)

if __name__=='__main__':unittest.main(verbosity=2)
