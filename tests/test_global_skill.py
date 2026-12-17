"""User bindings must not depend on the caller's project or overwrite its data."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts import global_skill as gs


class UserEntry(unittest.TestCase):
    def test_rebind_remove_and_protect(self):
        with TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()/"other home"/"skills"
            folder = parent/gs.NAME
            self.assertEqual(gs.bind(gs.ROOT,parent,"install"),"installed")
            self.assertEqual(gs.bind(gs.ROOT,parent,"install"),"already-bound")
            self.assertIn(gs.ROOT.as_posix(), (folder/"SKILL.md").read_text("utf8"))
            extra = folder/"note"
            extra.write_text("keep",encoding="utf8")
            with self.assertRaises(ValueError):
                gs.bind(gs.ROOT,parent,"remove")
            self.assertTrue((folder/"SKILL.md").exists())
            extra.unlink()
            self.assertEqual(gs.bind(gs.ROOT,parent,"remove"),"removed")
            self.assertFalse(folder.exists())
            folder.mkdir()
            (folder/"SKILL.md").write_text("other",encoding="utf8")
            for op in ["install","remove","check"]:
                with self.assertRaises(ValueError):
                    gs.bind(gs.ROOT,parent,op)
            self.assertEqual((folder/"SKILL.md").read_text("utf8"),"other")

    def test_call_from_unrelated_directory(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            cwd=base/"caller"
            cwd.mkdir()
            env=dict(os.environ,CODEX_HOME=str(base/"home"),H3_EDIT_PY=sys.executable)
            subprocess.run([sys.executable,"-B","-X","utf8",gs.__file__,"install"],
                           cwd=cwd,env=env,check=True,capture_output=True)
            entry=base/"home"/"skills"/gs.NAME/"SKILL.md"
            self.assertIn((gs.ROOT/"director.cmd").as_posix(),entry.read_text("utf8"))
            result=subprocess.run([str(gs.ROOT/"director.cmd"),"fonts","--text","动态字幕"],
                                  cwd=cwd,env=env,check=True,capture_output=True)
            self.assertIn(b"longcang",result.stdout)
            self.assertEqual(list(cwd.iterdir()),[])

    def test_incomplete_copy(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"完整执行器"):
                gs.bind(Path(tmp),Path(tmp)/"skills","install")
