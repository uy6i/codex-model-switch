import json
import sys
import tempfile
import unittest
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
    def test_preserve_existing_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            path = home / "AGENTS.override.md"
            original = "项目要求\r\n已有内容".encode()
            path.write_bytes(original)
            install.signature(home, False)
            install.signature(home, False)
            self.assertEqual(path.read_bytes().count(install.START), 1)
            install.signature(home, True)
            self.assertEqual(path.read_bytes(), original)

    def test_edited_rules_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            path = install.signature(home, False)
            edited = path.read_bytes().replace(install.START, install.START + b"keep")
            path.write_bytes(edited)
            with self.assertRaises(ValueError):
                install.signature(home, True)
            self.assertEqual(path.read_bytes(), edited)

    def test_skill_install_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            target = install.skill(folder, False)
            install.skill(folder, False)
            self.assertTrue((target / "SKILL.md").exists())
            install.skill(folder, True)
            self.assertFalse(target.exists())

    def test_preserve_other_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            target = install.skill(folder, False)
            path = target / "SKILL.md"
            path.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                install.skill(folder, True)
            self.assertEqual(path.read_bytes(), b"keep")
