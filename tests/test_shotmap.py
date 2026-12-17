"""Shot memory is local selection evidence, not a path, a render, or an authorization."""
from pathlib import Path
import shutil

from pipeline import digest, key, read, save
from tests.test_batch import LocalBatch


class ShotMapTests(LocalBatch):
    def memory(self, token):
        return self.app / ".local" / "shot-maps" / (token + ".json")

    def one(self, *args, status="planned"):
        result = self.cmd("batch", *args, code=0 if status in ("planned", "preview", "reused") else 2)
        self.assertEqual(result["counts"], {status: 1}, result)
        item, = result["jobs"]
        return item

    def lesson(self, folder):
        self.movie(folder / "process.mp4", audio=True)
        lines = ["[起点] 已打开测试文件", "[入口] 设置入口", "[操作] 选择主题",
                 "[变化] 页面变色", "[验证] 重开查看"]
        (folder / "process.srt").write_text("".join(
            f"{i+1}\n00:00:0{i},000 --> 00:00:0{i},900\n{text}\n\n"
            for i, text in enumerate(lines)), encoding="utf8")

    def scramble(self, folder):
        # Reverse lexical order, strip every usage hint, give movie and SRT different stems.
        old = sorted(folder.iterdir())
        before = [digest(f) for f in old]
        for i, file in enumerate(reversed(old)):
            file.rename(folder / (f"{i+30:04}" + file.suffix))
        self.assertEqual([digest(f) for f in sorted(folder.iterdir())], before[::-1])

    def test_three_routes_recall_content_after_renames_and_style_change(self):
        intro = self.jobs / "介绍" / "看作品"
        shop = self.jobs / "电商" / "SKU-A"
        lesson = self.jobs / "教学" / "保存设置"
        self.pictures(intro, ["work", "demo", "effect"])
        self.pictures(shop, ["product", "hook", "result", "demo"])
        self.lesson(lesson)
        recording, markers = (digest(lesson / ("process." + ext)) for ext in ("mp4", "srt"))
        expected = {"intro": ["effect", "demo", "work"], "commerce": ["hook", "product", "demo", "result"]}
        cmd = ("batch", self.jobs, "--verified-markers")
        first = self.cmd(*cmd)
        self.assertEqual(first["counts"], {"planned": 3}, first)
        prior = {job["type"]: job for job in first["jobs"]}
        self.assertEqual(set(prior), {"commerce", "intro", "tutorial"})
        for kind, folder in [("intro", intro), ("commerce", shop), ("tutorial", lesson)]:
            item = prior[kind]
            self.assertEqual(item["selection"], "planned")
            frozen = read(self.memory(item["shot_map"]))
            self.assertEqual(key(frozen)[:32], item["shot_map"])
            self.assertEqual(frozen["kind"], kind)
            shots = frozen["shots"]
            if kind == "tutorial":
                self.assertEqual([s["range"] for s in shots], [[0,1],[1,2],[2,3],[3,4],[4,6]])
                self.assertEqual([s["declared_s"] for s in shots], [[i,i+.9] for i in range(5)])
                self.assertEqual({(s["sha256"], s["marker_hash"]) for s in shots}, {(recording, markers)})
            else:
                self.assertEqual([s["role"] for s in shots], expected[kind])
                for shot in shots:
                    self.assertEqual(shot["sha256"], digest(folder / (shot["role"] + ".png")))
            self.scramble(folder)
        second = self.cmd(*cmd)
        self.assertEqual(second["counts"], {"planned": 3}, second)
        for item in second["jobs"]:
            old = prior[item["type"]]
            self.assertNotEqual(item["project"], old["project"])
            self.assertEqual((item["selection"], item["shot_map"]), ("recalled", old["shot_map"]))
            if item["type"] != "tutorial":
                picks = [d for d in item["decisions"] if d["status"] == "selected"]
                self.assertEqual([d["role"] for d in picks], expected[item["type"]])
                self.assertTrue(all(d["reused"] and d["evidence"] == "metadata" for d in picks))
        self.assertFalse((self.app / "projects").exists())

        # Re-bind against the renamed take, keep the original clock, change only the kit.
        cmd = (lesson, "--type", "tutorial", "--style", "blueprint", "--verified-markers",
               "--approved-sources", "--preview")
        item = self.one(*cmd, status="preview")
        token = prior["tutorial"]["shot_map"]
        self.assertEqual((item["selection"], item["shot_map"]), ("recalled", token))
        self.assertFalse(item["human_approved"])
        base = self.app / "projects" / item["project"] / "versions" / item["version"]
        self.assertEqual(Path(item["movie"]), base / "movie.mp4")
        self.assertEqual(digest(base / "movie.mp4"), item["sha256"])
        project = read(base / "project.json")
        self.assertEqual((project["shot_map"], project["kit"]["style_id"]), (token, "blueprint"))
        source, = project["assets"].values()
        self.assertEqual(Path(source["path"]), next(lesson.glob("*.mp4")))
        timeline = read(base / "timeline.json")
        self.assertEqual((timeline["fps"], timeline["frames"]), (25, 150))
        shots = read(self.memory(token))["shots"]
        for seg, shot in zip(timeline["sections"], shots, strict=True):
            self.assertEqual(seg["id"], shot["role"])
            src, = seg["sources"]
            self.assertEqual((src["sha256"], src["source_s"]), (recording, shot["range"]))
            self.assertEqual(seg["global_frame"], 25*shot["range"][0])
        receipt, = self.cmd("report", item["project"], "--version", item["version"], "--at", "2.4")
        point = receipt["position"]
        self.assertEqual((point["segment"], point["sources"][0]["source_s"]), ("step03_operate", 2.4))
        cached = self.one(*cmd, status="reused")
        self.assertEqual((cached["prior"]["version"], cached["shot_map"]), (item["version"], token))
        self.assertFalse(cached["rendered_now"])

    def test_explicit_reuse_moved_task_and_scope_changes(self):
        shop = self.jobs / "first"
        self.pictures(shop, ["product", "hook", "result", "demo"])
        flags = ("--type", "commerce", "--product", "SKU-A")
        token = self.one(shop, *flags)["shot_map"]
        self.scramble(shop)
        moved = self.jobs / "second"
        shutil.copytree(shop, moved)
        reuse = ("--reuse-shots", token)
        self.one(moved, *flags, status="needs_judgment")
        selected = self.one(moved, *flags, *reuse, "--style", "ink")
        self.assertEqual((selected["selection"], selected["shot_map"]), ("recalled", token))
        # A one-off explicit recall must not create a new task's implicit authority.
        self.one(moved, *flags, status="needs_judgment")
        conflict = self.one(moved, "--type", "commerce", "--product", "SKU-B", *reuse, status="error")
        self.assertIn("商品", conflict["reasons"][0])
        conflict = self.one(moved, "--type", "intro", *reuse, status="error")
        self.assertIn("片型", conflict["reasons"][0])
        target = next(moved.glob("*.png"))
        target.write_bytes(next(f for f in moved.glob("*.png") if f != target).read_bytes())
        conflict = self.one(moved, *flags, *reuse, status="error")
        self.assertIn("变化", conflict["reasons"][0])
        self.assertFalse((self.app / "projects").exists())

    def test_fresh_shots_and_invalid_map_never_silently_fall_back(self):
        intro = self.jobs / "example"
        self.pictures(intro, ["effect", "work", "demo"])
        flags = (intro, "--type", "intro")
        token = self.one(*flags)["shot_map"]
        a, b = intro / "effect.png", intro / "work.png"
        original = a.read_bytes()
        a.write_bytes(b.read_bytes())
        b.write_bytes(original)
        self.assertEqual(self.one(*flags)["shot_map"], token)
        fresh = self.one(*flags, "--fresh-shots")
        self.assertNotEqual(fresh["shot_map"], token)
        self.assertEqual(fresh["selection"], "planned")
        self.assertEqual(read(self.memory(fresh["shot_map"]))["shots"][0]["sha256"], digest(a))
        self.assertEqual(self.one(*flags)["shot_map"], token)
        slot, = (self.memory(token).parent / "tasks").glob("*.json")
        anchor = read(slot)
        save(slot, dict(anchor, shot_map=fresh["shot_map"]))
        self.assertIn("绑定", self.one(*flags, status="error")["reasons"][0])
        save(slot, anchor)
        file = self.memory(token)
        changed = read(file)
        changed["shots"][0]["range"][1] += 1
        save(file, changed)
        for args in [(), ("--reuse-shots", token)]:
            rejected = self.one(*flags, *args, status="error")
            self.assertIn("摘要", rejected["reasons"][0])
        file.rename(file.with_suffix(".held"))
        refused = self.one(*flags, "--reuse-shots", token, status="error")
        self.assertIn("缺少", refused["reasons"][0])
        self.assertFalse((self.app / "projects").exists())

    def test_tutorial_tokens_never_grant_marker_approval(self):
        lesson = self.jobs / "保存设置"
        self.lesson(lesson)
        flags = (lesson, "--type", "tutorial")
        token = self.one(*flags, "--verified-markers")["shot_map"]
        reuse = ("--reuse-shots", token)
        held = self.one(*flags, *reuse, status="needs_judgment")
        self.assertIn("确认", held["reasons"][0])
        self.scramble(lesson)
        self.one(*flags, "--verified-markers", "--fresh-shots", status="needs_judgment")
        other = self.one(*flags, "--verified-markers", "--title", "另一任务", *reuse, status="error")
        self.assertIn("教学目标", other["reasons"][0])
        srt, = lesson.glob("*.srt")
        srt.write_text(srt.read_text("utf8").replace("主题", "颜色"), encoding="utf8")
        rejected = self.one(*flags, "--verified-markers", *reuse, status="error")
        self.assertIn("变化", rejected["reasons"][0])
        self.assertFalse((self.app / "projects").exists())
