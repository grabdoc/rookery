import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lifecycle


class MergeGateTest(unittest.TestCase):
    def evaluate(self, *, opt_in=True, granted=True, writable=True, current="sha", review="APPROVED",
                 state="CLEAN", checks=None, draft=False):
        def api(path):
            if "/actions/variables" in path:
                return {"variables": [{"name": "ROOKERY_AUTO_MERGE", "value": str(opt_in).lower()}]}
            if "/pulls/" in path:
                return {"state": "open", "head": {"sha": current, "ref": "rookery/issue-1"}, "base": {"sha": "base", "ref": "main"}}
            return {"permissions": {"push": writable}, "default_branch": "main"}
        view = {"headRefOid": current, "baseRefOid": "base", "reviewDecision": review, "mergeStateStatus": state,
                "statusCheckRollup": checks or [], "isDraft": draft}
        import json
        with patch.object(lifecycle, "api", side_effect=api), patch.object(lifecycle, "grant", return_value=True), \
                patch.object(lifecycle, "clarified", return_value=("plan", "revision") if granted else None), \
                patch.object(lifecycle, "pages", return_value=[]), patch.object(lifecycle, "post"), \
                patch.object(subprocess, "check_output", return_value=json.dumps(view)), patch.object(subprocess, "run") as call:
            lifecycle.merge_gate("o/r", 2, "base", "sha", "revision")
            return call.call_args.args[0] if call.called else []

    def test_all_conditions_apply_to_exact_head(self):
        for condition in ({"opt_in": False}, {"granted": False}, {"writable": False}, {"current": "new"},
                          {"review": "REVIEW_REQUIRED"}, {"review": "CHANGES_REQUESTED"}, {"state": "BLOCKED"},
                          {"checks": [{"status": "IN_PROGRESS", "conclusion": ""}]}):
            with self.subTest(condition=condition):
                self.assertEqual(self.evaluate(**condition), [])
        self.assertIn("ready", self.evaluate(draft=True))
        self.assertEqual(self.evaluate()[-2:], ["--match-head-commit", "sha"])
