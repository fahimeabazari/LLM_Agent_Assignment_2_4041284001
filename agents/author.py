"""Agent 1 — Author: analyses the child's profile, plans and writes/revises the draft."""

from __future__ import annotations

from autogen_agentchat.agents import AssistantAgent

from .base import load_prompt


def create_author(model_client) -> AssistantAgent:
    return AssistantAgent(
        name="Author",
        model_client=model_client,
        system_message=load_prompt("author"),
        description="Writes and revises a personalized Persian children's story draft.",
    )


def draft_task(brief: str, target: int, min_w: int, max_w: int) -> str:
    aim = min(round(target * 1.25), round(max_w * 0.95))  # drafts undershoot, so aim a bit higher
    paragraphs = max(4, round(aim / 45))
    return (
        f"{brief}\n\n"
        "Write the FIRST DRAFT of this story now. Plan carefully so that every requirement, "
        "every must-include element and every interest is used meaningfully.\n"
        f"LENGTH PLAN: about {aim} words (allowed {min_w}–{max_w}). Write about {paragraphs} paragraphs "
        "of roughly 40–50 words each, written as full scenes, not summaries. First drafts are usually far too short; "
        "a draft under the minimum is rejected automatically.\n"
        "Reply strictly in the required <plan>/<title>/<moral>/<characters>/<story> format."
    )


def revision_task(round_no: int, max_rounds: int, feedback: str, words: int, min_w: int, max_w: int) -> str:
    return (
        f"REVISION REQUEST {round_no}/{max_rounds} from the Editor.\n\n"
        f"{feedback}\n\n"
        f"Your previous draft had {words} words; the revised story must have {min_w}–{max_w} words.\n"
        "Rewrite the COMPLETE story so that every critical issue and every listed issue is fixed, "
        "keep the strengths, respect the STORY BRIEF and the allowed word range. "
        "Reply strictly in the required <plan>/<title>/<moral>/<characters>/<story> format."
    )


FORMAT_RETRY = (
    "Your previous reply did not follow the required format. Reply again with the same story "
    "using exactly: <plan>...</plan> <title>...</title> <moral>...</moral> <characters>...</characters> <story>...</story>"
)
