"""Offline unit tests — no API key, no credit used.

Run:  py -m unittest discover -s tests -v      (Windows)
      python -m unittest discover -s tests -v  (Linux/macOS)
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autogen_ext.models.replay import ReplayChatCompletionClient  # noqa: E402

from agents.author import create_author  # noqa: E402
from agents.editor import checklist_failures, create_editor, weighted_score  # noqa: E402
from agents.storyteller import create_storyteller  # noqa: E402
from core.checks import count_words, run_checks  # noqa: E402
from core.orchestrator import run_pipeline  # noqa: E402
from core.parsing import parse_json, parse_plan, parse_story_output, quote_in_text  # noqa: E402
from core.request import normalize_input  # noqa: E402
from core.transcript import Transcript, setup_logging  # noqa: E402

logging.getLogger("story").addHandler(logging.NullHandler())  # keep warnings out of the test output
logging.getLogger("story").propagate = False

SAMPLE = json.loads((ROOT / "input.json").read_text(encoding="utf-8"))
CRITERIA = ["personalization", "requirements", "coherence", "age_fit", "safety", "creativity", "persian_quality"]


def story_of(words: int, extra: str = "") -> str:
    sent = "آراد با مامان و رابو در ایستگاه فضایی قدم زد."  # 9 words
    return (extra + " " + " ".join([sent] * (words // 9))).strip()


def author_reply(story: str, adult: str = "مامان") -> str:
    return (f"<plan>GOAL: g\nADULT: {adult}</plan><title>ماجرای آراد</title><moral>کمک خواستن خوب است.</moral>"
            f"<characters>آراد، رابو</characters><story>{story}</story>")


def review(verdict: str, score: int = 9, child_ok: bool = True, evidence: str = "آراد با مامان و رابو در ایستگاه فضایی قدم زد") -> str:
    return json.dumps({
        "verdict": verdict,
        "checklist": {"child_drives_solution": {"pass": child_ok, "evidence": evidence}},
        "scores": {k: score for k in CRITERIA},
        "critical_issues": [], "issues": [], "strengths": [], "summary": "",
    }, ensure_ascii=False)


FINAL_OK = json.dumps({"verdict": "APPROVE", "plot_preserved": True, "safety_ok": True}, ensure_ascii=False)
FINAL_BAD = json.dumps({"verdict": "REVISE", "plot_preserved": False, "safety_ok": True,
                        "issues": [{"quote": "", "problem": "p", "fix": "f"}]}, ensure_ascii=False)


def run(author, editor, storyteller, data=SAMPLE):
    # Test logs go to the system temp folder (never into the project's logs/), console kept quiet.
    setup_logging(Path(tempfile.gettempdir()) / "story_unittest_logs", "unittest", False)
    for h in logging.getLogger("story").handlers:
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
            h.setLevel(logging.ERROR)
    req = normalize_input(json.loads(json.dumps(data)))
    agents = (create_author(ReplayChatCompletionClient(author)),
              create_editor(ReplayChatCompletionClient(editor)),
              create_storyteller(ReplayChatCompletionClient(storyteller)))
    return asyncio.run(run_pipeline(agents, req, Transcript(req.story_id, "test"), 2, 1))


class TestChecks(unittest.TestCase):
    def test_persian_word_count_with_half_space(self):
        self.assertEqual(count_words("بچه‌ها به مدرسه می‌روند ."), 4)

    def test_latin_words_fail(self):
        req = normalize_input(SAMPLE)
        c = run_checks(story_of(450, "آراد با excitement گفت."), req)
        self.assertIn("excitement", c.latin_words)
        self.assertFalse(c.passed)

    def test_length_range_and_name(self):
        req = normalize_input(SAMPLE)
        self.assertFalse(run_checks(story_of(100), req).length_ok)
        self.assertTrue(run_checks(story_of(450), req).length_ok)
        self.assertEqual(run_checks("یک داستان بدون نام کودک " * 80, req).name_count, 0)

    def test_avoid_terms_detected(self):
        req = normalize_input(SAMPLE)
        self.assertIn("مرگ", run_checks(story_of(450, "از مرگ حرفی نزد."), req).avoid_hits)

    def test_locked_names_and_adult(self):
        req = normalize_input(SAMPLE)  # age 7 → adult required
        s = story_of(450)
        self.assertEqual(run_checks(s, req, ["آراد", "دینو"]).missing_names, ["دینو"])
        self.assertIsNone(run_checks(s, req, adult="مامان").adult_problem)
        self.assertIsNotNone(run_checks(s, req, adult="none").adult_problem)
        self.assertIsNotNone(run_checks(s, req, adult="کاپیتان").adult_problem)


class TestInput(unittest.TestCase):
    def test_length_formats(self):
        for value, target in [(450, 450), ("400-500", 450), ("۲۰۰ تا ۲۵۰ کلمه", 225)]:
            d = json.loads(json.dumps(SAMPLE))
            d["story_request"]["target_word_count"] = value
            self.assertEqual(normalize_input(d).target_words, target)

    def test_privacy_fields_dropped(self):
        d = json.loads(json.dumps(SAMPLE))
        d["child"].update({"last_name": "x", "school": "y", "address": "z"})
        req = normalize_input(d)
        self.assertEqual(set(req.dropped_fields), {"last_name", "school", "address"})
        self.assertNotIn("school", req.brief())

    def test_age_as_text_and_age_range(self):
        d = json.loads(json.dumps(SAMPLE))
        d["child"]["age"] = "۷"
        self.assertEqual(normalize_input(d).age_range, "6-8")


class TestParsing(unittest.TestCase):
    def test_story_tags_and_title_line_removed(self):
        p = parse_story_output("<title>ماجرا</title><story>عنوان: ماجرا\n\nمتن داستان.</story>")
        self.assertEqual(p["story"], "متن داستان.")

    def test_json_in_fences(self):
        self.assertEqual(parse_json('```json\n{"verdict": "APPROVE",}\n```')["verdict"], "APPROVE")

    def test_plan_fields(self):
        self.assertEqual(parse_plan("GOAL: x\nADULT: مامان")["ADULT"], "مامان")

    def test_quote_matching_tolerates_spacing(self):
        self.assertTrue(quote_in_text("بچه ها به مدرسه میروند و بازی می‌کنند", "بچه‌ها به مدرسه می‌روند و بازی می‌کنند."))
        self.assertFalse(quote_in_text("جمله‌ای که اصلاً در متن نیامده است", "متن دیگری اینجاست با کلمات متفاوت."))


class TestEditorLogic(unittest.TestCase):
    def test_weighted_score_uses_rubric_weights(self):
        r = {"scores": {k: 10 for k in CRITERIA}}
        self.assertEqual(weighted_score(r), 10.0)
        self.assertEqual(weighted_score(None), 0.0)

    def test_invented_evidence_fails_checklist(self):
        r = json.loads(review("APPROVE", evidence="آراد با دانش دایناسورها مسیر را پیدا کرد"))
        self.assertEqual(len(checklist_failures(r, story_of(450), age=7)), 1)

    def test_real_evidence_passes_checklist(self):
        self.assertEqual(checklist_failures(json.loads(review("APPROVE")), story_of(450), age=7), [])


class TestWorkflow(unittest.TestCase):
    def test_approved_first_time(self):
        res = run([author_reply(story_of(450))], [review("APPROVE"), FINAL_OK],
                  [f"<title>t</title><story>{story_of(450)}</story>"])
        self.assertEqual(res["summary"]["selected_draft"], 0)
        self.assertEqual(res["summary"]["final_source"], "storyteller")
        self.assertEqual(set(res["output"]), {"story_id", "title", "story", "moral", "age_range"})

    def test_checklist_blocks_llm_approval(self):
        res = run([author_reply(story_of(450))] * 2,
                  [review("APPROVE", child_ok=False), review("APPROVE"), FINAL_OK],
                  [f"<title>t</title><story>{story_of(450)}</story>"])
        self.assertEqual(len(res["summary"]["drafts"]), 2)
        self.assertTrue(res["summary"]["drafts"][1]["approved"])

    def test_revise_without_any_issue_counts_as_approval(self):
        res = run([author_reply(story_of(450))], [review("REVISE", 9), FINAL_OK],
                  [f"<title>t</title><story>{story_of(450)}</story>"])
        self.assertEqual(len(res["summary"]["drafts"]), 1)
        self.assertTrue(res["summary"]["drafts"][0]["approved"])

    def test_max_two_revisions_then_best_draft(self):
        res = run([author_reply(story_of(450))] * 3,
                  [review("REVISE", 6), review("REVISE", 7), review("REVISE", 6), FINAL_OK],
                  [f"<title>t</title><story>{story_of(450)}</story>"])
        self.assertEqual(len(res["summary"]["drafts"]), 3)  # 1 draft + 2 revisions, never more
        self.assertEqual(res["summary"]["selected_draft"], 1)  # highest weighted score
        self.assertTrue(res["output"]["story"])  # output is always produced

    def test_storyteller_rejected_falls_back_to_draft(self):
        draft = story_of(450)
        res = run([author_reply(draft)], [review("APPROVE"), FINAL_BAD, FINAL_BAD],
                  ["<title>t</title><story>یک خط کوتاه</story>"] * 2)
        self.assertEqual(res["summary"]["final_source"], "draft")
        self.assertEqual(res["output"]["story"], draft)

    def test_storyteller_renaming_character_falls_back(self):
        draft = story_of(450)
        renamed = draft.replace("رابو", "روبی")
        res = run([author_reply(draft)], [review("APPROVE"), FINAL_OK, FINAL_OK],
                  [f"<title>t</title><story>{renamed}</story>"] * 2)
        self.assertEqual(res["output"]["story"], draft)


if __name__ == "__main__":
    unittest.main()
