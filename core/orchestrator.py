"""Explicit coordinator for the three-agent workflow.

    Author draft ─► Editor review ─┬─ APPROVE ───────────────┐
         ▲                         └─ REVISE (≤ 2 rounds) ─┐ │
         └──────── feedback (Editor JSON + code checks) ◄──┘ │
                                                             ▼
                      best/approved draft ─► Storyteller ─► Editor final check
                                                  ▲               │ REVISE (≤ 1)
                                                  └───────────────┘
                                         final story ─► output.json
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from agents import author as author_mod
from agents import editor as editor_mod
from agents import storyteller as storyteller_mod
from agents.base import ask
from core.checks import CheckResult, run_checks
from core.parsing import parse_json, parse_plan, parse_story_output
from core.request import StoryRequest
from core.transcript import Transcript

log = logging.getLogger("story")


@dataclass
class Draft:
    round_no: int
    title: str
    moral: str
    story: str
    plan: str | None
    checks: CheckResult
    review: dict[str, Any] | None = None
    score: float = 0.0
    approved: bool = False
    critical: list[str] = field(default_factory=list)
    checklist_fails: list[str] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)

    @property
    def locked_names(self) -> list[str]:
        """Character names that the Storyteller must keep exactly (only those really in the text)."""
        names = [n for n in self.characters if 1 < len(n) <= 20 and n in self.story]
        return list(dict.fromkeys(names))


class StoryPipeline:
    def __init__(self, author, editor, storyteller, req: StoryRequest, transcript: Transcript,
                 max_revisions: int = 2, max_storyteller_revisions: int = 1):
        self.author, self.editor, self.storyteller = author, editor, storyteller
        self.req = req
        self.t = transcript
        self.max_revisions = max_revisions
        self.max_st_revisions = max_storyteller_revisions
        self.brief = req.brief()

    # ------------------------------------------------------------------ Author
    async def _author_step(self, task: str, step: str, round_no: int, prev: Draft | None) -> Draft:
        raw = await ask(self.author, task, step, self.t)
        parsed = parse_story_output(raw)
        if not parsed["story"]:
            raw = await ask(self.author, author_mod.FORMAT_RETRY, f"{step}-format-retry", self.t)
            parsed = parse_story_output(raw)
            if not parsed["story"] and "<" not in raw:
                parsed["story"] = raw.strip()  # last resort: treat whole reply as story
        title = parsed["title"] or (prev.title if prev else f"ماجرای {self.req.first_name}")
        moral = parsed["moral"] or (prev.moral if prev else (self.req.moral or self.req.theme or ""))
        story = parsed["story"] or ""
        adult = parse_plan(parsed["plan"]).get("ADULT")
        checks = run_checks(story, self.req, adult=adult)
        log.info("Author draft #%d: %d words, name×%d, checks %s",
                 round_no, checks.word_count, checks.name_count, "passed" if checks.passed else "FAILED")
        return Draft(round_no, title, moral, story, parsed["plan"], checks, characters=parsed.get("characters") or [])

    # ------------------------------------------------------------------ Editor
    async def _review(self, d: Draft, prev: Draft | None = None) -> None:
        previous = editor_mod.issues_summary(prev.review, prev.checks.failures_fa()) if prev else None
        task = editor_mod.review_task(self.brief, d.round_no, d.title, d.moral, d.story, d.checks.report(), previous)
        step = f"review-{d.round_no}"
        raw = await ask(self.editor, task, step, self.t)
        review = parse_json(raw)
        if review is None:
            raw = await ask(self.editor, editor_mod.JSON_RETRY, f"{step}-json-retry", self.t)
            review = parse_json(raw)
        d.review = review
        d.score = editor_mod.weighted_score(review)
        d.checklist_fails = editor_mod.checklist_failures(review, d.story, self.req.age)
        d.critical = (d.checks.failures_fa() + d.checklist_fails
                      + list((review or {}).get("critical_issues") or []))
        verdict = str((review or {}).get("verdict", "REVISE")).upper()
        # Inconsistent verdict: "REVISE" with no issue at all, every checklist item proven,
        # and every score >= 8 gives the Author nothing to fix — treat it as approval.
        scores = [v for v in ((review or {}).get("scores") or {}).values() if isinstance(v, (int, float))]
        if (verdict == "REVISE" and review and not d.critical and not (review.get("issues") or [])
                and d.checks.passed and len(scores) >= 5 and min(scores) >= 8):
            verdict = "APPROVE"
            self.t.decision(f"Editor said REVISE for draft #{d.round_no} but listed no issue (all scores >= 8, "
                            "checklist proven); treated as APPROVE")
        # The coordinator, not only the LLM, decides: approval also requires passing code checks.
        d.approved = verdict == "APPROVE" and not d.critical and d.checks.passed
        log.info("Editor review #%d: verdict=%s, weighted score=%.2f, checklist fails=%d, critical=%d → %s",
                 d.round_no, verdict, d.score, len(d.checklist_fails), len(d.critical),
                 "APPROVED" if d.approved else "needs revision")
        self._last_raw_review = raw

    # ------------------------------------------------------------------ Writing loop
    async def write_and_edit(self) -> tuple[Draft, list[Draft]]:
        drafts: list[Draft] = []
        d = await self._author_step(author_mod.draft_task(self.brief, self.req.target_words, self.req.min_words, self.req.max_words), "draft-0", 0, None)
        await self._review(d)
        drafts.append(d)

        rnd = 0
        while not d.approved and rnd < self.max_revisions:
            rnd += 1
            prev = d
            feedback = editor_mod.feedback_for_author(d.review, d.checks.failures_fa() + d.checklist_fails,
                                                      self._last_raw_review)
            self.t.decision(f"Revision round {rnd}/{self.max_revisions} requested", score=d.score)
            d = await self._author_step(author_mod.revision_task(rnd, self.max_revisions, feedback, d.checks.word_count,
                                                                 self.req.min_words, self.req.max_words),
                                        f"revision-{rnd}", rnd, d)
            await self._review(d, prev)
            drafts.append(d)

        if d.approved:
            best = d
            self.t.decision(f"Draft #{best.round_no} approved by Editor", score=best.score)
        else:
            # Revision limit reached: pick the best available version.
            best = max(drafts, key=lambda x: (x.checks.passed, -len(x.checklist_fails), not x.critical, x.score, x.round_no))
            self.t.decision(
                f"Revision limit reached without approval; selected best draft #{best.round_no}",
                scores=[(x.round_no, x.score, x.checks.passed) for x in drafts],
            )
        return best, drafts

    # ------------------------------------------------------------------ Storyteller
    async def narrate(self, best: Draft) -> tuple[str, str, dict[str, Any]]:
        locked = list(dict.fromkeys([self.req.first_name, *best.locked_names]))
        task = storyteller_mod.tell_task(self.brief, best.title, best.story, best.checks.word_count,
                                         self.req.min_words, self.req.max_words, locked)
        log.info("Locked character names for Storyteller: %s", "، ".join(locked))
        info: dict[str, Any] = {"storyteller_attempts": 0, "used": "draft"}
        title, story = best.title, best.story

        for attempt in range(self.max_st_revisions + 1):
            step = "storyteller" if attempt == 0 else f"storyteller-revision-{attempt}"
            raw = await ask(self.storyteller, task, step, self.t)
            parsed = parse_story_output(raw)
            if not parsed["story"]:
                raw = await ask(self.storyteller, storyteller_mod.FORMAT_RETRY, f"{step}-format-retry", self.t)
                parsed = parse_story_output(raw)
            info["storyteller_attempts"] += 1
            told = parsed["story"] or ""
            told_title = parsed["title"] or best.title
            checks = run_checks(told, self.req, locked)
            log.info("Storyteller version: %d words, checks %s", checks.word_count,
                     "passed" if checks.passed else "FAILED")

            fc_raw = await ask(self.editor, editor_mod.final_check_task(self.brief, best.story, told, checks.report()),
                               f"final-check-{attempt}", self.t)
            fc = parse_json(fc_raw) or {}
            verdict = str(fc.get("verdict", "REVISE")).upper()
            plot_ok = fc.get("plot_preserved", False) is True
            safe_ok = fc.get("safety_ok", False) is True
            info["final_check"] = fc
            log.info("Editor final check: verdict=%s plot_preserved=%s safety_ok=%s read_aloud=%s",
                     verdict, plot_ok, safe_ok, fc.get("read_aloud_quality"))

            if checks.passed and verdict == "APPROVE":
                self.t.decision("Storyteller version approved in final check")
                info["used"] = "storyteller"
                return told_title, told, info

            if attempt < self.max_st_revisions:
                fb = [*checks.failures_fa()]
                for it in fc.get("issues") or []:
                    if isinstance(it, dict):
                        fb.append(f"«{it.get('quote', '')}» — {it.get('problem', '')} → {it.get('fix', '')}")
                    else:
                        fb.append(str(it))
                if not fb:
                    fb.append(fc.get("summary") or "Keep the approved plot exactly and respect the length range.")
                self.t.decision("Storyteller version sent back for one revision")
                task = storyteller_mod.revision_task("\n".join(f"- {x}" for x in fb))
            elif checks.passed and plot_ok and safe_ok:
                # Only stylistic remarks left: the read-aloud version is still safe and faithful.
                self.t.decision("Storyteller version accepted (plot & safety OK, only minor remarks)")
                info["used"] = "storyteller"
                return told_title, told, info

        self.t.decision("Storyteller version rejected; falling back to the approved draft (safe choice)")
        return title, story, info


async def run_pipeline(agents: tuple, req: StoryRequest, transcript: Transcript,
                       max_revisions: int, max_storyteller_revisions: int) -> dict[str, Any]:
    author, editor, storyteller = agents
    pipe = StoryPipeline(author, editor, storyteller, req, transcript, max_revisions, max_storyteller_revisions)
    log.info("Brief prepared for story_id=%s (child=%s, age=%d, target=%d words)",
             req.story_id, req.first_name, req.age, req.target_words)
    log.debug("\n%s", pipe.brief)

    best, drafts = await pipe.write_and_edit()
    title, story, st_info = await pipe.narrate(best)

    output = {
        "story_id": req.story_id,
        "title": title,
        "story": story,
        "moral": best.moral or req.moral or "",
        "age_range": req.age_range,
    }
    summary = {
        "drafts": [
            {"round": d.round_no, "words": d.checks.word_count, "checks_passed": d.checks.passed,
             "weighted_score": d.score, "approved": d.approved, "checklist": (d.review or {}).get("checklist"),
             "previous_issues": (d.review or {}).get("previous_issues"), "verdict": (d.review or {}).get("verdict"),
             "scores": (d.review or {}).get("scores")}
            for d in drafts
        ],
        "selected_draft": best.round_no,
        "final_source": st_info.get("used"),
        "final_word_count": run_checks(story, req).word_count,
        "storyteller": st_info,
    }
    return {"output": output, "summary": summary}
