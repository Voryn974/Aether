"""Release signing with throwaway keys and fixture files. Never contacts GitHub."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aether.update_manifest import (
    EDITIONS,
    PACKAGES,
    open_manifest,
    package_for,
    package_names,
    seal,
)
from scripts import sign_update

PHRASE = "a fixture passphrase"
CHANGES = """# Notes
## 1.0.1
### Fixed
- Shared.
<!-- full:start -->
- Full only.
<!-- full:end -->
"""


class SigningTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "update.key"
        # The real cost parameters are for a key at rest, not for a test.
        for name in ("OPSLIMIT", "MEMLIMIT"):
            patch = mock.patch.object(
                sign_update._KDF, name + "_MODERATE", getattr(sign_update._KDF, name + "_MIN")
            )
            patch.start()
            self.addCleanup(patch.stop)

    def test_key_is_encrypted_and_never_replaced(self):
        public = sign_update.create_key(self.path, PHRASE)
        key = sign_update.load_key(self.path, PHRASE)
        self.assertEqual(key.verify_key.encode().hex(), public)
        self.assertNotIn(key.encode().hex(), self.path.read_text())
        with self.assertRaisesRegex(ValueError, "Wrong passphrase"):
            sign_update.load_key(self.path, "not the passphrase")
        with self.assertRaises(FileExistsError):
            sign_update.create_key(self.path, PHRASE)
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            sign_update.create_key(sign_update.ROOT / "docs/update.key", PHRASE)

    def test_manifest_covers_every_edition_and_opens_in_the_app(self):
        names = [package_names(e, "1.0.1", kind)[0] for e in EDITIONS for kind in PACKAGES]
        sums = "".join(f"{index:064x}  {name}\n" for index, name in enumerate(names))
        sizes = {name: 5000 + index for index, name in enumerate(names)}
        payload = sign_update.build_manifest("1.0.1", "a" * 40, sums, sizes, CHANGES)
        public = sign_update.create_key(self.path, PHRASE)
        key = sign_update.load_key(self.path, PHRASE)
        envelope = seal(payload, lambda data: key.sign(data).signature)
        manifest = open_manifest(envelope, [public], "1.0.1")
        self.assertEqual(package_for(manifest, "Full", "portable")["size"], sizes[names[-1]])
        self.assertNotIn("Full only", json.dumps(manifest["notes"]["Base"]))
        self.assertIn("Full only", json.dumps(manifest["notes"]["Full"]))
        with self.assertRaisesRegex(ValueError, "Expected one"):
            sign_update.build_manifest("1.0.1", "a" * 40, sums.split("\n", 1)[1], sizes, CHANGES)


if __name__ == "__main__":
    unittest.main()
