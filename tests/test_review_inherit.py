"""Local synthetic clocks and creator events only; no real projects or approvals."""
import unittest

import review
from tests import test_review


class ReviewInheritance(unittest.TestCase):
    def setUp(self):
        fixture = test_review.ReviewTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.make = fixture.make
        self.confirm = fixture.fake_confirm
        self.folder = fixture.folder

    def section(self, version, sid):
        return review.status(self.folder, version)["sections"][sid]

    def test_pending_without_confirmations_survives_multiple_other_edits(self):
        issue = review.note(self.folder, "v1", "改标题", text="产品细节")["issue"]
        self.make("v2", "v1", "a")
        self.make("v3", "v2", "c")
        before = review._events(self.folder)
        for version, parent in (("v2", "v1"), ("v3", "v2")):
            item = self.section(version, "b")
            self.assertEqual(item["status"], "pending_change")
            pending, = item["issues"]
            self.assertEqual(pending["issue"], issue)
            self.assertEqual(pending["origin_version"], "v1")
            self.assertEqual(pending["inherited_from"], parent)
            self.assertEqual(pending["message"], "改标题")
            with self.assertRaisesRegex(ValueError, "待改"):
                self.confirm(version)
            with self.assertRaisesRegex(ValueError, "确认"):
                review.require_approved(self.folder, version)
        self.assertEqual(review._events(self.folder), before)
        self.assertTrue(self.confirm("v3", accept_as_is=True)["creator_approved"])
        self.assertEqual(review._events(self.folder)[-1]["accepted_issues"], [issue])
        self.assertEqual(self.section("v1", "b")["status"], "pending_change")
        self.assertEqual(self.section("v2", "b")["status"], "pending_change")
        self.make("v4", "v3", "a")
        self.assertEqual(self.section("v4", "b")["approved_version"], "v3")

    def test_shifted_then_partial_positions_have_current_clocks_not_old_choices(self):
        self.confirm("v1")
        occurrence = review.find(self.folder, "v1", text="倒入")["candidates"][1]
        review.note(self.folder, "v1", "看清杯口", text="倒入", choice=occurrence["choice"])
        self.make("v2", "v1", duration=35)
        self.make("excerpt", "v2", only="c", duration=35)
        self.assertEqual(self.section("v2", "a")["status"], "confirmed_unchanged")
        for version, frame in (("v2", 118), ("excerpt", 8)):
            p = self.section(version, "c")["issues"][0]["position"]
            self.assertEqual(p["segment_frames"], [8, 9])
            self.assertEqual(p["version_frames"], [frame, frame + 1])
            self.assertEqual((p["frame"], p["global_frame"]), (frame, 118))
            self.assertNotIn("choice", p)
            with self.assertRaisesRegex(ValueError, "待改"):
                self.confirm(version, "c")
        self.assertEqual(self.confirm("v2", "c", accept_as_is=True)["needs_review"], ["b"])

    def test_fix_from_immediate_parent_only_and_sibling_stays_unresolved(self):
        issue = review.note(self.folder, "v1", "换文案", at="3.04")["issue"]
        self.make("v2", "v1", "a")
        self.make("v3", "v2", "b")
        self.make("v4", "v3", "b")
        self.make("sibling", "v2", "c")
        with self.assertRaisesRegex(ValueError, "直接修订"):
            review.fixed(self.folder, "v1", "v3", issue)
        review.fixed(self.folder, "v2", "v3", issue)
        for version in ("v3", "v4"):
            item = self.section(version, "b")
            self.assertNotIn("unlinked_parent_issues", item)
            self.assertEqual(item["status"], "modified_not_confirmed")
            self.assertEqual([i["issue"] for i in item["issues"]], [issue])
        self.assertTrue(self.confirm("v4")["creator_approved"])
        sibling = self.section("sibling", "b")["issues"][0]
        self.assertEqual(sibling["status"], "modified_elsewhere")
        self.assertEqual(sibling["fixed_in"], ["v3"])
        with self.assertRaisesRegex(ValueError, "待改"):
            self.confirm("sibling")

    def test_changed_caption_breaks_link_and_does_not_retarget_by_id(self):
        issue = review.note(self.folder, "v1", "不要遮挡", text="产品")["issue"]
        self.make("v2", "v1", caption="另一个商品")
        self.make("v3", "v2", "b")
        item = self.section("v2", "b")
        self.assertEqual(item["issues"], [])
        self.assertEqual(item["unlinked_parent_issues"], [issue])
        self.assertEqual(item["status"], "needs_review")
        with self.assertRaisesRegex(ValueError, "指定父版"):
            review.fixed(self.folder, "v2", "v3", issue)
        review.fixed(self.folder, "v1", "v2", issue)
        self.assertNotIn("unlinked_parent_issues", self.section("v2", "b"))

    def test_preexisting_acceptance_cannot_cover_a_later_ancestor_note(self):
        self.make("v2", "v1", "a")
        original = review.note(self.folder, "v2", "第一条", at="3")["issue"]
        self.confirm("v2", accept_as_is=True)
        late = review.note(self.folder, "v1", "第二条", at="3.2")["issue"]
        with self.assertRaisesRegex(ValueError, "确认"):
            review.require_approved(self.folder, "v2")
        with self.assertRaisesRegex(ValueError, "待改"):
            self.confirm("v2", "b")
        self.assertTrue(self.confirm("v2", "b", accept_as_is=True)["creator_approved"])
        self.assertEqual(review._events(self.folder)[-1]["accepted_issues"], [late])
        self.assertNotEqual(original, late)

    def test_legacy_confirmation_honours_only_directly_accepted_notes(self):
        review.note(self.folder, "v1", "保留原状", at=0)
        self.confirm("v1", accept_as_is=True)
        self.make("v2", "v1", "b")
        self.confirm("v2", accept_as_is=True)
        path = self.folder / "review" / "events.json"
        data = review.read(path)
        for event in data["events"]:
            event.pop("accepted_issues", None)
        data["checksum"] = review.key(data["events"])
        review.save(path, data)
        self.assertTrue(review.require_approved(self.folder, "v1")["creator_approved"])
        self.assertTrue(review.require_approved(self.folder, "v2")["creator_approved"])
        review.note(self.folder, "v1", "后来要求修改", at=0)
        self.assertFalse(self.section("v2", "a")["approved"])
        self.assertNotIn("evidence", self.section("v2", "a"))


if __name__ == "__main__":
    unittest.main()
