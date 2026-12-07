import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lifecycle


class VerificationTest(unittest.TestCase):
    def test_broken_patch_fails_without_host_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "checkout"
            command = workspace / ".rookery" / "verify"
            command.parent.mkdir(parents=True)
            (root / "host-only").touch()
            command.write_text(
                '#!/bin/sh\n'
                'test -z "${GH_TOKEN:-}" || exit 80\n'
                'test -z "${GITHUB_TOKEN:-}" || exit 81\n'
                'test ! -e ../host-only || exit 82\n'
                'test ! -S /var/run/docker.sock || exit 83\n'
                'exit 23\n'
            )
            command.chmod(0o755)
            with patch.dict(os.environ, {"GH_TOKEN": "canary", "GITHUB_TOKEN": "canary"}):
                with self.assertRaises(subprocess.CalledProcessError) as failure:
                    lifecycle.verify(workspace)
            self.assertEqual(failure.exception.returncode, 23)


if __name__ == "__main__":
    unittest.main()
