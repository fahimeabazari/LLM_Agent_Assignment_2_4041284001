"""Input normalization, privacy filtering and the shared STORY BRIEF given to all agents."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("story")

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# Fields that must never be used or stored (child privacy).
SENSITIVE_KEYS = {
    "last_name", "lastname", "family_name", "surname", "family", "full_name",
    "address", "home_address", "phone", "phone_number", "mobile", "email",
    "school", "school_name", "photo", "image", "picture", "avatar",
    "national_id", "national_code", "id_number", "birth_date", "birthday", "dob",
    "parent_name", "father_name", "mother_name", "location", "city",
}

CHILD_KEYS = {"first_name", "name", "age", "interests", "favorite_character",
              "favourite_character", "reading_level"}
REQUEST_KEYS = {"theme", "moral", "setting", "target_word_count", "word_count",
                "length", "target_length", "min_words", "max_words",
                "must_include", "avoid", "language"}


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    nums = re.findall(r"\d+", str(value).translate(PERSIAN_DIGITS))
    return int(nums[0]) if nums else None


def _numbers(value: Any) -> list[int]:
    if value is None:
        return []
    if isinstance(value, (int, float)):
        return [int(value)]
    if isinstance(value, (list, tuple)):
        out: list[int] = []
        for v in value:
            out += _numbers(v)
        return out
    return [int(n) for n in re.findall(r"\d+", str(value).translate(PERSIAN_DIGITS))]


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    parts = re.split(r"[،,;؛\n]", str(value))
    return [p.strip() for p in parts if p.strip()]


def age_profile(age: int) -> tuple[str, list[str]]:
    if age <= 5:
        return "3-5 (preschool)", [
            "Very short sentences, mostly 5–8 words; one idea per sentence.",
            "Only concrete, everyday words a preschooler hears at home; no abstract or bookish words.",
            "One simple problem; at most 3 named characters; a straight, linear timeline.",
            "Gentle repetition, a small refrain and sound words are welcome.",
            "Only very soft tension; the world always feels safe and cosy.",
        ]
    if age <= 8:
        return "6-8 (early primary)", [
            "Short, clear sentences, mostly up to 12 words; vary length a little.",
            "Familiar vocabulary; at most 1–2 new words whose meaning is clear from context.",
            "A clear problem, one or two attempts, then a satisfying solution.",
            "Lively dialogue; light humour; mild suspense is fine if resolved quickly.",
        ]
    if age <= 11:
        return "9-11 (upper primary)", [
            "Sentences up to about 18 words, with natural variety.",
            "Richer vocabulary is fine, but avoid heavy formal or Arabic-heavy words.",
            "Room for reasoning, clues, characters' feelings and motives, and humour.",
            "The child should think, observe and reason their way to the solution.",
        ]
    return "12+ (young teen)", [
        "Natural, rich sentences; more complex reasoning and feelings are welcome.",
        "Keep content safe and age-appropriate.",
    ]


def age_range_label(age: int) -> str:
    return f"{max(age - 1, 2)}-{age + 1}"


def default_length(age: int) -> int:
    if age <= 5:
        return 220
    if age <= 8:
        return 420
    return 520


@dataclass
class StoryRequest:
    story_id: str
    first_name: str
    age: int
    interests: list[str]
    favorite_character: str | None
    reading_level: str | None
    theme: str | None
    moral: str | None
    setting: str | None
    must_include: list[str]
    avoid: list[str]
    target_words: int
    min_words: int
    max_words: int
    language: str = "fa"
    extra_child: dict[str, Any] = field(default_factory=dict)
    extra_request: dict[str, Any] = field(default_factory=dict)
    dropped_fields: list[str] = field(default_factory=list)

    @property
    def age_range(self) -> str:
        return age_range_label(self.age)

    def brief(self) -> str:
        """The single source of truth shared by all three agents."""
        group, rules = age_profile(self.age)
        lang = "Persian (Farsi)" if self.language.lower() in {"fa", "farsi", "persian", "فارسی"} else self.language
        lines = [
            "=== STORY BRIEF ===",
            f"Story language: {lang}",
            "",
            "[Child profile]",
            f"- First name (protagonist): {self.first_name}",
            f"- Age: {self.age}  (age group {group})",
            f"- Interests: {'، '.join(self.interests) if self.interests else '—'}",
            f"- Favourite character: {self.favorite_character or '—'}",
            f"- Reading level: {self.reading_level or '—'}",
        ]
        for k, v in self.extra_child.items():
            lines.append(f"- {k}: {v}")
        lines += [
            "",
            "[Story request]",
            f"- Theme: {self.theme or '—'}",
            f"- Moral / value to convey: {self.moral or '(derive a fitting one from the theme)'}",
            f"- Setting: {self.setting or '(choose one that fits the interests)'}",
            "- Must include: " + ("، ".join(self.must_include) if self.must_include else "—"),
            "- Must avoid (never mention, not even negated): "
            + ("، ".join(self.avoid) if self.avoid else "—"),
        ]
        for k, v in self.extra_request.items():
            lines.append(f"- Extra requirement ({k}): {v}")
        lines += [
            "",
            "[Length]",
            f"- Target: about {self.target_words} words; allowed range: {self.min_words}–{self.max_words} words.",
            "",
            f"[Language rules for age group {group}]",
            *[f"- {r}" for r in rules],
            "=== END OF BRIEF ===",
        ]
        return "\n".join(lines)


def normalize_input(data: dict[str, Any]) -> StoryRequest:
    if not isinstance(data, dict):
        raise ValueError("Input JSON must be an object.")
    child = dict(data.get("child") or {})
    req = dict(data.get("story_request") or data.get("request") or {})
    dropped: list[str] = []

    for container in (child, req, data):
        for key in list(container.keys()):
            if key.lower() in SENSITIVE_KEYS:
                dropped.append(key)
                container.pop(key, None)
    if dropped:
        log.warning("Privacy: ignored sensitive input fields: %s", ", ".join(dropped))

    first_name = str(child.get("first_name") or child.get("name") or "").strip()
    if not first_name:
        first_name = "کودک"
        log.warning("No child first_name given; using a neutral placeholder.")

    age = _to_int(child.get("age"))
    if age is None or not 2 <= age <= 16:
        log.warning("Missing/invalid age %r; defaulting to 7.", child.get("age"))
        age = 7

    # ---- length --------------------------------------------------------
    nums: list[int] = []
    if req.get("min_words") or req.get("max_words"):
        nums = _numbers([req.get("min_words"), req.get("max_words")])
    else:
        for key in ("target_word_count", "word_count", "target_length", "length"):
            if req.get(key) is not None:
                nums = _numbers(req[key])
                break
    nums = [n for n in nums if 30 <= n <= 3000]
    if len(nums) >= 2:
        lo, hi = sorted(nums[:2])
        target = round((lo + hi) / 2)
        min_w, max_w = round(lo * 0.95), round(hi * 1.05)
    else:
        target = nums[0] if nums else default_length(age)
        min_w, max_w = round(target * 0.85), round(target * 1.15)

    extra_child = {k: v for k, v in child.items() if k not in CHILD_KEYS and v not in (None, "", [])}
    extra_request = {k: v for k, v in req.items() if k not in REQUEST_KEYS and v not in (None, "", [])}

    return StoryRequest(
        story_id=str(data.get("story_id") or "story"),
        first_name=first_name,
        age=age,
        interests=_as_list(child.get("interests")),
        favorite_character=(child.get("favorite_character") or child.get("favourite_character") or None),
        reading_level=child.get("reading_level") or None,
        theme=req.get("theme") or None,
        moral=req.get("moral") or None,
        setting=req.get("setting") or None,
        must_include=_as_list(req.get("must_include")),
        avoid=_as_list(req.get("avoid")),
        target_words=target,
        min_words=min_w,
        max_words=max_w,
        language=str(req.get("language") or data.get("language") or "fa"),
        extra_child=extra_child,
        extra_request=extra_request,
        dropped_fields=dropped,
    )
