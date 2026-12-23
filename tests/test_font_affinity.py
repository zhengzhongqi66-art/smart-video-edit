"""Words steer a shortlist; only hard requirements decide eligibility."""
from copy import deepcopy
from pathlib import Path
import unittest
from PIL import Image
import numpy as np
from components import (typefaces, font_selection, font_affinity, art_direction,
                        ink_paint, visual_clock, mv_layout, visual_layout, vector)
from tests.test_art_direction import event, sample, choose


class OpenSelection(unittest.TestCase):
    def test_dimensions_are_not_single_purpose_roles(self):
        table=font_affinity.catalogue()
        self.assertEqual(table.keys(),typefaces.catalogue().keys())
        for face,axes in table.items():
            self.assertEqual(set(axes),{"shape","mood","uses","partners"})
            self.assertTrue(all(len(set(v))>=2 for v in axes.values()),face)
        missing=font_affinity.attributes("longcang",{})
        self.assertTrue(missing["roles"] and missing["weights"])

    def test_soft_context_preserves_every_eligible_alternative(self):
        def pick(**args):
            return font_selection.select("风吹过",faces=["notosanssc","wenkai-light","mashanzheng","inter"],
                                         size=48,**args)
        before=pick()
        guided=pick(prefer=["毛笔、回应","温厚","未定义气质"],role="number",pair_with="zhimangxing")
        self.assertEqual({r['id'] for r in before['available']},{r["id"] for r in guided["available"]})
        self.assertIn("inter",guided["excluded"])
        best=guided["available"][0]
        self.assertEqual(best["id"],"mashanzheng")
        self.assertIn("未定义气质",best["affinity"]["unmatched"])
        self.assertGreater(best["sample"]["stroke_px"],1)
        self.assertIn("正楷",best["affinity"]["pair"]["complementary"])
        self.assertLess(len(pick(role="number",strict_role=True)["available"]),len(before["available"]))
        self.assertRaises(ValueError,pick,relation="contrast")
        self.assertRaises(ValueError,pick,strict_role=True)
        self.assertRaises(ValueError,pick,pair_with="../not-a-font")


class CueEvidence(unittest.TestCase):
    def test_pending_is_not_sung_and_separate_cells_on_same_axis(self):
        c=event("风过 水面")
        c.update(parts=["风过","水面"])
        scheduled=mv_layout.cue(c)
        self.assertTrue(scheduled["phrase_pending"])
        scheduled["closing"]=False
        q=next(x for x in choose(scheduled) if len(x["layers"])==2)
        self.assertGreater(visual_clock.timing(scheduled,q,24)[1],24)
        self.assertIn("非演唱",scheduled["motion"]["basis"])
        c["sync"]=[2,58]
        locked=mv_layout.cue(c)
        q=next(x for x in choose(locked) if x["form"]=="column-flow")
        self.assertEqual(visual_clock.timing(locked,q,24),[0,58])
        a,b=[l["box"] for l in q["layers"]]
        self.assertLessEqual(abs(2*a[0]+a[2]-2*b[0]-b[2]),1)
        self.assertLess(a[1]+a[3],b[1])
        slots=[(0,dict(id="s",frames=58)),(58,dict(id="s",frames=32))]
        layers=list(visual_clock.slices(locked,q,slots))
        self.assertEqual([l["visual_phase"]["offset"] for _,l in layers],[0,58,0])

    def test_exact_path_is_opt_in_and_does_not_inherit_position(self):
        design=sample()
        icon=design["segments"][0]["layers"][-1]
        icon.update(name="sprig",d="M2 2 L8 10 L4 21",width=2,viewBox=[0,0,12,23])
        self.assertNotIn("motif",art_direction.adapt(design))
        profile=art_direction.adapt(design,support="body",mark="sprig")
        voices=profile["voices"]["han"]
        self.assertEqual(voices["support"]["font"],voices["body"]["font"])
        self.assertLess(voices["support"]["scale"],voices["body"]["scale"])
        self.assertNotIn("box",profile["motif"])
        spec=art_direction.finish(voices["display"],profile,True)
        gap=art_direction.mark_space(spec,72)
        patch=Image.new("RGB",(100,200))
        l=dict(kind="column",size=72,finish=spec,text="春",weight=400,font="wenkai",
               box=[0,0,100,200],visual_phase={},color=spec["ink"])
        ink_paint.validate(l)
        ink_paint.apply(patch,l)
        glyph=vector.raster(profile["motif"],100,round(gap*.9),"#000000")
        expected=Image.new("RGB",patch.size)
        expected.paste(glyph,(0,0),glyph)
        np.testing.assert_array_equal(np.asarray(patch)[:gap],np.asarray(expected)[:gap])
        self.assertRaises(ValueError,art_direction.adapt,design,mark="absent")
        design["segments"][0]["layers"].append(dict(icon,width=3))
        self.assertRaises(ValueError,art_direction.adapt,design,mark="sprig")
