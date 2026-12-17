"""Offline conform regressions. All descriptors and fixture movies are synthetic."""
import copy
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

import conform as c
from inventory import scan
from pipeline import digest, read


class AlignmentMath(unittest.TestCase):
    def setUp(self):
        # Orthogonal synthetic descriptors give unambiguous, exact frame identity.
        self.bank = np.eye(140,dtype=np.float32)

    def test_coarse_requires_a_run_not_one_lucky_frame(self):
        b = self.bank
        self.assertFalse(c._coarse(b[:1],b)["eligible"])
        weak = b[50:78].copy()
        weak[3] = b[7]
        bad = c._coarse(weak,b[:28])
        self.assertFalse(bad["eligible"])
        self.assertEqual(bad["strong"],1)
        weak[10:24] = b[8:22]
        good = c._coarse(weak,b[:28])
        self.assertTrue(good["eligible"])
        self.assertEqual(good["longest"],14)
        self.assertFalse(c._coarse(b[60:90],b[:30])["eligible"])

    def test_reordered_candidates_not_joined_across_file_boundary(self):
        a,b = self.bank[:32],self.bank[32:64]
        target = np.vstack([b[10:22],a[20:],b[:14]])
        for files in ({"a":a,"b":b},{"b":b,"a":a}):
            parts = c._path(target,files,14)
            self.assertEqual([(p["src"],p["source_offset"],p["ref_frames"]) for p in parts],
                             [("b",10,[0,12]),("a",20,[12,24]),("b",0,[24,38])])
            self.assertTrue(all(p["status"]=="match" for p in parts))

    def test_forward_and_backward_jump_in_one_take(self):
        b = self.bank
        target = np.vstack([b[4:24],b[49:70],b[12:38]])
        parts = c._path(target,{"take":b},20)
        self.assertEqual([p["src"] for p in parts],["take"]*3)
        self.assertEqual([p["ref_frames"] for p in parts],[[0,20],[20,41],[41,67]])
        self.assertEqual([(p["source_first"],p["source_last"]) for p in parts],
                         [(4,23),(49,69),(12,37)])

    def test_explicit_gaps_at_both_edges_and_in_middle(self):
        b = self.bank
        target = np.vstack([b[100:111],b[:22],b[111:132],b[29:49],b[110:130]])
        parts = c._path(target,{"take":b[:60]},20)
        self.assertEqual([(p["src"],p["ref_frames"]) for p in parts],[
            (None,[0,11]),("take",[11,33]),(None,[33,54]),("take",[54,74]),(None,[74,94])])
        self.assertTrue(all(p["status"]=="gap" and "source_offset" not in p
                            for p in parts if p["src"] is None))

    def test_no_match_and_no_sources(self):
        b = self.bank
        self.assertEqual(c._path(b[80:],{"x":b[:60]},15),
                         [dict(src=None,status="gap",ref_frames=[0,60])])
        with self.assertRaises(ValueError):
            c._path(b[:30],{},15)
        with self.assertRaises(ValueError):
            c._path(b[:30],{"empty":b[:0]},15)
        with self.assertRaises(ValueError):
            c._path(b[:0],{"x":b},15)

    def test_repeated_and_dropped_frame_not_a_new_cut(self):
        x = self.bank
        ref = np.vstack([x[5:30],x[29:50],x[51:80]])
        parts = c._path(ref,{"a":x},25)
        self.assertEqual(len(parts),1)
        self.assertEqual(parts[0]["ref_frames"],[0,len(ref)])
        self.assertEqual(parts[0]["status"],"match")

    def test_change_of_speed_not_confused_with_splice(self):
        x=np.arange(300)
        path=np.rint(83+.84*x+.16*np.maximum(0,x-127)).astype(int)
        fit=c._rate_fit(path,25)
        self.assertEqual(len(fit),2)
        self.assertAlmostEqual(fit[0][3],.84,delta=.01)
        self.assertAlmostEqual(fit[1][3],1.,delta=.01)
        self.assertLess(abs(fit[0][1]-127),5)
        self.assertFalse(c._rate_fit(x+(x>150)*20,25))
        self.assertFalse(c._rate_fit(x,25))
        self.assertFalse(c._rate_fit(np.zeros(300),25))
        self.assertFalse(c._rate_fit(np.rint(x*.61),25))
        bank=np.eye(406,dtype=np.float32)
        found=c._path(bank[path],{"take":bank},25)
        self.assertEqual(len(found),2)
        self.assertEqual({s["status"] for s in found},{"retime"})

    def test_weak_correlation_requires_check(self):
        b = self.bank
        ref = .80*b[:30]+.60*b[30:60]
        parts = c._path(ref,{"candidate":b[:30]},20)
        self.assertEqual(len(parts),1)
        self.assertEqual(parts[0]["status"],"check")

    def test_alignment_crosses_processing_block(self):
        x = np.eye(300,dtype=np.float32)
        parts = c._path(x[8:278],{"take":x},24)
        self.assertEqual(len(parts),1)
        self.assertEqual(parts[0]["ref_frames"],[0,270])
        self.assertEqual(parts[0]["source_offset"],8)


class SyntheticConform(unittest.TestCase):
    @staticmethod
    def _movie(path, frames):
        # Lossless intra frames; 14 fps makes the 7 Hz shortlist deterministic.
        pixels = frames.repeat(2,axis=1).repeat(2,axis=2)
        subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-f","rawvideo","-pix_fmt","gray",
                        "-s","36x64","-r","14","-i","pipe:0","-an","-c:v","libx264",
                        "-crf","0","-preset","ultrafast","-g","1","-bf","0","-pix_fmt","yuv420p",
                        str(path)],input=pixels.tobytes(),check=True)

    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        cls.home, cls.root = base,base/"approved"
        cls.root.mkdir()
        cls.ref = base/"target.mp4"
        a,b,unrelated,missing = np.random.default_rng(87).integers(0,256,(4,70,32,18),dtype=np.uint8)
        for name,frames in (("first",a),("second",b),("unrelated",unrelated)):
            cls._movie(cls.root/(name+".mp4"),frames)
        cls._movie(cls.ref,np.vstack([b[14:42],a[28:56],a[:14],missing[:14],b[:14]]))
        # Same bytes with a very different filename must never count as a source.
        (cls.root/"independent-name.mp4").write_bytes(cls.ref.read_bytes())
        cls.inv = scan(cls.root)
        cls.ids = {Path(row["path"]).stem:k for k,row in cls.inv["assets"].items()}

    def _align(self, tag, assets):
        out = self.home/tag
        before = digest(self.ref)
        report = c.align(self.ref,self.root,dict(self.inv,assets=assets),out,pictures_only=True)
        self.assertEqual(report,read(out/"alignment.json"))
        self.assertEqual(digest(self.ref),before)
        self.assertEqual(report["reference_sha256"],before)
        return report,read(out/"candidates.json")

    def test_real_inventory_reorder_jump_gap(self):
        a,b = self.ids["first"],self.ids["second"]
        rows = self.inv["assets"]
        report,candidates = self._align("all",rows)
        self.assertEqual(report["status"],"picture_map")
        self.assertEqual(report["reference_use"],"analysis_only")
        self.assertEqual(report["semantics"],"not_viewed")
        self.assertEqual(set(report["sources"]),{a,b})
        self.assertEqual({e["id"] for e in candidates},{a,b,self.ids["unrelated"]})
        self.assertEqual([p["src"] for p in report["parts"]],[b,a,a,None,b])
        self.assertEqual([p["ref_frames"] for p in report["parts"]],
                         [[0,28],[28,56],[56,70],[70,84],[84,98]])
        self.assertEqual([p["program"] for p in report["parts"]],[[0,2],[2,4],[4,5],[5,6],[6,7]])
        self.assertEqual([p.get("source") for p in report["parts"]],
                         [[1,3],[2,4],[0,1],None,[0,1]])
        self.assertEqual(report["parts"][3]["status"],"gap")
        reordered,shortlist = self._align("reverse",dict(reversed(list(rows.items()))))
        self.assertEqual(reordered["parts"],report["parts"])
        self.assertEqual(shortlist,candidates)

    def test_exact_copy_only_is_not_a_match(self):
        k = self.ids["independent-name"]
        report,candidates = self._align("copy",{k:self.inv["assets"][k]})
        self.assertEqual(candidates,[])
        self.assertEqual(report["status"],"no_match")
        self.assertEqual(report["parts"],[])

    def test_unrelated_and_unusable_are_not_forced(self):
        rows = copy.deepcopy(self.inv["assets"])
        rows[self.ids["first"]]["usable"]=False
        rows[self.ids["second"]]["status"]="partial"
        report,candidates = self._align("none",rows)
        self.assertEqual(report["status"],"no_match")
        self.assertEqual(report["parts"],[])
        self.assertEqual([e["id"] for e in candidates],[self.ids["unrelated"]])
        self.assertFalse(candidates[0]["eligible"])

    def test_bound_source_digest_checked(self):
        row = dict(self.inv["assets"][self.ids["first"]],sha256="0"*64)
        with self.assertRaises(ValueError):
            c.align(self.ref,self.root,dict(self.inv,assets={"changed":row}),
                    self.home/"stale",pictures_only=True)

    def test_false_shortlist_cannot_promote_all_gaps(self):
        # Force only the shortlist to be optimistic. Actual fine alignment sees unrelated pixels.
        k = self.ids["unrelated"]
        with patch.object(c,"_coarse",return_value=dict(samples=35,strong=7,longest=7,score=.2,eligible=True)):
            report,candidates = self._align("falsepositive",{k:self.inv["assets"][k]})
        self.assertEqual(len(candidates),1)
        self.assertEqual(report["status"],"no_match")
        self.assertTrue(report["parts"])
        self.assertTrue(all(p["status"]=="gap" and p["src"] is None for p in report["parts"]))


if __name__=="__main__":
    unittest.main()
