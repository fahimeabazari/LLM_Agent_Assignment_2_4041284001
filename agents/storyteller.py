"""Agent 3 — Storyteller: turns the approved draft into a warm read-aloud narrative
without changing the plot."""

from __future__ import annotations

from autogen_agentchat.agents import AssistantAgent

from .base import load_prompt


def create_storyteller(model_client) -> AssistantAgent:
    return AssistantAgent(
        name="Storyteller",
        model_client=model_client,
        system_message=load_prompt("storyteller"),
        description="Rewrites the approved story for reading aloud, preserving plot and safety.",
    )


def tell_task(brief: str, title: str, story: str, word_count: int, min_w: int, max_w: int,
              locked_names: list[str] | None = None) -> str:
    upper = min(max_w, max(round(word_count * 1.10), min_w))
    names = "، ".join(locked_names) if locked_names else "—"
    return (
        f"{brief}\n\n"
        "Below is the Editor-APPROVED story. Turn it into a warm read-aloud narrative.\n"
        f"The approved draft has {word_count} words. Your version must stay between {min_w} and {upper} words.\n"
        f"LOCKED character names (copy exactly): {names}\n\n"
        f"[Approved title] {title}\n\n[Approved story]\n{story}\n\n"
        "Reply strictly in the <title>/<story> format."
    )


def revision_task(feedback: str) -> str:
    return (
        "The Editor found problems in your read-aloud version:\n"
        f"{feedback}\n\n"
        "Fix exactly these problems, keep the plot of the approved story and your good improvements, "
        "and return the complete text in the <title>/<story> format."
    )


FORMAT_RETRY = "Reply again using exactly: <title>...</title> <story>...</story>"
