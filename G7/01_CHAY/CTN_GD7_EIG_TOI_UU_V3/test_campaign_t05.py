import contextlib,io,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import g7
import campaign_guard as G
import experiment as E

class CampaignTests(unittest.TestCase):
    def test_signature_excludes_ids_and_detects_images_tools(self):
        env=dict(kernel='k',python='p',docker=json.dumps({'Server':{'Version':'d'}}),containerlab='c',nodes={'r1':[dict(Id='old',Image='sha')]})
        first=G.signature(env,False);env['nodes']['r1'][0]['Id']='new'
        self.assertEqual(first,G.signature(env,False))
        for field in ('Image',):
            env['nodes']['r1'][0][field]='different'
            with self.assertRaises(ValueError):G.require_environment(first,G.signature(env,False))
    def test_lock_conflict_does_not_create_output(self):
        with tempfile.TemporaryDirectory(prefix='CTN_SYNTHETIC_') as td:
            out=Path(td)/'out'
            @contextlib.contextmanager
            def busy():raise BlockingIOError('locked');yield
            with patch.object(sys,'argv',['g7','run','pilot','--simulate','--output',str(out)]),patch.object(g7,'lock',busy),self.assertRaises(BlockingIOError):g7.main()
            self.assertFalse(out.exists())
    def test_stale_manifest_blocks_before_output(self):
        with tempfile.TemporaryDirectory(prefix='CTN_SYNTHETIC_') as td:
            out=Path(td)/'out'
            with patch.object(sys,'argv',['g7','run','pilot','--simulate','--output',str(out)]),patch.object(g7,'lock',contextlib.nullcontext),patch.object(G,'verify_package',side_effect=ValueError('stale')),self.assertRaises(ValueError):g7.main()
            self.assertFalse(out.exists())
    def test_resume_stops_on_incomplete_run(self):
        with tempfile.TemporaryDirectory(prefix='CTN_SYNTHETIC_') as td:
            out=Path(td)/'out';out.mkdir();code=g7.hashes();env=G.current_environment(True)
            plan=dict(name='pilot',code=code,configs=g7.configs('pilot'),synthetic=True,environment=env);E.dump(out/'campaign.json',plan)
            cfg=plan['configs'][0];d=out/g7.ident(cfg);d.mkdir();E.dump(d/'metadata.json',dict(config=cfg,code=code,synthetic=True,status='FAILED'));E.dump(d/'environment.json',dict(kernel=env['kernel'],python=env['python'],model=env['model']))
            with patch.object(sys,'argv',['g7','run','pilot','--simulate','--output',str(out)]),patch.object(g7,'lock',contextlib.nullcontext),patch.object(G,'verify_package',return_value=code),patch.object(g7,'run') as run,contextlib.redirect_stdout(io.StringIO()),self.assertRaises((ValueError,KeyError)):g7.main()
            run.assert_not_called();self.assertTrue(d.exists())
    def test_full_rejects_changed_environment_before_output(self):
        with tempfile.TemporaryDirectory(prefix='CTN_SYNTHETIC_') as td:
            out=Path(td)/'full';env=G.current_environment(True);different=dict(env,kernel='different')
            pilot=dict(name='pilot',synthetic=True,environment=different)
            rows=[dict(run=str(i)) for i in range(16)]
            with patch.object(sys,'argv',['g7','run','full','--simulate','--output',str(out)]),patch.object(g7,'lock',contextlib.nullcontext),patch.object(G,'verify_package',return_value=g7.hashes()),patch.object(g7,'campaign_scores',return_value=(pilot,rows,[])),self.assertRaises(ValueError):g7.main()
            self.assertFalse(out.exists())

if __name__=='__main__':unittest.main(verbosity=2)
