"""Transport for the existing, isolated G7 Containerlab nodes."""

import select
import subprocess
import time

import backend as B
import packet_core as C

ARMS = {
    'oneshot_buffered': (False, False),
    'persistent_buffered': (True, False),
    'oneshot_immediate': (False, True),
    'persistent_immediate': (True, True),
}

# Both sender arms execute the same function in the same source container.
SEND = '''import socket, sys

def send(sequence, sport, dport):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.bind(('10.0.1.2', sport))
        if sender.sendto(b'CTN-GD6', ('10.0.99.2', dport)) != 7:
            raise RuntimeError('Short UDP send')
    print(f'CTN_SENDTO_OK {sequence} {sport} {dport}', flush=True)

if len(sys.argv) == 4:
    send(*map(int, sys.argv[1:]))
else:
    print('READY', flush=True)
    for line in sys.stdin:
        send(*map(int, line.split()))
'''

# Docker closes stdin when the controller closes its pipe. Stop tcpdump inside
# the container so its final counters reach the audit log before Docker exits.
CAPTURE = '''import os, select, signal, subprocess, sys
child = subprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL)
try:
    while child.poll() is None:
        if select.select([sys.stdin], [], [], .1)[0] and not os.read(0, 1):
            child.send_signal(signal.SIGINT)
            break
finally:
    try:
        result = child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        raise
sys.exit(result)
'''


def command(node, *args, interactive=False):
    return ['docker', 'exec', *(['-i'] if interactive else []), C.PREFIX + node, *args]


def preflight():
    source_route = C.check_lab()
    for node in ('s', 'r1', 'd'):
        C.sh(command(node, 'python3', '-V'))
    for node in ('r1', 'd'):
        C.sh(command(node, 'tcpdump', '--version'))
    return source_route


class DockerCapture(C.Capture):
    def __init__(self, node, direction, interfaces, path, immediate):
        cmd = command(node, 'python3', '-u', '-c', CAPTURE, 'tcpdump',
                      *(['--immediate-mode'] if immediate else []), interactive=True)
        super().__init__(None, direction, interfaces, path, launcher=cmd)

    def stop(self):
        self.proc.stdin.close()

    def close(self):
        try:
            super().close()
            if self.proc.returncode != 0:
                raise RuntimeError(f'Capture controller exited with code {self.proc.returncode}')
        finally:
            for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
                stream.close()


class DockerProber(C.Prober):
    def __init__(self, output, persistent, immediate):
        self.rcap = self.dcap = self.worker = None
        self.sequence = 0
        self.timeout = 2.0
        try:
            self.rcap = DockerCapture('r1', 'out', C.IFACES, output/'tcpdump_r1.log', immediate)
            self.dcap = DockerCapture('d', 'in', C.D_INGRESSES.values(), output/'tcpdump_d.log', immediate)
            self.rcap.start()
            self.dcap.start()
            if persistent:
                self.worker = subprocess.Popen(command('s', 'python3', '-u', '-c', SEND, interactive=True),
                                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                if self.read_response() != b'READY':
                    raise RuntimeError('Sender startup acknowledgement missing')
        except BaseException as error:
            try:
                self.close()
            except BaseException as cleanup:
                error.add_note(f'Startup cleanup: {cleanup!r}')
            raise

    def read_response(self):
        deadline = time.monotonic() + 10
        buffer = b''
        while len(buffer) < 256:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.worker.stdout], [], [], remaining)[0]:
                raise TimeoutError('Sender did not acknowledge request')
            block = self.worker.stdout.raw.read(256 - len(buffer))
            if not block:
                raise RuntimeError('Sender closed its response stream')
            buffer += block
            if b'\n' in buffer:
                line, extra = buffer.split(b'\n', 1)
                if extra:
                    raise RuntimeError('Unexpected response after acknowledgement')
                return line
        raise RuntimeError('Sender response exceeds protocol size')

    def send(self, sport, dport):
        self.sequence += 1
        request = (str(self.sequence), str(sport), str(dport))
        if self.worker is None:
            result = C.sh(command('s', 'python3', '-u', '-c', SEND, *request), timeout=10)
            reply = result.stdout.strip()
        else:
            self.worker.stdin.write((' '.join(request) + '\n').encode())
            self.worker.stdin.flush()
            reply = self.read_response().decode('ascii')
        if reply != C.SEND_ACK + ' ' + ' '.join(request):
            raise RuntimeError('Sender did not acknowledge this exact datagram')
        return subprocess.CompletedProcess(request, 0, C.SEND_ACK + '\n' + reply + '\n', '')

    def close(self):
        try:
            if self.worker is not None:
                try:
                    self.worker.stdin.close()
                    if self.worker.wait(timeout=3) != 0:
                        raise RuntimeError('Sender exited with an error')
                finally:
                    if self.worker.poll() is None:
                        self.worker.kill()
                        self.worker.wait(timeout=3)
                    self.worker.stdout.close()
        finally:
            super().close()


class DockerLive(B.Live):
    transport = None

    def __init__(self, out, cfg):
        super().__init__(out, cfg, preflight=preflight)
        self.environment['transport'] = self.transport

    def start(self):
        self.prober = DockerProber(self.out, *ARMS[self.transport])


def adapter(arm):
    if arm not in ARMS:
        raise ValueError('Unknown transport arm')
    return type('ExperimentDockerLive', (DockerLive,), {'transport': arm})
