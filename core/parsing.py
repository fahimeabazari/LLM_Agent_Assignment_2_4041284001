"""Robust parsing of agent outputs (tagged story text and JSON reviews)."""

from __future__ import annotations

import json
import re
from typing import Any


def extract_tag(text: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>\s*(.*?)\s*</{tag}>", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    # Tolerate a missing closing tag (e.g. output cut off) for the last block.
    m = re.search(rf"<{tag}>\s*(.*)$", text, re.S | re.I)
    return m.group(1).strip() if m else None


def clean_story(story: str) -> str:
    story = story.strip().strip("`").strip()
    story = re.sub(r"\r\n?", "\n", story)
    story = re.sub(r"[ \t]+\n", "\n", story)
    story = re.sub(r"\n{3,}", "\n\n", story)
    return story.strip()


def _strip_title_line(story: str, title: str | None) -> str:
    """Remove a heading/title line the model may repeat at the top of the story."""
    lines = story.split("\n")
    if lines:
        first = lines[0].strip().lstrip("#").strip().strip("*").strip()
        if first.startswith(("عنوان:", "عنوان :")) or (title and first.strip("«»\"' ") == title):
            story = "\n".join(lines[1:])
    return story.strip()


def parse_story_output(text: str) -> dict:
    title = (extract_tag(text, "title") or "").strip("«»\"' ") or None
    story = clean_story(extract_tag(text, "story") or "")
    chars = extract_tag(text, "characters") or ""
    return {
        "plan": extract_tag(text, "plan"),
        "title": title,
        "moral": extract_tag(text, "moral"),
        "characters": [c.strip(" «»\"'.") for c in re.split(r"[،,؛;\n]", chars) if c.strip(" «»\"'.")],
        "story": _strip_title_line(story, title) or None,
    }


def parse_plan(plan: str | None) -> dict[str, str]:
    """Parse 'KEY: value' lines of the Author's structured plan."""
    out: dict[str, str] = {}
    for line in (plan or "").splitlines():
        m = re.match(r"\s*[-*]?\s*([A-Z_]{3,})\s*[:：]\s*(.*)", line)
        if m:
            out[m.group(1).upper()] = m.group(2).strip()
    return out


_NORM_DROP = re.compile(r"[\s\u200c\u200f\u200e«»\"'“”.,،؛;:!?؟…\-–—()\[\]]+")


def normalize_fa(text: str) -> str:
    text = (text or "").replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه").replace("ة", "ه")
    return _NORM_DROP.sub("", text)


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote (ignoring spacing/punctuation/half-spaces) appears in text,
    or if at least 80% of its words appear in the text (tolerates tiny copy differences)."""
    q = normalize_fa(quote)
    if len(q) < 6:
        return False
    if q in normalize_fa(text):
        return True
    words = [w for w in re.split(r"[\s\u200c]+", quote) if len(normalize_fa(w)) >= 2]
    if len(words) < 4:
        return False
    tw = {normalize_fa(w) for w in re.split(r"[\s\u200c]+", text)}
    hit = sum(1 for w in words if normalize_fa(w) in tw)
    return hit / len(words) >= 0.8


def parse_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    candidates = []
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        candidates.append(fence.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for c in candidates:
        for attempt in (c, re.sub(r",\s*([}\]])", r"\1", c)):  # also try without trailing commas
            try:
                obj = json.loads(attempt)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return None
