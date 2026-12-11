"""Shared helpers for the three AutoGen agents."""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Any

from autogen_agentchat.agents import AssistantAgent

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
log = logging.getLogger("story")


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


async def ask(agent: AssistantAgent, task: str, step: str, transcript: Any, attempts: int = 2) -> str:
    """Send one message to an agent (via AgentChat `run`) and return its text reply.

    The agent keeps its own conversation history, so the Author remembers its
    previous draft and the Editor remembers its previous review.
    """
    last_err: Exception | None = None
    for i in range(attempts):
        t0 = time.time()
        try:
            result = await agent.run(task=task)
            reply = result.messages[-1]
            text = reply.content if isinstance(reply.content, str) else str(reply.content)
            usage = getattr(reply, "models_usage", None)
            transcript.record(
                step=step,
                agent=agent.name,
                prompt=task,
                response=text,
                seconds=round(time.time() - t0, 2),
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
            )
            return text
        except Exception as e:  # network / API errors
            last_err = e
            log.warning("%s call failed (%s/%s): %s", agent.name, i + 1, attempts, e)
            await asyncio.sleep(3 * (i + 1))
    raise RuntimeError(f"{agent.name} failed after {attempts} attempts: {last_err}")
