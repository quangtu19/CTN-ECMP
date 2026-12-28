"""Timer semantics checked with an independently controlled clock."""
import contextlib,io,json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import experiment as E
import backend as B
from audit import audit_run
from g7 import configs
from timing import Timeline,seconds,validate,cost_contract

class Clock:
    def __init__(self):self.value=0
    def __call__(self):return self.value
    def advance(self,ns):self.value+=ns

class TimingTests(unittest.TestCase):
    def test_controlled_nested_clock_without_double_counting(self):
        clock=Clock();t=Timeline(clock)
        with t.span('run'):
            clock.advance(2_000_000_000)
            with t.span('phase'):
                clock.advance(3_000_000_000)
                with t.span('io'):clock.advance(5_000_000_000)
            clock.advance(7_000_000_000)
        spans=validate(t.document())
        self.assertEqual([seconds(s) for s in spans],[17.,8.,5.])
        self.assertEqual(seconds(spans[0])-seconds(spans[1]),9.)
    def test_full_measurement_with_controlled_clock(self):
        clock=Clock();original=E.M.choose
        class Adapter(B.Simulated):
            def configure(self):clock.advance(2_000_000_000);return super().configure()
            def probe(self,flow):clock.advance(3_000_000_000);return super().probe(flow)
        def choose(*args,**kw):clock.advance(1_000_000_000);return original(*args,**kw)
        with tempfile.TemporaryDirectory() as td,patch.object(E,'Timeline',side_effect=lambda:Timeline(clock)),patch.object(B,'Simulated',Adapter),patch.object(E.M,'choose',side_effect=choose),contextlib.redirect_stdout(io.StringIO()):
            d=Path(td)/'valid';E.run(d,configs('pilot')[0],True);scores=audit_run(d)
            for r in scores:
                self.assertEqual(r['baseline_s'],9.)
                self.assertEqual(r['sanity_s'],18.)
                self.assertEqual(r['capture_total_s'],3*r['budget'])
                self.assertEqual(r['selection_total_s'],r['budget'])
                self.assertEqual(r['training_elapsed_s'],4*r['budget'])
    def test_corrupted_timers_and_chronology_are_rejected(self):
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
            root=Path(td);base=root/'base';E.run(base,configs('pilot')[0],True)
            for case in ('zero_elapsed','prefix_future','negative_span','overlap','wrong_phase','missing_span','selection_changed','sanity_changed'):
                with self.subTest(case=case):
                    d=root/case;shutil.copytree(base,d)
                    if case in ('zero_elapsed','prefix_future','sanity_changed'):
                        h=E.load(d/'histories.json')
                        if case=='zero_elapsed':h['eig']['history']['8']['training_elapsed_s']=0.
                        elif case=='prefix_future':h['eig']['history']['8']['timing_end_ns']=10**30
                        else:h['eig']['sanity_s']=0.
                        E.dump(d/'histories.json',h)
                    elif case=='selection_changed':
                        rows=E.load(d/'training_eig.json');rows[0]['selection_s']+=1.;E.dump(d/'training_eig.json',rows)
                    else:
                        doc=E.load(d/'timing.json');spans=doc['spans'];item=next(s for s in spans if s['label']=='selection')
                        if case=='negative_span':item['end_ns']=item['start_ns']-1
                        elif case=='overlap':item['start_ns']=0
                        elif case=='wrong_phase':item['parent']=0
                        else:spans.remove(item)
                        E.dump(d/'timing.json',doc)
                    with self.assertRaises(ValueError):audit_run(d)
    def test_probe_cost_counts_and_synthetic_label(self):
        cost=cost_contract(16,True)
        self.assertEqual(cost['per_method']['total'],65)
        self.assertEqual(sum(cost['per_method'][k] for k in ('baseline','sanity','training','holdout')),65)
        self.assertEqual(cost['planned_acquisition_probes'],3120)
        self.assertEqual(cost['real_packets_represented'],0)
        self.assertEqual(cost['budget_prefixes'][-1]['including_offline_holdout'],65)

if __name__=='__main__':unittest.main(verbosity=2)
