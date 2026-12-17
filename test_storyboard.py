"""Local compiler checks. These fixtures do not represent human-reviewed examples."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

import pipeline as p
import storyboard as sb


class StoryboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        p.motion.Image.new("RGB", (160, 90), "#232a34").save(self.path / "z.png")
        self.source = dict(path="z.png", role="source", confirmed=True)
        self.shot = dict(id="demo", label="结果", src="take", range=[0, 4],
                         evidence="user", reason="保留指定操作")
        self.board = dict(mode="cut", type="intro", title="本机合成测试",
                          assets={"take": self.source}, body=[self.shot])
        self.srt = "1\n00:00:00,200 --> 00:00:00,700\n先看这里\n\n2\n00:00:02,000 --> 00:00:02,500\n完成\n"
        (self.path / "a.srt").write_text(self.srt, encoding="utf-8-sig")

    def run_board(self, **kw):
        return sb.compile_story(self.board, base=self.path, **kw)

    def commerce(self):
        self.source["product"] = "new"
        self.board.update(type="commerce", product=dict(id="new", facts={}))

    def test_three_genres_real_plan(self):
        self.board["assets"] = {"ref": {"path": "not-opened", "role": "reference"}, "take": self.source}
        self.shot["alternatives"] = [dict(src="ref", range=[0, 1], status="backup", reason="动作相似")]
        for t in ("intro", "tutorial", "commerce"):
            if t == "commerce":
                self.commerce()
            self.board["type"] = t
            out = self.run_board()
            project = out["project"]
            self.assertEqual(list(project["assets"]), ["take"])
            self.assertEqual(out["decisions"][0]["alternatives"][0]["status"], "excluded")
            p.bind(self.path, project)
            rows, _, _, n = p.plan(self.path, project)
            self.assertEqual(n, 100 if t == "commerce" else 120)
            self.assertEqual(rows[0]["seg"]["layers"][0]["fit"], "contain")

    def test_reference_srt_and_manual_observations_only(self):
        self.board = dict(mode="reverse", product=dict(id="ignore"),
            reference=dict(srt="a.srt", srt_offset=.2, audio="take.wav", audio_offset=.1,
                events=[dict(id="hand", source="user", range=[1, 2], fact="伸手", inference="可能在取物")]))
        self.write_audio()
        r = self.run_board()
        self.assertIsNone(r["project"])
        self.assertNotIn("product", r)
        a, b, c = r["reference"]["events"]
        self.assertEqual((a["range"], a["audio_range"], a["source"]), ([.4, .9], [.5, 1], "srt"))
        self.assertEqual(b["inference"], "可能在取物")
        self.assertNotIn("fact", c)
        self.board["reference"] = {"video": "z.png"}
        self.assertEqual(self.run_board()["reference"]["events"], [])

    def test_stop_and_understanding(self):
        self.board.update(mode="script", reference=dict(srt="a.srt"))
        self.shot.update(line="台词", prompt="推镜")
        self.board["assets"] = {}
        self.assertIsNone(self.run_board()["project"])
        self.board.update(mode="prompt")
        with self.assertRaisesRegex(ValueError, "先确认理解"):
            self.run_board()
        self.board["understanding"] = "skip_requested"
        self.assertIsNone(self.run_board()["project"])
        self.assertFalse((self.path / "project.json").exists())

    def test_old_facts_and_quote_replacement(self):
        self.commerce()
        self.board["reference"] = dict(product="old", key_quotes=["price"],
            events=[dict(range=[1, 2], id="price", source="user", quote="19元两袋")])
        self.board["product"]["facts"] = dict(
            deal=dict(product="new", confirmed=True, source="本期活动", value="29元三袋"),
            old=dict(product="old", confirmed=True, source="上期", value="19元两袋"))
        self.shot.update(line="19元两袋", claims=["deal"], quotes=["price"])
        with self.assertRaisesRegex(ValueError, "price .*19元两袋.*价量"):
            self.run_board()
        self.shot["line"] = "29元三袋"
        with self.assertRaisesRegex(ValueError, "关键原话"):
            self.run_board()
        self.board["quote_changes"] = {"price": dict(approved=True, reason="用户已确认新口播", replacement="29元三袋")}
        self.assertNotIn("old", self.run_board()["product"]["facts"])
        self.shot["sound"] = [dict(track="original", src="take", locked=True)]
        with self.assertRaisesRegex(ValueError, "锁音"):
            self.run_board()
        self.shot.pop("sound")
        self.shot["effects"] = [dict(kind="metric", text="售价19元", range=[0, 1])]
        with self.assertRaisesRegex(ValueError, "包装价量"):
            self.run_board()

    def test_three_openings_share_body(self):
        self.commerce()
        self.board["openings"] = {name: [dict(self.shot, id="hook", range=[0, k], line=name)]
                                  for k, name in enumerate("ABC", 1)}
        with self.assertRaisesRegex(ValueError, "opening"):
            self.run_board()
        rows = [self.run_board(opening=name) for name in "ABC"]
        self.assertEqual([r["frames"] for r in rows], [125, 150, 175])
        self.assertEqual(len({r["body_key"] for r in rows}), 1)
        self.assertEqual(len({p.key(r["project"]["segments"][1:]) for r in rows}), 1)
        self.assertEqual(rows[0]["openings"]["C"]["seconds"], 3)

    def test_protect_and_skip_only_confirmed(self):
        for kind in ("product", "work", "reading", "emotion", "unknown", "wait"):
            self.shot["pauses"] = [dict(kind=kind, range=[1, 2], confirmed=kind != "wait")]
            out = self.run_board()
            self.assertEqual(out["frames"], 120)
            self.assertTrue(out["project"]["segments"][1]["protect"])
        self.shot["pauses"][0]["confirmed"] = True
        self.shot["effects"] = [dict(kind="reveal", text="完成", box=[20, 30, 400, 90], range=[2, 3])]
        self.shot["markers"] = [dict(label="点击", source_s=.5), dict(label="结果", source_s=2, window=[2, 3])]
        self.shot.update(srt="a.srt", captions=True)
        out = self.run_board()
        self.assertEqual((out["frames"], out["skipped"][0]["at_frame"]), (90, 30))
        part = out["project"]["segments"][1]
        self.assertEqual(part["layers"][1]["at"], [0, 30])
        self.assertEqual(part["captions"], [dict(at=[0, 15], text="完成")])
        self.assertEqual(out["timeline"][1]["anchors"][0]["program_s"], 1)
        self.shot.update(protect=True)
        with self.assertRaisesRegex(ValueError, "保护"):
            self.run_board()

    def test_clipped_cue_or_marker_not_moved(self):
        self.shot.update(pauses=[dict(kind="wait", range=[1, 2], confirmed=True)])
        for extra in (dict(srt="a.srt", srt_offset=.5), dict(markers=[dict(source_s=1, label="点击")]),
                      dict(effects=[dict(kind="focus", range=[.5, 2])])):
            self.board["body"] = [dict(self.shot, **extra)]
            with self.assertRaisesRegex(ValueError, "越界、跨剪点"):
                self.run_board()
        self.board["body"] = [dict(self.shot, markers=[dict(source_s=2, label="结果", window=[0, 1])])]
        with self.assertRaisesRegex(ValueError, "预标窗口"):
            self.run_board()

    def write_audio(self):
        with wave.open(str(self.path / "take.wav"), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(b"\0\0" * 48000 * 5)

    def test_sound_start_and_lock(self):
        self.write_audio()
        self.board["assets"]["wav"] = dict(self.source, path="take.wav")
        self.shot.update(pauses=[dict(kind="wait", range=[1, 2], confirmed=True)],
                         sound=[dict(track="original", src="wav", start=.1)])
        a, b = self.run_board()["project"]["segments"]
        self.assertEqual((a["sound"][0]["at"], b["sound"][0]["start"]), ([0, 30], 2.1))
        self.shot["sound"][0]["locked"] = True
        with self.assertRaisesRegex(ValueError, "锁定原声"):
            self.run_board()
        self.shot["pauses"][0]["kind"] = "work"
        self.assertTrue(self.run_board()["project"]["segments"][1]["sound"][0]["locked"])

    def test_unconfirmed_wait_unknown_and_overlapping_ranges(self):
        self.shot["pauses"] = [dict(kind="unknown", range=[0,1], confirmed=True),
                               dict(kind="wait", range=[1,2], confirmed=1)]
        result = self.run_board()
        self.assertEqual(result["frames"], 120)
        self.assertEqual([r["program_frames"] for r in result["pending"]], [[0,30],[30,60]])
        self.shot["pauses"].append(dict(kind="wait", range=[.5,1.5], confirmed=True))
        with self.assertRaisesRegex(ValueError, "重叠"):
            self.run_board()

    def test_marker_point_survives_but_window_does_not(self):
        self.shot["pauses"] = [dict(kind="wait", range=[1,2], confirmed=True)]
        for marker in (dict(label="点击", source_s=.9, window=[.8,1.1]),
                       dict(label="结果", source_s=2.1, range=[1.9,2.3])):
            self.shot["markers"] = [marker]
            with self.assertRaisesRegex(ValueError, "窗口被截断"):
                self.run_board()
        self.shot["markers"] = [dict(label="点击", source_s=.9, window=[.8,1]),
                                dict(label="结果", source_s=2, range=[2,2.3])]
        out = self.run_board()
        self.assertEqual(out["timeline"][1]["anchors"][0]["program_s"], 1)

    def test_srt_millisecond_rounding_and_gap_note(self):
        # 30 fps: 1.033 and 2.067 are rounded representations of frames 31 and 62.
        (self.path/"a.srt").write_text(
            "1\n00:00:00,100 --> 00:00:01,033\n先\n\n2\n00:00:02,067 --> 00:00:02,600\n后\n",
            encoding="utf-8")
        self.shot.update(srt="a.srt", captions=True, pauses=[
            dict(kind="wait", range=[1.033,2.067], confirmed=True)])
        out = self.run_board()
        a, b = out["project"]["segments"]
        self.assertEqual(a["captions"][0]["at"], [3,31])
        self.assertEqual(b["captions"][0]["at"], [0,16])
        self.assertEqual(b["markers"][0]["frame"], 0)
        self.assertAlmostEqual(out["timeline"][1]["anchors"][0]["program_s"], 31/30, places=6)
        self.assertEqual(out["pending"][1]["source"], [2.067,2.6])
        self.shot.update(srt_offset=-.002)
        with self.assertRaisesRegex(ValueError, "跨剪点"):
            self.run_board()

    def test_missing_or_unrepresentable_caption_and_bad_seconds(self):
        self.shot.update(captions=True)
        with self.assertRaisesRegex(ValueError, "没有有效字幕"):
            self.run_board()
        self.shot["srt"] = "a.srt"
        for cue in ("00:00:00,100 --> 00:00:00,101", "00:00:62,000 --> 00:01:03,000"):
            (self.path/"a.srt").write_text("1\n"+cue+"\n内容", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "不足一帧|分秒"):
                self.run_board()

    def test_audible_original_in_wait_is_not_dropped(self):
        self.board["assets"]["wav"] = dict(self.source, path="take.wav")
        self.shot.update(pauses=[dict(kind="wait", range=[1,2], confirmed=True)],
                         sound=[dict(track="original", src="wav", start=.25)])
        # A single opposite-phase stereo click inside the offset cut would vanish in a mono sum.
        pcm = bytearray(5*48000*4)
        i = (round(2.25*48000)-1)*4
        pcm[i:i+4] = b"\x00\x40\x00\xc0"
        with wave.open(str(self.path/"take.wav"), "wb") as f:
            f.setparams((2,2,48000,0,"NONE",""))
            f.writeframes(pcm)
        with self.assertRaisesRegex(ValueError, "等待含原声"):
            self.run_board()
        self.shot["sound"][0]["start"] = 0
        checked = self.run_board()["skipped"][0]["checked_original"]
        self.assertEqual(checked, [dict(src="wav", samples=48000, peak=0)])

    def test_conflicting_voice_or_complete_deleted_clip(self):
        self.write_audio()
        self.board["assets"]["wav"] = dict(self.source, path="take.wav")
        self.shot["sound"] = [dict(track="original", src="wav"),
                              dict(track="voice", src="wav", sample_at=[47,99])]
        with self.assertRaisesRegex(ValueError, "重叠会静音"):
            self.run_board()
        self.shot["pauses"] = [dict(kind="wait", range=[1,1.5], confirmed=True),
                               dict(kind="wait", range=[1.5,2], confirmed=True)]
        self.shot["sound"] = [dict(track="music", src="wav", at=[30,60])]
        with self.assertRaisesRegex(ValueError, "整条声音"):
            self.run_board()
        for track in ("voice", "sfx"):
            self.shot["sound"] = [dict(track=track, src="wav", sample_at=[47999,48001])]
            with self.assertRaisesRegex(ValueError, "配音或音效"):
                self.run_board()

    def test_sample_accurate_split_adds_no_rounding_or_unwanted_at(self):
        self.write_audio()
        self.board["assets"]["wav"] = dict(self.source, path="take.wav")
        self.shot.update(range=[1,4], pauses=[dict(kind="work", range=[2,3])],
                         sound=[dict(track="voice", src="wav", start=123/48000, sample_at=[17,96003])])
        result = self.run_board()
        cues = [s["sound"][0] for s in result["project"]["segments"]]
        self.assertEqual([s["sample_at"] for s in cues], [[17,48000],[0,48000],[0,3]])
        self.assertTrue(all("at" not in s for s in cues))
        self.assertEqual([round(s["start"]*48000) for s in cues], [123,48106,96106])
        self.assertEqual(result["timeline"][2]["sound"][0]["program_samples"], [96000,96003])
        self.shot["sound"][0]["locked"] = True
        with self.assertRaisesRegex(ValueError, "sample_at"):
            self.run_board()

    def test_source_boundaries(self):
        self.commerce()
        for extra in (dict(product="old"), dict(confirmed=False), dict(role="reference"),
                      dict(packaging_issue=True), dict(exclude=[[3, 5]]), dict(allow=[0, 1]),
                      dict(path="https://example.invalid/a.png"), dict(sha256="incorrect")):
            self.board["assets"]["take"] = {**self.source, **extra}
            with self.assertRaises(ValueError):
                self.run_board()

    def test_local_cli_check_create_and_no_overwrite(self):
        folder = self.path / "out"
        path = self.path / "board.json"
        argv = ["demo", str(path)]
        with patch("director.project_folder", return_value=folder), contextlib.redirect_stdout(io.StringIO()):
            p.save(path, self.board)
            sb.cli(argv + ["--check"])
            self.assertFalse(folder.exists())
            sb.cli(argv)
            before = p.digest(folder / "project.json")
            with self.assertRaises(FileExistsError):
                sb.cli(argv)
            self.assertEqual(before, p.digest(folder / "project.json"))
            self.assertFalse((folder / "versions").exists())


if __name__ == "__main__":
    unittest.main()
