"""T01 acceptance tests: synthetic data, never the live adapter."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import experiment as E
import audit_schema as S
from audit import audit_run
from g7 import configs
from mutation_check import cases

class T01Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='CTN_G7_T01_SYNTHETIC_')
        cls.root=Path(cls.temp.name);cls.base=cls.root/'valid'
        with contextlib.redirect_stdout(io.StringIO()):E.run(cls.base,configs('pilot')[6],True)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_valid_measurement_is_accepted(self):
        self.assertEqual(len(audit_run(self.base)),15)
    def test_34_isolated_corruptions_are_rejected(self):
        for name,file,change in cases():
            with self.subTest(case=name):
                d=self.root/name;shutil.copytree(self.base,d);p=d/file
                if change=='duplicate':
                    p.write_text(p.read_text().replace('"synthetic": true','"synthetic": false, "synthetic": true'))
                elif change in ('overflow','minus_inf'):
                    data=json.loads(p.read_text());data['unvalidated_extra']=float('inf') if change=='overflow' else -float('inf')
                    text=json.dumps(data);p.write_text(text.replace('Infinity','1e309') if change=='overflow' else text)
                else:
                    data=[json.loads(s) for s in p.read_text().splitlines()] if file.endswith('jsonl') else json.loads(p.read_text())
                    change(data)
                    p.write_text(('\n'.join(json.dumps(r) for r in data)+'\n') if file.endswith('jsonl') else json.dumps(data))
                with self.assertRaises(ValueError):audit_run(d)
    def test_strict_json_rejects_nested_duplicates_and_nonfinite(self):
        for text in ('{"a":{"x":1,"x":2}}','{"a":[NaN]}','{"a":[Infinity]}','{"a":[-Infinity]}','{"a":[1e309]}'):
            with self.subTest(text=text),self.assertRaises(ValueError):S.loads(text)
        self.assertEqual(S.loads('{"x":0.0,"a":[true,null]}'),dict(x=0.,a=[True,None]))
    def test_timer_sum_uses_absolute_tolerance(self):
        d=self.root/'absolute_tolerance';shutil.copytree(self.base,d)
        tr=E.load(d/'training_eig.json')
        # T04 has independent span evidence: isolate the aggregate perturbation.
        if E.load(d/'metadata.json')['version']=='CTN-G7-3-T04':
            history=E.load(d/'histories.json')
            history['eig']['history']['32']['selection_total_s']+=1e-8
            E.dump(d/'histories.json',history)
            with self.assertRaisesRegex(ValueError,'Timing aggregate mismatch'):audit_run(d)
            return
        for r in tr:r['selection_s']=1.
        E.dump(d/'training_eig.json',tr)
        history=E.load(d/'histories.json')
        for budget,prefix in history['eig']['history'].items():prefix['selection_total_s']=int(budget)
        history['eig']['history']['32']['selection_total_s']+=1e-8
        E.dump(d/'histories.json',history)
        with self.assertRaisesRegex(ValueError,'Timing aggregate mismatch'):audit_run(d)
    def test_common_packet_timer_requires_exact_copy(self):
        d=self.root/'exact_copy';shutil.copytree(self.base,d)
        rows=E.load(d/'holdout_eig.json');rows[0]['packet_elapsed_s']+=1e-12;E.dump(d/'holdout_eig.json',rows)
        with self.assertRaisesRegex(ValueError,'Experiment/journal mismatch'):audit_run(d)
    def test_normalized_posterior_can_still_fail_replay(self):
        d=self.root/'normalized_wrong';shutil.copytree(self.base,d)
        rows=E.load(d/'training_eig.json');rows[0]['posterior']=dict.fromkeys(S.M.HYPOTHESES,.25);E.dump(d/'training_eig.json',rows)
        with self.assertRaisesRegex(ValueError,'Posterior replay mismatch'):audit_run(d)

if __name__=='__main__':unittest.main(verbosity=2)
