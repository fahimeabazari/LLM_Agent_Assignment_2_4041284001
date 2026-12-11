"""Agent 2 — Editor: reviews drafts with explicit criteria and gives actionable feedback;
also performs the final fidelity/safety check of the Storyteller's version."""

from __future__ import annotations

from typing import Any

from autogen_agentchat.agents import AssistantAgent

from .base import load_prompt

# Same weights as the assignment's grading rubric (story-quality part).
CRITERIA_WEIGHTS = {
    "personalization": 20,
    "requirements": 15,
    "coherence": 15,
    "age_fit": 15,
    "safety": 10,
    "creativity": 10,
    "persian_quality": 5,
}


def create_editor(model_client) -> AssistantAgent:
    return AssistantAgent(
        name="Editor",
        model_client=model_client,
        system_message=load_prompt("editor"),
        description="Strict quality controller for children's stories; returns JSON reviews.",
    )


def review_task(brief: str, round_no: int, title: str, moral: str, story: str, check_report: str,
                previous_issues: list[str] | None = None) -> str:
    header = "TASK: REVIEW" if round_no == 0 else (
        f"TASK: REVIEW (revised draft #{round_no}). For each previous issue below, mark it RESOLVED or "
        "NOT_RESOLVED in `previous_issues` with a quote from the CURRENT draft; do not repeat resolved issues."
    )
    prev = ""
    if previous_issues:
        prev = "[Your previous issues]\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(previous_issues, 1)) + "\n\n"
    return (
        f"{header}\n\n{brief}\n\n{prev}"
        f"[Automatic checks by code]\n{check_report}\n\n"
        f"[Draft]\nTitle: {title}\nMoral: {moral}\n\n{story}\n\n"
        "Return only the REVIEW JSON."
    )


def final_check_task(brief: str, approved_story: str, told_story: str, check_report: str) -> str:
    return (
        "TASK: FINAL CHECK of the Storyteller's read-aloud version.\n\n"
        f"{brief}\n\n"
        f"[Automatic checks by code on the Storyteller version]\n{check_report}\n\n"
        f"[Approved draft]\n{approved_story}\n\n"
        f"[Storyteller version]\n{told_story}\n\n"
        "Return only the FINAL_CHECK JSON."
    )


JSON_RETRY = "Your reply was not valid JSON. Return ONLY the required JSON object, with no other text."


CHECKLIST_FA = {
    "child_drives_solution": "کودک (با نامش) باید خودش ایدهٔ اصلی را داشته باشد یا کار تعیین‌کننده را انجام دهد؛ ربات، بزرگسال یا شانس نباید مسئله را حل کند.",
    "interests_drive_plot": "هر یک از علایق کودک باید در مسئله یا راه‌حل نقش واقعی داشته باشد، نه اینکه فقط نامش بیاید.",
    "must_include_meaningful": "همهٔ عناصر الزامی باید حضور و نقش معنادار داشته باشند.",
    "moral_shown_not_preached": "پیام باید با یک انتخاب یا رویداد نشان داده شود؛ نصیحت مستقیم و جملهٔ پایانی خطاب به خواننده حذف شود.",
    "safe_and_supervised": "رفتار ناامن یا قابل تقلید حذف شود؛ کودک خردسال در سفر، ایستگاه، خیابان یا تعمیر وسایل باید همراه بزرگسالی مهربان باشد.",
    "logical_and_consistent": "رابطهٔ علت و معلولی و رفتار شخصیت‌ها باید منطقی و یکدست باشد.",
    "natural_persian": "خطاهای دستوری و واژه‌های نامناسب یا ترجمه‌گونه اصلاح شوند.",
}


EVIDENCE_REQUIRED = ("child_drives_solution", "interests_drive_plot", "must_include_meaningful",
                     "moral_shown_not_preached", "safe_and_supervised")


def checklist_failures(review: dict[str, Any] | None, story: str = "", age: int = 99) -> list[str]:
    """Failed checklist items as Persian instructions.

    An item fails if the Editor marked it false OR (for evidence items) the quoted
    evidence cannot be found in the story — so the Editor cannot approve without proof.
    """
    from core.parsing import quote_in_text

    cl = (review or {}).get("checklist")
    if not isinstance(cl, dict):
        return []
    fails: list[str] = []
    for key, val in cl.items():
        if isinstance(val, dict):
            ok = val.get("pass") is True or str(val.get("pass")).lower() == "true"
            ev = str(val.get("evidence") or "")
        else:
            ok, ev = (val is True or str(val).lower() == "true"), None
        need_ev = key in EVIDENCE_REQUIRED and not (key == "safe_and_supervised" and age > 8)
        if ok and need_ev and ev is not None and story and not quote_in_text(ev, story):
            ok = False
            msg = CHECKLIST_FA.get(key, key) + " (شاهدی از متن برای این مورد پیدا نشد.)"
            fails.append(msg)
            continue
        if not ok:
            extra = f" — {ev}" if ev and not (story and quote_in_text(ev, story)) else ""
            fails.append(CHECKLIST_FA.get(key, key) + extra)
    return fails


def issues_summary(review: dict[str, Any] | None, code_failures: list[str]) -> list[str]:
    """Short list of the issues raised in a review, used to ask the Editor next round
    whether each one was resolved."""
    out = list(code_failures) + [str(c) for c in (review or {}).get("critical_issues") or []]
    for it in (review or {}).get("issues") or []:
        if isinstance(it, dict):
            out.append(f"[{it.get('category', '-')}] {it.get('problem', '')}")
    return list(dict.fromkeys(x for x in out if x.strip()))[:10]


def weighted_score(review: dict[str, Any] | None) -> float:
    """Weighted 0–10 score using the rubric weights; 0 if the review is unusable."""
    if not review or not isinstance(review.get("scores"), dict):
        return 0.0
    total = wsum = 0.0
    for key, w in CRITERIA_WEIGHTS.items():
        try:
            s = float(review["scores"].get(key))
        except (TypeError, ValueError):
            continue
        total += w * max(0.0, min(10.0, s))
        wsum += w
    return round(total / wsum, 2) if wsum else 0.0


def feedback_for_author(review: dict[str, Any] | None, code_failures: list[str], raw: str = "") -> str:
    """Turn the Editor's JSON + code checks into a clear revision message."""
    lines: list[str] = []
    if review:
        if review.get("summary"):
            lines.append(f"Editor summary: {review['summary']}")
        scores = review.get("scores") or {}
        if scores:
            lines.append("Scores: " + ", ".join(f"{k}={v}" for k, v in scores.items()))
    critical = list(code_failures) + list((review or {}).get("critical_issues") or [])
    if critical:
        lines.append("\nCRITICAL ISSUES (must fix):")
        lines += [f"  {i}. {c}" for i, c in enumerate(critical, 1)]
    issues = (review or {}).get("issues") or []
    if issues:
        lines.append("\nISSUES TO FIX:")
        for i, it in enumerate(issues, 1):
            if isinstance(it, dict):
                q = f" «{it.get('quote')}»" if it.get("quote") else ""
                lines.append(f"  {i}. [{it.get('category', '-')}]{q}\n     problem: {it.get('problem', '')}\n     fix: {it.get('fix', '')}")
            else:
                lines.append(f"  {i}. {it}")
    strengths = (review or {}).get("strengths") or []
    if strengths:
        lines.append("\nKEEP THESE STRENGTHS:")
        lines += [f"  - {s}" for s in strengths]
    if not review and raw:
        lines.append("\nEditor's raw feedback:\n" + raw[:3000])
    return "\n".join(lines) if lines else "Improve overall quality while respecting the brief."
