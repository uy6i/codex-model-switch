import json
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import closing
from pathlib import Path

import install

sys.path.insert(0, str(install.ROOT / install.SKILL / "scripts"))
import check

PRIMARY = "model-a"
ALTERNATE = "model-b"


def greetings():
    for index, model in enumerate((PRIMARY, ALTERNATE, PRIMARY), 1):
        turn = {"turn_id": str(index)}
        yield "event_msg", dict(turn, type="task_started")
        yield "turn_context", dict(turn, model=model)
        item = {
            "kind": "delegation",
            "namespace": "codex_app",
            "output": "<source_thread_id>parent</source_thread_id>"
                      f"<input>【独立工作会话｜问候 {index}/3】</input>",
        }
        yield "event_msg", dict(turn, type="item_completed", item=item)
        yield "token_usage_record", dict(turn, model=model)
        yield "event_msg", dict(turn, type="task_complete",
                                last_agent_message=f"你好\n\n使用模型：{model}")


class CheckTests(unittest.TestCase):
    def test_distinct_turns(self):
        result = check.progress(greetings(), "parent", PRIMARY, ALTERNATE)
        self.assertTrue(result["ready"])
        self.assertEqual([item["turn"] for item in result["passed"]], ["1", "2", "3"])

    def test_resume_on_next_model(self):
        rows = list(greetings())
        for offset, number, expected in ((5, 2, ALTERNATE), (10, 3, PRIMARY)):
            result = check.progress(rows[:offset], "parent", PRIMARY, ALTERNATE)
            self.assertTrue(result["origin_verified"])
            self.assertFalse(result["ready"])
            self.assertEqual(result["next_greeting"], {"round": number, "model": expected})
        complete = check.progress(rows, "parent", PRIMARY, ALTERNATE)
        self.assertIsNone(complete["next_greeting"])

    def test_later_delegation_does_not_convert_manual_session(self):
        rows = [
            ("event_msg", {"type": "task_started", "turn_id": "manual"}),
            ("event_msg", {"type": "task_complete", "turn_id": "manual"}),
            *greetings(),
        ]
        result = check.progress(rows, "parent", PRIMARY, ALTERNATE)
        self.assertFalse(result["origin_verified"])
        self.assertFalse(result["passed"])
        self.assertIsNone(result["next_greeting"])

    def test_distinct_ids_required(self):
        rows = list(greetings())
        rows[5][1]["turn_id"] = "1"
        with self.assertRaises(ValueError):
            check.progress(rows, "parent", PRIMARY, ALTERNATE)

    def test_wrong_parent(self):
        self.assertFalse(check.progress(greetings(), "other", PRIMARY, ALTERNATE)["passed"])

    def test_false_positives(self):
        for key, value in (("turn_context", PRIMARY), ("token_usage_record", PRIMARY),
                           ("task_complete", "你好\n使用模型：无法确认")):
            with self.subTest(key=key):
                rows = list(greetings())
                for kind, data in rows:
                    if data["turn_id"] == "2" and data.get("type", kind) == key:
                        field = "last_agent_message" if key == "task_complete" else "model"
                        data[field] = value
                result = check.progress(rows, "parent", PRIMARY, ALTERNATE)
                self.assertEqual(len(result["passed"]), 1)

    def test_missing_usage(self):
        rows = [row for row in greetings() if row[0] != "token_usage_record"]
        self.assertFalse(check.progress(rows, "parent", PRIMARY, ALTERNATE)["ready"])

    def test_archived_and_partial_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "archived_sessions" / "rollout-worker.jsonl"
            path.parent.mkdir()
            rows = [("session_meta", {"id": "worker"}), *greetings()]
            with path.open("w", encoding="utf-8") as stream:
                for kind, data in rows:
                    stream.write(json.dumps({"type": kind, "payload": data}) + "\n")
                stream.write('{"type":')
            found = check.rollout(root, "worker")
            self.assertEqual(found, path)
            with closing(check.records(found, "worker")) as events:
                self.assertTrue(check.progress(events, "parent", PRIMARY, ALTERNATE)["ready"])
            self.assertEqual(check.latest_request(check.records(found, "worker")), PRIMARY)
            with self.assertRaises(ValueError):
                list(check.records(found, "wrong-id"))


class InstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "codex"
        self.home.mkdir()
        self.folder = Path(temp.name) / "skills"
        self.target = self.folder / install.SKILL
        self.rules = self.home / "AGENTS.md"

    def apply(self, component="all", remove=False):
        return install.install(self.home, self.folder, component, remove)

    def test_full_install_preserves_override_and_user_edits_outside_block(self):
        self.rules.write_bytes(b"keep")
        override = self.home / "AGENTS.override.md"
        original = "项目要求\r\n已有内容".encode()
        override.write_bytes(original)
        self.apply()
        self.assertFalse(self.apply())
        installed = override.read_bytes()
        self.assertEqual(installed.count(install.START), 1)
        self.assertNotIn(b"\n", installed.replace(b"\r\n", b""))
        template = (install.ROOT / "templates" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(template.strip(), override.read_text(encoding="utf-8"))
        self.assertTrue((self.target / "SKILL.md").is_file())
        self.assertTrue((self.target / "scripts" / "check.py").is_file())
        override.write_bytes(installed + b"later")
        self.apply(remove=True)
        self.assertEqual(override.read_bytes(), original + b"later")
        self.assertEqual(self.rules.read_bytes(), b"keep")
        self.assertFalse(self.target.exists())
        self.assertFalse(self.apply(remove=True))

    def test_signature_can_be_upgraded_without_duplication(self):
        self.apply("signature")
        self.assertFalse(self.target.exists())
        self.apply()
        self.assertFalse(self.apply("signature"))
        text = self.rules.read_text(encoding="utf-8")
        self.assertEqual(text.count("<!-- codex-model-switch:begin -->"), 1)
        self.assertEqual(text.count("无法确认时写"), 1)
        self.assertIn("一律禁止使用子智能体", text)
        for part in ("signature", "skill"):
            with self.assertRaises(ValueError):
                self.apply(part, remove=True)
        self.assertTrue(self.target.is_dir())

    def test_edited_rules_are_preserved(self):
        self.apply("signature")
        edited = self.rules.read_bytes().replace(install.START, install.START + b"keep")
        self.rules.write_bytes(edited)
        for remove in (True, False):
            with self.assertRaises(ValueError):
                self.apply(remove=remove)
            self.assertEqual(self.rules.read_bytes(), edited)
            self.assertFalse(self.target.exists())

    def test_skill_only_install_remove(self):
        self.apply("skill")
        self.assertFalse(self.apply("skill"))
        self.assertFalse(self.rules.exists())
        self.assertTrue((self.target / "SKILL.md").exists())
        self.apply("skill", remove=True)
        self.assertFalse(self.target.exists())

    def test_preserve_other_skill(self):
        self.apply("skill")
        path = self.target / "SKILL.md"
        path.write_bytes(b"keep")
        for remove in (True, False):
            with self.assertRaises(ValueError):
                self.apply(remove=remove)
        self.assertEqual(path.read_bytes(), b"keep")
        self.assertFalse(self.rules.exists())

    def test_failure_rolls_back_partial_install(self):
        replace = install.replace_file

        def fail_on_rules(path, before, after):
            if path == self.rules:
                raise OSError("simulate interrupted installation")
            replace(path, before, after)

        with mock.patch.object(install, "replace_file", side_effect=fail_on_rules):
            with self.assertRaises(OSError):
                self.apply()
        self.assertFalse(self.rules.exists())
        self.assertFalse(self.target.exists())
        self.apply()
        self.assertTrue(self.rules.exists())


if __name__ == "__main__":
    unittest.main()
