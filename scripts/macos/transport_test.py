#!/usr/bin/env python3
"""Exercise the actual QEMU stream adapter and hostbridged on a connected socket pair."""

import ctypes as c
import errno
import concurrent.futures
import select
from pathlib import Path
import io
import socket
import subprocess as sp
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/hostbridge"))
import hostbridged as bridge
import hbproto as hb

WRAPPER = """
#include <sys/types.h>
#include "syborg_hostbridge.h"
#include "syborg_hb_stream.h"
static HbStream st;
void reset(void) { memset(&st,0,sizeof st); }
long get_frame(int fd,unsigned char *buf) { return hb_stream_read(&st,fd,buf); }
long put_frame(int fd,const unsigned char *buf,unsigned n) { return hb_stream_send(&st,fd,buf,n); }
"""


class DarwinStream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "test.dylib"
            sp.run(
                ["clang", "-dynamiclib", "-I", ROOT / "src/qemu-syborg/hw/arm", "-x", "c", "-", "-o", lib],
                input=WRAPPER,
                text=True,
                check=True,
            )
            cls.lib = c.CDLL(str(lib), use_errno=True)

    def setUp(self):
        self.lib.reset()
        self.left, self.right = socket.socketpair()
        self.addCleanup(self.left.close)
        self.addCleanup(self.right.close)
        self.left.settimeout(1)
        self.right.settimeout(1)
        self.d = bridge.Daemon("unused", log=io.StringIO())
        self.addCleanup(self.d.sel.close)
        self.conn = bridge.Conn(self.d, self.right)
        self.d.conns.append(self.conn)
        self.buf = c.create_string_buffer(hb.MAX_MSG)
        self.fd = self.left.fileno()

    def receive(self):
        while True:
            n = self.lib.get_frame(self.fd, self.buf)
            if n >= 0 or c.get_errno() not in (errno.EAGAIN, errno.EWOULDBLOCK):
                break
            self.assertTrue(select.select([self.left], [], [], 1)[0])
        self.assertGreaterEqual(n, hb.HDR_LEN)
        return hb.decode(self.buf.raw[:n], from_guest=False)

    def test_coalesced_and_fragmented_host_service_requests(self):
        a = hb.Msg(hb.OPEN, 1, 1, payload=b"echo").encode()
        b = hb.Msg(hb.REQUEST, 1, 2, 1, payload=b"round-trip").encode()
        self.left.sendall(a[:8])
        self.d.readable(self.conn)
        self.assertEqual(self.d.stats["messages"], 0)
        self.left.sendall(a[8:] + b)
        self.d.readable(self.conn)
        self.assertEqual(self.receive().status, 0)
        self.assertEqual(self.receive().payload, b"round-trip")

    def test_maximum_packet_from_qemu(self):
        for pkt in [
            hb.Msg(hb.OPEN, 1, 1, payload=b"echo"),
            hb.Msg(hb.REQUEST, 1, 2, 1, payload=b"x" * hb.MAX_PAYLOAD),
        ]:
            data = pkt.encode()

            def handle():
                while self.d.stats["messages"] < pkt.id:
                    self.assertTrue(select.select([self.right], [], [], 1)[0])
                    self.d.readable(self.conn)

            with concurrent.futures.ThreadPoolExecutor(1) as pool:
                done = pool.submit(handle)
                while True:
                    n = self.lib.put_frame(self.fd, data, len(data))
                    if n >= 0:
                        self.assertEqual(n, len(data))
                        break
                    self.assertIn(c.get_errno(), (errno.EAGAIN, errno.EWOULDBLOCK))
                    self.assertTrue(select.select([], [self.left], [], 1)[1])
                reply = self.receive()
                done.result()
            self.assertEqual(reply.status, 0)
        self.assertEqual(reply.payload, pkt.payload)

    def test_split_qemu_read_and_peer_close(self):
        msg = hb.Msg(hb.REPLY, 1, 3, payload=b"frame").encode()
        for part in [msg[:3], msg[3:24], msg[24:-1]]:
            self.right.sendall(part)
            self.assertEqual(self.lib.get_frame(self.fd, self.buf), -1)
        self.right.sendall(msg[-1:])
        self.assertEqual(self.receive().payload, b"frame")
        self.right.close()
        self.assertEqual(self.lib.get_frame(self.fd, self.buf), 0)

    def test_oversized_frame_is_fatal(self):
        import errno

        self.right.sendall(hb.Msg(hb.REPLY).encode(declared=hb.MAX_PAYLOAD + 1))
        self.assertEqual(self.lib.get_frame(self.fd, self.buf), -1)
        self.assertEqual(c.get_errno(), errno.EMSGSIZE)
        self.left.sendall(hb.Msg(hb.OPEN).encode(declared=hb.MAX_PAYLOAD + 1))
        self.d.readable(self.conn)
        self.assertTrue(self.conn.dead)


if __name__ == "__main__":
    unittest.main()
