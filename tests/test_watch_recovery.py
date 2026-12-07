"""Exercise H2 and real Git across the two publication interruption boundaries."""
import contextlib
import sys
sys.dont_write_bytecode = True
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


cli = load("rookery_cli", ROOT / "rookery")
worker = load("issue_worker", ROOT / "scripts/issue-worker.py")


class RecoveryTest(unittest.TestCase):
    def test_push_then_pr_then_ledger(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp, XDG_CACHE_HOME=tmp):
            self.exercise(Path(tmp))

    def test_clean_machine_recovers_pushed_branch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp, XDG_CACHE_HOME=tmp):
            self.exercise(Path(tmp), fresh=True)

    def exercise(self, root, fresh=False):
        repository = root / "repository"
        subprocess.run(["git", "init", "-q", repository], check=True)
        verify = repository / ".rookery/verify"
        verify.parent.mkdir()
        verify.write_text("#!/bin/sh\ngrep -qx fixed value\n")
        verify.chmod(0o755)
        (repository / "value").write_text("broken\n")

        def git(*args):
            return subprocess.check_output(["git", "-C", repository, *args], text=True).strip()

        git("add", ".")
        git("-c", "user.name=test", "-c", "user.email=test@example.com", "commit", "-qm", "fixture")
        pr = []
        calls = []
        revision = "a" * 64
        url = "https://example.org/pull/1"
        real_invoke = cli.invoke

        def api(path, *args):
            if path.endswith("/pulls"):
                if len(calls) == 1:
                    raise RuntimeError("interrupted after pushing branch")
                pr.append(url)
                return {"html_url": url}
            return {"default_branch": "main"}

        def invoke(*args, **kwargs):
            if args[:3] == ("gh", "repo", "clone"):
                return real_invoke("git", "clone", "--quiet", "--bare", repository, args[4])
            if "implement-issue" in args:
                (args[-2] / "value").write_text("fixed\n")
                return
            if args[:2] == (sys.executable, cli.WORKER):
                if args[2] == "claim":
                    Path(args[-1]).write_text("Fix value")
                    output = f"pr={url}\neligible=false" if pr else f"revision={revision}\neligible=true"
                    return subprocess.CompletedProcess(args, 0, output)
                calls.append("publish")
                with contextlib.chdir(kwargs["cwd"]), contextlib.redirect_stdout(io.StringIO()), \
                        patch.object(sys, "argv", [str(v) for v in args[1:]]), \
                        patch.object(worker, "ready", return_value=("Fix value", revision)), patch.object(worker, "api", api):
                    worker.main()
                raise RuntimeError("interrupted after creating PR")
            return real_invoke(*args, **kwargs)

        db = cli.Ledger("example/repo", ROOT)
        with patch.object(cli, "invoke", side_effect=invoke) as commands, \
                patch.object(cli.lifecycle, "decision", return_value={"plan": "Fix value"}), \
                patch.object(cli.lifecycle, "grant", return_value=("Fix value", revision)), \
                patch.object(cli.lifecycle, "clarified", side_effect=lambda repo, number, grant: grant), \
                patch.object(cli.lifecycle, "verify", side_effect=lambda path: subprocess.run([path / ".rookery/verify"], cwd=path, check=True)):
            with self.assertRaisesRegex(RuntimeError, "after pushing"):
                cli.run_issue("example/repo", 1, ROOT, watching=True)
            pushed = git("rev-parse", "refs/heads/rookery/issue-1")
            self.assertEqual(db.call("pending").strip(), b"1")
            if fresh:
                os.environ["XDG_STATE_HOME"] = str(root / "fresh")
                db = cli.Ledger("example/repo", ROOT)
            with self.assertRaisesRegex(RuntimeError, "after creating"):
                cli.run_issue("example/repo", 1, ROOT, watching=True)
            cli.run_issue("example/repo", 1, ROOT, watching=True)
            self.assertEqual(db.call("pending"), b"")
            self.assertIn(b"published 0" if fresh else b"published 1", db.call("read", 1))
            self.assertEqual(pr, [url])
            self.assertEqual(pushed, git("rev-parse", "refs/heads/rookery/issue-1"))
            self.assertEqual(sum("implement-issue" in call.args for call in commands.call_args_list), 1)


if __name__ == "__main__":
    unittest.main()
