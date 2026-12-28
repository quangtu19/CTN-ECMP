"""Historical CSV vs source summary checks in tiny isolated fixtures."""
import csv,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import history_provenance as H
import g7

class HistoryTests(unittest.TestCase):
    def fixture(self,root):
        rows=[]
        for seed in range(1,31):
            for mode in ('eig','random'):
                d=root/f'seed_{seed:03d}'/mode;d.mkdir(parents=True)
                (d/'metadata.json').write_text(json.dumps(dict(seed=seed,mode=mode,kernel='k')))
                (d/'summary.json').write_text(json.dumps(dict(posterior=dict(zip(('H_L3','H_SPORT','H_DPORT','H_BOTH'),(.97,.01,.01,.01))),n_probes=24)))
                rows.append(dict(seed=seed,mode=mode,correct_map=1,map_hypothesis='H_L3',n_probes=24,kernel='k',expected_hypothesis='H_L3'))
        path=root/'audit_runs.csv';self.write(path,rows)
        return dict(folder=root,csv=path,profile='l3',stage=4),rows
    def write(self,path,rows):
        with path.open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    def test_valid_table_reconciles_all_sixty_runs(self):
        with tempfile.TemporaryDirectory() as td:
            table,rows=self.fixture(Path(td));self.assertEqual(len(H.reconcile_table(table)),60)
    def test_modified_aggregate_value_missing_duplicate_truth_rejected(self):
        for case in ('accuracy','map','missing','duplicate','truth','kernel'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as td:
                table,rows=self.fixture(Path(td))
                if case=='accuracy':rows[0]['correct_map']=0
                elif case=='map':rows[0]['map_hypothesis']='H_BOTH'
                elif case=='missing':rows.pop()
                elif case=='duplicate':rows[-1]=rows[0]
                elif case=='truth':rows[0]['expected_hypothesis']='H_BOTH'
                else:rows[0]['kernel']='other'
                self.write(table['csv'],rows)
                with self.assertRaises(ValueError):H.reconcile_table(table)
    def test_history_without_receipt_rejected_before_output(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'new'
            with self.assertRaisesRegex(ValueError,'history-audit'):g7.analyze(Path(td)/'campaign',out,Path(td)/'old')
            self.assertFalse(out.exists())
    def test_stale_receipt_or_source_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'history_receipt.json').write_text(json.dumps(dict(version='old')))
            with patch.object(H,'certify',return_value=dict(version='changed')),self.assertRaises(ValueError):H.verify(root,root,root)

if __name__=='__main__':unittest.main(verbosity=2)
