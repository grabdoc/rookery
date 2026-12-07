import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lifecycle


class AuthorizationTest(unittest.TestCase):
    def grant(self, labels, events, permitted):
        with patch.object(lifecycle, "api", return_value={"state": "open", "labels": labels, "title": "Fix", "body": ""}), \
                patch.object(lifecycle, "pages", return_value=events), patch.object(lifecycle, "writer", return_value=permitted):
            return lifecycle.grant("o/r", 1)

    def test_only_current_maintainer_grant(self):
        label = {"name": "rookery-ready"}
        add = {"id": 3, "event": "labeled", "label": label, "actor": {"login": "owner"}}
        self.assertIsNotNone(self.grant([label], [add], True))
        self.assertIsNone(self.grant([label], [add], False))
        self.assertIsNone(self.grant([], [add], True))
        self.assertIsNone(self.grant([label], [add, dict(add, event="unlabeled")], True))

    def test_clarification_waits_for_authorized_answer(self):
        question = {"id": 1, "body": "<!-- rookery:question:abc -->\nWhich format?", "user": {"login": "owner"}}
        answer = {"id": 2, "body": "/rookery answer JSON", "user": {"login": "stranger"}}
        with patch.object(lifecycle, "pages", return_value=[question, answer]), \
                patch.object(lifecycle, "writer", side_effect=lambda repo, who: who == "owner"):
            self.assertIsNone(lifecycle.clarified("o/r", 1, ("Fix", "abc")))
            answer["user"]["login"] = "owner"
            prompt, revision = lifecycle.clarified("o/r", 1, ("Fix", "abc"))
            self.assertIn("JSON", prompt)
            self.assertNotEqual("abc", revision)


if __name__ == "__main__":
    unittest.main()
