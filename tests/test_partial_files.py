"""Stop, resume and verify a transfer with real files on this operating system."""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from aether.model_download import OperationCancelled, Partial

BLOCK = os.urandom(1 << 20)
SIZE = 48 << 20


def _times(info):
    return {name: getattr(info, name) for name in ("st_size", "st_mtime_ns", "st_ctime_ns")}


class PartialFileTests(unittest.TestCase):
    def transfer(self, stops):
        digest = hashlib.sha256(BLOCK * 48).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            part = Partial(Path(folder), digest)
            offset = 0
            for stop in (*stops, SIZE):
                try:
                    with part.writer(offset, SIZE) as stream:
                        for _ in range(offset, stop, len(BLOCK)):
                            stream.write(BLOCK)
                        if stop < SIZE:
                            raise OperationCancelled()
                        stream.flush()
                        os.fsync(stream.fileno())
                        opened, named = os.fstat(stream.fileno()), part.data.lstat()
                        stream.seek(0)
                        actual = hashlib.file_digest(stream, "sha256").hexdigest()
                        detail = {
                            "digest": actual == digest,
                            "handle": _times(opened),
                            "path": _times(named),
                            "handle after": _times(os.fstat(stream.fileno())),
                            "path after": _times(part.data.lstat()),
                        }
                        try:
                            part.verify(stream, SIZE, digest, lambda: False)
                        except ValueError as error:
                            self.fail(f"{error} {detail}")
                except OperationCancelled:
                    offset = part.received()
                    self.assertEqual(offset, stop)
            self.assertEqual(part.data.stat().st_size, SIZE)

    def test_complete_transfer(self):
        self.transfer(())

    def test_resumed_transfer(self):
        self.transfer((5 << 20, 17 << 20))


if __name__ == "__main__":
    unittest.main()
