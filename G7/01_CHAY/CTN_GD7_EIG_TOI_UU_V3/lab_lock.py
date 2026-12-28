#!/usr/bin/env python3
"""One shared Linux flock for setup/acquisition/recovery, across user and sudo.

Never truncate/remove the lock: a different inode could allow concurrent holders.
Open existing locks read-only without O_CREAT to respect fs.protected_regular.
"""
import argparse
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys

LOCK_PATH=Path('/tmp/ctn_g7_v3.lock')

def open_lock(path=LOCK_PATH):
    path=Path(path)
    read_flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC
    for _ in range(8):
        try:
            fd=os.open(path,read_flags)
        except FileNotFoundError:
            try:
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o644)
            except FileExistsError:
                continue
            try:os.fchmod(fd,0o644)
            except BaseException:os.close(fd);raise
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
                raise ValueError('Lab lock must be a regular file with one link')
            path_info=os.stat(path,follow_symlinks=False)
            if (info.st_dev,info.st_ino)!=(path_info.st_dev,path_info.st_ino):
                raise ValueError('Lab lock inode changed while opening; stop')
            return fd
        except BaseException:
            os.close(fd);raise
    raise RuntimeError('Lab lock changed repeatedly; stop and inspect, do not delete it')

@contextmanager
def lock(path=LOCK_PATH):
    fd=open_lock(path)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise BlockingIOError('G7 lab is locked by another setup/acquisition/recovery process') from error
        yield fd
    finally:os.close(fd)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('command',nargs=argparse.REMAINDER)
    a=ap.parse_args();command=a.command
    if command[:1]==['--']:command=command[1:]
    if not command:ap.error('A command after -- is required')
    with lock() as fd:
        # Child keeps this same open file description if parent is killed.
        result=subprocess.run(command,pass_fds=(fd,))
    return result.returncode

if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,ValueError,RuntimeError) as error:
        print('LOCK STOP:',error,file=sys.stderr);sys.exit(1)
