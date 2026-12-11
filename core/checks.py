"""Deterministic (code-level) checks that complement the Editor's judgement."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .request import StoryRequest

_WORD_RE = re.compile(r"[\w؀-ۿ]", re.UNICODE)
_LATIN_RE = re.compile(r"[A-Za-z]{2,}")


def count_words(text: str) -> int:
    """Count space-separated tokens that contain a letter/digit.
    ZWNJ (half-space) is not whitespace, so «می‌رود» counts as one word."""
    return sum(1 for tok in text.split() if _WORD_RE.search(tok))


@dataclass
class CheckResult:
    word_count: int
    min_words: int
    max_words: int
    length_ok: bool
    name_count: int
    avoid_hits: list[str] = field(default_factory=list)
    latin_words: list[str] = field(default_factory=list)
    missing_names: list[str] = field(default_factory=list)
    adult_problem: str | None = None
    empty: bool = False

    @property
    def passed(self) -> bool:
        return ((not self.empty) and self.length_ok and self.name_count > 0 and not self.avoid_hits
                and not self.latin_words and not self.missing_names and not self.adult_problem)

    def report(self) -> str:
        """Human/LLM-readable report used inside Editor/Author messages."""
        lines = [
            f"- Word count (measured by code): {self.word_count} "
            f"(allowed {self.min_words}–{self.max_words}) → {'OK' if self.length_ok else 'OUT OF RANGE'}",
            f"- Child's name occurrences: {self.name_count} → {'OK' if self.name_count else 'MISSING'}",
        ]
        if self.avoid_hits:
            lines.append("- Avoid-list terms literally found in text: " + "، ".join(self.avoid_hits) + " → MUST REMOVE")
        else:
            lines.append("- Avoid-list terms literally found: none")
        if self.latin_words:
            lines.append("- Latin-script words found: " + ", ".join(self.latin_words[:10]) + " → MUST REPLACE WITH PERSIAN")
        else:
            lines.append("- Latin-script words: none")
        if self.adult_problem:
            lines.append("- Caring adult for a young child: " + self.adult_problem + " → MUST FIX")
        if self.missing_names:
            lines.append("- Locked character names missing/changed: " + "، ".join(self.missing_names) + " → MUST RESTORE")
        return "\n".join(lines)

    def failures_fa(self) -> list[str]:
        out = []
        if self.empty:
            out.append("متن داستان خالی است یا در قالب خواسته‌شده نیامده است.")
        if not self.length_ok:
            if self.word_count < self.min_words:
                out.append(f"داستان {self.word_count} کلمه است؛ باید بین {self.min_words} تا {self.max_words} کلمه باشد. "
                           f"حدود {self.min_words - self.word_count + 20} کلمه با جزئیات معنادار (نه پرگویی) اضافه کن.")
            else:
                out.append(f"داستان {self.word_count} کلمه است؛ باید بین {self.min_words} تا {self.max_words} کلمه باشد. "
                           f"حدود {self.word_count - self.max_words + 20} کلمه کوتاه‌ترش کن بدون حذف رویدادهای اصلی.")
        if self.name_count == 0:
            out.append("نام کودک در داستان نیامده است؛ کودک باید قهرمان اصلی داستان باشد.")
        if self.avoid_hits:
            out.append("این موارد ممنوع در متن آمده‌اند و باید کاملاً حذف شوند (حتی به‌شکل منفی): " + "، ".join(self.avoid_hits))
        if self.latin_words:
            out.append("کلمات با حروف لاتین در متن آمده‌اند و باید با معادل فارسی جایگزین شوند: " + "، ".join(self.latin_words[:10]))
        if self.missing_names:
            out.append("نام این شخصیت‌ها حذف یا عوض شده است و باید دقیقاً مثل نسخهٔ تأییدشده بیاید: " + "، ".join(self.missing_names))
        if self.adult_problem:
            out.append("کودک خردسال است؛ یک بزرگسال مهربان (مثلاً مامان، بابا، معلم یا خدمهٔ ایستگاه) باید در داستان حضور داشته باشد "
                       "و در بخش ADULT برنامه دقیقاً با همان واژه‌ای که در متن آمده نام برده شود.")
        return out


def _adult_problem(story: str, req: StoryRequest, adult: str | None) -> str | None:
    """Ages <= 8: the Author must name a caring adult (plan field ADULT) who appears in the story."""
    if adult == "__skip__" or req.age > 8:
        return None
    from .parsing import normalize_fa
    a = (adult or "").strip().strip("«»\"' ")
    if not a or a.lower() in {"none", "no", "-", "—", "n/a"}:
        return "no adult named in the plan"
    parts = [p.strip() for p in re.split(r"[،,/]| و ", a) if p.strip()]
    ns = normalize_fa(story)
    if any(normalize_fa(p) and normalize_fa(p) in ns for p in parts):
        return None
    return f"adult «{a}» named in the plan does not appear in the story"


def run_checks(story: str, req: StoryRequest, locked_names: list[str] | None = None,
               adult: str | None = "__skip__") -> CheckResult:
    story = story or ""
    wc = count_words(story)
    name = req.first_name.strip()
    name_count = story.count(name) if name else 0
    avoid_hits = [a for a in req.avoid if len(a) >= 2 and a in story]
    latin = sorted(set(_LATIN_RE.findall(story))) if req.language.lower() in {"fa", "farsi", "persian", "فارسی"} else []
    return CheckResult(
        word_count=wc,
        min_words=req.min_words,
        max_words=req.max_words,
        length_ok=req.min_words <= wc <= req.max_words,
        name_count=name_count,
        avoid_hits=avoid_hits,
        latin_words=latin,
        missing_names=[n for n in (locked_names or []) if n and n not in story],
        adult_problem=_adult_problem(story, req, adult),
        empty=wc == 0,
    )
