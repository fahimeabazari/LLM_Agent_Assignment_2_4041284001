"""Offline mock model clients (AutoGen ReplayChatCompletionClient) for testing the workflow
without an API key. Usage: python main.py --input x.json --output y.json --mock"""

from __future__ import annotations

import json

from autogen_ext.models.replay import ReplayChatCompletionClient

from core.request import StoryRequest


def _story(req: StoryRequest, words: int, variant: str) -> str:
    sent = f"{req.first_name} با مامان و دوستش در {req.setting or 'جایی زیبا'} قدم زد و {variant} را دید."
    n = max(1, words // len(sent.split()))
    paras = [" ".join([sent] * 4) for _ in range(max(1, n // 4))]
    return "\n\n".join(paras)


def mock_clients(req: StoryRequest):
    t = req.target_words
    author = [
        f"<plan>GOAL: g\nADULT: مامان</plan><title>ماجرای {req.first_name}</title><moral>با هم بودن خوب است.</moral><characters>{req.first_name}، رابو</characters>"
        f"<story>{_story(req, int(req.min_words * 0.7), 'یک ستاره')}</story>",
        f"<plan>GOAL: g\nADULT: مامان</plan><title>ماجرای {req.first_name}</title><moral>کمک خواستن خوب است.</moral><characters>{req.first_name}، رابو</characters>"
        f"<story>{_story(req, t, 'یک ستارهٔ کوچک')}</story>",
    ]
    review_revise = {
        "verdict": "REVISE",
        "checklist": {"child_drives_solution": {"pass": False, "evidence": "کودک خودش مسئله را حل نمی‌کند"}},
        "scores": {"personalization": 6, "requirements": 5, "coherence": 7, "age_fit": 8, "safety": 10,
                   "creativity": 6, "persian_quality": 7},
        "critical_issues": ["عنصر الزامی به‌شکل معنادار نیامده است."],
        "issues": [{"category": "personalization", "quote": "", "problem": "علاقه‌ها فقط نام برده شده‌اند.",
                    "fix": "بگذار علاقهٔ کودک در حل مسئله نقش داشته باشد."}],
        "strengths": ["لحن گرم"], "summary": "پیش‌نویس به اصلاح نیاز دارد.",
    }
    review_ok = {
        "verdict": "APPROVE",
        "checklist": {"child_drives_solution": {"pass": True, "evidence": f"{req.first_name} با مامان و دوستش در {req.setting or 'جایی زیبا'} قدم زد"}},
        "scores": {k: 9 for k in review_revise["scores"]},
        "critical_issues": [], "issues": [], "strengths": ["شخصی‌سازی خوب"], "summary": "تأیید شد.",
    }
    final_ok = {"verdict": "APPROVE", "plot_preserved": True, "safety_ok": True, "constraints_ok": True,
                "read_aloud_quality": 9, "issues": [], "summary": "نسخهٔ قصه‌گو وفادار و گرم است."}
    editor = [json.dumps(review_revise, ensure_ascii=False), json.dumps(review_ok, ensure_ascii=False),
              json.dumps(final_ok, ensure_ascii=False), json.dumps(final_ok, ensure_ascii=False)]
    storyteller = [
        f"<title>ماجرای شیرین {req.first_name}</title><story>یکی بود، یکی نبود.\n\n{_story(req, t, 'یک ستارهٔ درخشان')}</story>",
        f"<title>ماجرای شیرین {req.first_name}</title><story>{_story(req, t, 'یک ستارهٔ درخشان')}</story>",
    ]
    return (ReplayChatCompletionClient(author), ReplayChatCompletionClient(editor),
            ReplayChatCompletionClient(storyteller))
