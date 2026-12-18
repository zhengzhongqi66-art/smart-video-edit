"""Exercise director.cmd as shipped, in isolated copies with fresh synthetic sources."""
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
# A clean install cannot rely on an old project, cache, version, reference index or CLI config.
RUNTIME = (
    "director.cmd", "src/director.py", "src/revision.py", "src/soundguard.py", "src/planning.py", "src/explainer.py", "src/studio.py", "src/inventory.py", "src/references.py",
    "src/pipeline.py", "src/smoothness.py", "src/motion.py", "src/storyboard.py", "src/direction.py", "src/editclock.py",
    "src/soundtrack.py", "src/syncmix.py", "src/receipt.py", "src/meter.py", "src/ledger.py",
    "components/__init__.py", "components/canvas.py", "components/bridge.py", "components/numeric.cjs",
    "templates/commerce.json", "templates/intro.json", "templates/tutorial.json", "templates/创作单.md",
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audio_packets(movie):
    return sp.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(movie),
                            "-map", "0:a:0", "-c:a", "copy", "-f", "adts", "pipe:1"])


@unittest.skipUnless(os.name == "nt", "The distribution entry is a Windows .cmd file")
class StudioEndToEnd(unittest.TestCase):
    def setUp(self):
        local = ROOT / ".local"
        local.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=local)
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name) / "isolated"
        self.src = Path(tmp.name) / "新 素材"
        self.src.mkdir()
        for rel in RUNTIME:
            dest = self.app / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dest)

    def cli(self, *args, failure=None):
        env = dict(os.environ, H3_EDIT_PY=sys.executable, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        # No parent PYTHONPATH or meter context may point this process at a different checkout.
        for key in list(env):
            if key.startswith("M0_METER_") or key == "PYTHONPATH":
                del env[key]
        proc = sp.run([os.environ["COMSPEC"], "/d", "/c", "director.cmd", *map(str, args)],
                      cwd=self.app, env=env, stdout=sp.PIPE, stderr=sp.STDOUT,
                      encoding="utf8", errors="replace", timeout=120)
        if failure is not None:
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertRegex(proc.stdout, failure)
        else:
            self.assertEqual(proc.returncode, 0, proc.stdout)
        return proc.stdout

    def movie(self, name, dims, fps, seconds, hz):
        path = self.src / name
        sp.run(["ffmpeg", "-v", "error", "-nostdin", "-n",
                "-f", "lavfi", "-i", f"testsrc2=size={dims}:rate={fps}:duration={seconds}",
                "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={seconds}",
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(path)], check=True, timeout=30)
        return path

    def project(self, name):
        return self.app / "projects" / name

    def send(self, name, *args):
        """Find the one result of this invocation, never pick a previous version."""
        versions = self.project(name) / "versions"
        before = set(versions.glob("*/result.json"))
        output = self.cli(*args)
        new = set(versions.glob("*/result.json")) - before
        self.assertEqual(len(new), 1, output)
        result = new.pop()
        r = read(result)
        self.assertEqual(r["version"], result.parent.name)
        self.assertIn(r["version"], output)
        self.assertEqual(r["sha256"], sha(result.parent / "movie.mp4"))
        self.assertEqual(r["technical"], "decoded")
        self.assertFalse(r["human_confirmation"])
        for file, checksum in r["sidecars"].items():
            self.assertEqual(sha(result.parent / file), checksum)
        receipt = read(self.app / "usage" / name / (r["run_id"] + ".json"))
        self.assertEqual(receipt["status"], "success")
        self.assertGreater(receipt["elapsed_s"], 0)
        return result.parent, r

    def assert_export(self, folder, size, fps, frames, audible):
        cmd = ["ffprobe", "-v", "error", "-count_frames", "-show_streams",
               "-of", "json", str(folder / "movie.mp4")]
        streams = json.loads(sp.check_output(cmd))["streams"]
        self.assertEqual([s["codec_type"] for s in streams], ["video"] + (["audio"] if audible else []))
        v = streams[0]
        self.assertEqual((v["width"], v["height"]), size)
        self.assertEqual(Fraction(v["avg_frame_rate"]), fps)
        self.assertEqual(int(v["nb_read_frames"]), frames)
        if audible:
            a = streams[1]
            self.assertEqual((a["codec_name"], int(a["sample_rate"])), ("aac", 48000))
            self.assertLess(abs(float(a["duration"]) - frames / fps), 1 / fps)
            self.assertLess(abs(float(a["start_time"]) - float(v["start_time"])), 1 / fps)

    def test_intro_stable_order_locked_audio_retitle_and_local_clock(self):
        wide = self.movie("z wide.mp4", "192x108", 30, .4, 450)
        square = self.movie("a square.mp4", "128x128", 25, .4, 730)
        expected = [sha(wide), sha(square)]
        args = (self.src, "--type", "intro", "--title", "产品入门", "--approved-sources")
        first, old = self.send("intro", "studio", "intro", *args, "--preview")
        self.assert_export(first, (1920, 1080), 30, 24, True)
        self.assertEqual([s["sources"][0]["sha256"] for s in read(first / "timeline.json")["sections"]], expected)
        cache = self.project("intro") / "cache" / old["stems"]["folder"]
        locked = read(cache / "audio.json")["locked"]
        self.assertEqual([(c["begin"], c["end"]) for c in locked], [(0, 19200), (19200, 38400)])
        self.assertTrue(all(c["exact"] and c["source_pcm_sha256"] == c["mix_pcm_sha256"] for c in locked))
        original = audio_packets(first / "movie.mp4")
        self.assertTrue(original)
        # Reopen a specific parent in a fresh process, not whichever preview was made last.
        partial, piece = self.send("intro", "render", "intro", "--only", "s02")
        self.assert_export(partial, (1920, 1080), 30, 12, True)
        self.assertEqual(piece["global_offset"], 12)
        self.assertTrue(piece["segments"][0]["reused"])
        receipt, = json.loads(self.cli("report", "intro", "--version", partial.name, "--at", "0.1"))
        self.assertEqual(receipt["position"]["segment"], "s02")
        self.assertEqual(receipt["position"]["global_frame"], 15)
        self.assertAlmostEqual(receipt["position"]["sources"][0]["source_s"], .1)
        self.cli("revise", "intro", first.name, "--text", "hero=新的标题")
        self.cli("plan", "intro")
        second, new = self.send("intro", "render", "intro")
        self.assert_export(second, (1920, 1080), 30, 24, True)
        self.assertEqual(new["parent"], first.name)
        self.assertEqual([s["reused"] for s in new["segments"]], [False, True])
        self.assertTrue(new["audio_reused"])
        self.assertEqual(old["audio_cache"], new["audio_cache"])
        self.assertEqual(old["stems"], new["stems"])
        self.assertEqual(audio_packets(second / "movie.mp4"), original)
        self.assertNotEqual(new["sha256"], old["sha256"])
        self.assertEqual(sha(first / "movie.mp4"), old["sha256"])
        self.assertIn("新的标题", (second / "timeline.json").read_text("utf8"))
        wide.rename(self.src / "a.mp4")
        square.rename(self.src / "z.mp4")
        self.cli("studio", "renamed", *args)
        moved = read(self.project("renamed") / "project.json")
        self.assertEqual([moved["assets"][s["layers"][0]["src"]]["sha256"]
                          for s in moved["segments"]], expected)

    def test_commerce_portrait_mute_and_source_replacement(self):
        take = self.movie("商品.mp4", "108x192", 25, .4, 990)
        self.assertTrue(audio_packets(take))
        (self.src / "参考").mkdir()
        shutil.copyfile(take, self.src / "参考" / "禁止混入.mp4")
        args = (self.src, "--type", "commerce", "--product", "widget", "--title", "商品展示", "--mute")
        self.cli("studio", "deny", *args, failure="没有确认可用")
        self.assertFalse(self.project("deny").exists())
        result, meta = self.send("product", "studio", "product", *args, "--approved-sources", "--preview")
        self.assert_export(result, (1080, 1920), 25, 10, False)
        self.assertIsNone(meta["stems"])
        self.assertIsNone(meta["audio_cache"])
        index = read(self.project("product") / "inventory.json")
        self.assertEqual(index["ignored"]["reference"], 1)
        self.assertEqual(index["duplicate_files"], 0)
        replacement = self.movie("other.mp4", "108x192", 25, .4, 330)
        replacement.replace(take)
        self.cli("plan", "product", failure="内容改变|变化|不一致")
        self.assertEqual(sha(result / "movie.mp4"), meta["sha256"])
        self.assertEqual(len(list(result.parent.glob("*/result.json"))), 1)

    def test_never_replace_tutorial_or_comparison_with_raw_ranking(self):
        self.movie("t.mp4","192x108",24,.75,600)
        self.cli("studio","raw",self.src,"--type","tutorial","--title","教学","--approved-sources",
                 failure="录屏不等于教程")
        data=dict(type="commerce",title="转场",reference="target.mp4",approved="sources")
        spec=self.app/"brief.json"
        spec.write_text(json.dumps(data),encoding="utf8")
        self.cli("studio","guess",self.src,"--brief",spec,failure="指定对标")
        for name in ["raw","guess"]:self.assertFalse(self.project(name).exists())

    def test_tutorial_trim_srt_and_title_avoidance(self):
        self.movie("操作.mp4", "192x108", 24, .75, 600)
        (self.src / "操作.srt").write_text(
            "1\n00:00:00,375 --> 00:00:00,625\n先选工具\n", encoding="utf-8-sig")
        avoid = [56, 306, 604, 180]
        shot = dict(src="操作.mp4", id="demo", range=[.25, .75], evidence="srt", srt="操作.srt",
                    captions=True, avoid=[{"box": avoid}], focus=[.25, .25, .25, .25])
        brief = dict(type="tutorial", title="操作示范", canvas=[1920, 1080, 24], approved="sources", shots=[shot])
        spec = self.app / "brief.json"
        spec.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf8")
        self.cli("studio","guide",self.src,"--brief",spec,"--preview",failure="策划")
        self.assertFalse(self.project("guide").exists())
        # Tiny synthetic windows exercise clock mapping, not novice comprehension.
        case = dict(type="tutorial",audience="初次使用者",goal="选定工具后识别完成状态",
                    prerequisites="测试窗口已打开",approach="跟踪同一个指示标记",sound="原始测试音",fallback="回到起点重新选择",
                    beats=[dict(role=role,why="标记阶段 "+str(i),show="合成图案 "+str(i),say="查看指示区域",
                        proof=dict(basis="observed",observation="合成标记",sha256=sha(self.src/"操作.mp4"),
                                   source_s=[(6+i*2)/24,(8+i*2)/24]))
                        for i,role in enumerate(("start","entry","operate","change","verify"))])
        pitch=self.app/"pitch-input.json"
        pitch.write_text(json.dumps(case),encoding="utf8")
        token=json.loads(self.cli("pitch","guide","--brief",pitch))["pitch"]
        out, r = self.send("guide", "studio", "guide", self.src, "--brief", spec,"--pitch",token,"--preview")
        self.assertEqual(len(read(out/"project.json")["story_plan"]["windows"]),5)
        self.assert_export(out, (1920, 1080), 24, 12, True)
        self.assertIn("captions.srt", r["sidecars"])
        self.assertEqual((out / "captions.srt").read_text("utf-8-sig").strip(),
                         "1\n00:00:00,125 --> 00:00:00,375\n先选工具")
        section, = read(out / "timeline.json")["sections"]
        self.assertEqual(section["sources"][0]["source_s"], [.25, .75])
        self.assertEqual(section["markers"][0]["global_frame"], 3)
        title, = [label for label in section["labels"] if label["name"] == "hero"]
        self.assertEqual(title["box"], [69, 705, 575, 141])
        self.assertGreaterEqual(title["box"][1], avoid[1] + avoid[3])
        self.assertNotIn("先选工具", [label["text"] for label in section["labels"]])
        shot["avoid"] = [{"box": [0, 0, 1920, 1080]}]
        spec.write_text(json.dumps(brief, ensure_ascii=False), encoding="utf8")
        denied=json.loads(self.cli("pitch","blocked","--brief",pitch))["pitch"]
        self.cli("studio", "blocked", self.src, "--brief", spec, "--pitch",denied, failure="保护区|避让")
        self.assertFalse(self.project("blocked").exists())

    def test_stale_inventory_cannot_silently_bind_other_content(self):
        path = self.src / "海报.png"
        Image.new("RGB", (200, 150), "orange").save(path)
        measured = json.loads(self.cli("studio", "still", self.src, "--scan"))
        self.assertFalse(self.project("still").exists())
        Image.new("RGB", (200, 150), "teal").save(path)
        self.cli("studio", "still", self.src, "--inventory", measured["index"], "--approved-sources",
                 "--type", "intro", "--title", "换图", failure="指纹不一致|内容已变")
        self.assertFalse(self.project("still").exists())


if __name__ == "__main__":
    unittest.main()
