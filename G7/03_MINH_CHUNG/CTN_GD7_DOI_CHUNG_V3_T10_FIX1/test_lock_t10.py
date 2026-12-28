"""Real flock/subprocess tests; cross-user cases need user Terminal sudo."""
import os,stat,subprocess,sys,tempfile,unittest
from pathlib import Path
from lab_lock import lock,open_lock

ROOT=Path(__file__).resolve().parent
class LockTests(unittest.TestCase):
    def test_existing_0600_lock_is_opened_without_create_or_truncate(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'lock';path.write_text('preserved evidence');path.chmod(0o600)
            inode=path.stat().st_ino
            with lock(path):pass
            self.assertEqual(path.read_text(),'preserved evidence');self.assertEqual(path.stat().st_ino,inode)
    def test_new_lock_is_readable_across_users(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'lock'
            with lock(path):self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o644)
    def test_same_inode_conflict_across_processes(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'lock'
            code='from lab_lock import lock;import sys;\nwith lock(sys.argv[1]):print("UNEXPECTED")'
            with lock(path):
                result=subprocess.run([sys.executable,'-B','-c',code,str(path)],cwd=ROOT,capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0);self.assertIn('locked by another',result.stderr)
            with lock(path):pass
    def test_symlink_fifo_and_hardlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);target=root/'target';target.touch();link=root/'symlink';link.symlink_to(target)
            with self.assertRaises(OSError):open_lock(link)
            fifo=root/'fifo';os.mkfifo(fifo)
            with self.assertRaises(ValueError):open_lock(fifo)
            hard=root/'hard';os.link(target,hard)
            with self.assertRaises(ValueError):open_lock(hard)
    def test_child_command_inherits_same_lock_inode(self):
        code='''import os,stat,sys
from pathlib import Path
target=Path(sys.argv[1]).stat()
assert any((lambda s:(s.st_dev,s.st_ino)==(target.st_dev,target.st_ino))(os.fstat(int(p.name))) for p in Path('/proc/self/fd').iterdir() if p.name.isdigit() and int(p.name)>2 and p.exists())
print('INHERITED LOCK PASS')'''
        wrapper='''import sys,functools,lab_lock as L
path=sys.argv[1];code=sys.argv[2]
L.lock=functools.partial(L.lock,path)
sys.argv=['lab_lock','--',sys.executable,'-B','-c',code,path]
sys.exit(L.main())'''
        with tempfile.TemporaryDirectory() as td:
            result=subprocess.run([sys.executable,'-B','-c',wrapper,str(Path(td)/'lock'),code],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('INHERITED LOCK PASS',result.stdout)

if __name__=='__main__':unittest.main(verbosity=2)
