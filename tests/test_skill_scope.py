"""Opt in to a selected task, a full segment or the clean variant. Synthetic media only."""
from pathlib import Path
import unittest

from pipeline import digest, read, save
from tests.test_batch import LocalBatch


class Scope(LocalBatch):
    def prepare(self):
        for name in ("甲", "乙"):
            self.pictures(self.jobs/"介绍"/name, ["effect","demo","work"])
        result=self.cmd("skill","plan",self.jobs)
        a,b=result["jobs"]
        self.assertNotEqual(a["project"], b["project"])
        self.assertEqual([(s["id"],s["frames"],s["global_frames"]) for s in a["sections"]],
                         [("effect",90,[0,90]),("demo",90,[90,180]),("work",90,[180,270])])
        self.ticket=result["ticket"]
        self.resume=("skill","resume",self.ticket)
        self.allow=("--approved-sources","--preview")
        self.selected=("--project",a["project"])
        self.folder=self.app/"projects"/a["project"]
        self.other=self.app/"projects"/b["project"]
        self.state=self.app/".local/batches"/a["project"]/"state.json"
        self.sibling=self.app/".local/batches"/b["project"]
        self.original={p:digest(p) for p in self.sibling.iterdir() if p.is_file()}

    def test_no_implicit_batch_render_or_invalid_selector(self):
        self.prepare()
        for flags in (self.allow, ("--only","demo",*self.allow),
                      ("--project","other",*self.allow),
                      ("--all-projects","--only","demo",*self.allow),
                      ("--all-projects","--clean",*self.allow),
                      ("--inspect",*self.selected), self.selected):
            self.cmd(*self.resume,*flags,code=2)
        bad=self.cmd(*self.resume,*self.selected,*self.allow,"--only","absent",code=2)
        self.assertIn("指定段",bad["jobs"][0]["reasons"][0])
        self.assertFalse((self.app/"projects").exists())
        self.assertFalse((self.app/"usage").exists())
        # Even if the second directory disappears, the ticket must not silently rebind.
        (self.jobs/"介绍"/"甲").rename(self.jobs/"介绍"/"丙")
        self.cmd(*self.resume,*self.selected,*self.allow,code=2)
        self.assertFalse((self.app/"projects").exists())

    def test_inspect_cache_only_one_job_clean_and_designed_are_distinct(self):
        self.prepare()
        run=(*self.resume,*self.selected,"--approved-sources")
        inspect=self.cmd(*run,"--inspect","--only","effect")
        self.assertEqual(inspect["ticket"],self.ticket)
        self.assertEqual(inspect["scope"]["not_selected"],1)
        item,=inspect["jobs"]
        self.assertEqual(item["status"],"inspected",item)
        self.assertEqual(item["workload"]["redraw"],["effect"])
        self.assertEqual(item["workload"]["reuse"],[])
        self.assertEqual(item["workload"]["new_stem_pcm_bytes"],0)
        self.assertIsNone(item["workload"]["new_encoded_bytes"])
        self.assertGreater(item["workload"]["free_bytes"],0)
        self.assertFalse((self.folder/"versions").exists())
        self.assertFalse((self.app/"usage").exists())
        self.assertFalse(self.other.exists())
        partial=(*run,"--preview","--only","effect")
        first=self.cmd(*partial)
        self.assertEqual(first["ticket"],self.ticket)
        one,=first["jobs"]
        self.assertEqual(one["status"],"preview",one)
        self.assertEqual(one["redrawn"],["effect"])
        self.assertEqual(len(list((self.folder/"cache").glob("*.mp4"))),1)
        workload=self.cmd(*run,"--inspect")["jobs"][0]["workload"]
        self.assertEqual(workload["reuse"],["effect"])
        self.assertEqual(workload["redraw"],["demo","work"])
        clean=self.cmd(*partial,"--clean")["jobs"][0]
        self.assertEqual(clean["variant"],"clean",clean)
        self.assertNotEqual(one["version"],clean["version"])
        self.assertNotEqual(one["sha256"],clean["sha256"])
        self.assertEqual(one["frames"],clean["frames"])
        self.assertEqual(one["only"],clean["only"])
        attempts=list((self.app/"usage").glob("*/*.json"))
        (self.folder/"brief.json").write_text("{}",encoding="utf8")
        for expected,flags in ((one,()),(clean,("--clean",))):
            again=self.cmd(*partial,*flags)["jobs"][0]
            self.assertFalse(again["rendered_now"])
            self.assertEqual(again["prior"]["sha256"],expected["sha256"])
            self.assertEqual(again["sections"],expected["sections"])
        self.assertEqual(list((self.app/"usage").glob("*/*.json")),attempts)
        self.assertEqual({p:digest(p) for p in self.sibling.iterdir() if p.is_file()},self.original)
        self.assertFalse(self.other.exists())
        self.assertFalse((self.app/".local/trials").exists())
        # A stale or swapped slot is an error, not a licence to render or serve the wrong cut.
        state=read(self.state)
        state["scoped"]["design:effect"]=state["scoped"]["clean:effect"]
        save(self.state,state)
        self.assertEqual(self.cmd(*partial,code=2)["counts"],{"error":1})
        self.assertEqual(list((self.app/"usage").glob("*/*.json")),attempts)
        self.assertEqual(digest(Path(one["movie"])),one["sha256"])

    def test_explicit_group_preflight_and_original_ticket_survive_scoped_request(self):
        self.prepare()
        result=self.cmd(*self.resume,"--inspect","--approved-sources","--all-projects")
        self.assertEqual(result["counts"],{"inspected":2},result)
        self.assertEqual(result["scope"]["not_selected"],0)
        self.assertEqual(result["ticket"],self.ticket)
        self.assertTrue(self.other.exists())
        self.assertFalse((self.app/"usage").exists())
        new=self.cmd(*self.resume,"--project",self.other.name,"--inspect","--approved-sources","--only","work")
        self.assertEqual(new["jobs"][0]["workload"]["global_offset"],180)
        self.assertEqual(new["jobs"][0]["workload"]["frames"],90)
        self.assertEqual(new["scope"]["not_selected"],1)
        self.assertEqual(self.cmd(*self.resume)["counts"],{"planned":2})
        self.assertFalse(list((self.app/"projects").glob("*/versions/*/movie.mp4")))


if __name__=="__main__":
    unittest.main()
