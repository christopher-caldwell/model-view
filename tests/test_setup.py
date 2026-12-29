import json
import runpy
import tempfile
import unittest
from pathlib import Path

setup = runpy.run_path(str(Path(__file__).resolve().parents[1] / "smaller-talk/setup.py"))


class RegistrationTests(unittest.TestCase):
    def test_release_defaults_to_chat(self):
        parse = setup["arguments"]
        self.assertTrue(parse([]).chat_id)
        self.assertTrue(parse(["--chat-id"]).chat_id)
        self.assertFalse(parse(["--project-picker"]).chat_id)

    def test_install_repeat_and_switch(self):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root) / "App Data"
            target = data / "panels/model-view.json"
            picker = setup["manifest"](data, False)
            chat = setup["manifest"](data, True)
            self.assertNotIn("include_chat_id", picker)
            self.assertIn("--project-picker", picker["args"])
            self.assertTrue(chat["include_chat_id"])
            self.assertNotIn("--project-picker", chat["args"])
            self.assertNotEqual(chat["args"][-1], picker["args"][-1])
            register = setup["register"]
            register(target, picker)
            before = target.stat()
            register(target, picker)
            self.assertEqual(target.stat().st_ino, before.st_ino)
            with self.assertRaises(ValueError):
                register(target, chat)
            self.assertEqual(json.loads(target.read_text()), picker)
            register(target, chat, replace=True)
            self.assertEqual(json.loads(target.read_text()), chat)
            self.assertFalse((data / "ModelView").exists())
