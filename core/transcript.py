"""Logging of the full agent-interaction history (human-readable .log + machine-readable .json)."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("story")


def setup_logging(log_dir: Path, story_id: str, debug: bool) -> tuple[Path, Path]:
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in story_id)
    log_path = log_dir / f"{safe_id}_{stamp}.log"
    json_path = log_dir / f"{safe_id}_{stamp}_transcript.json"

    for h in list(log.handlers):
        h.close()
    log.handlers.clear()
    log.setLevel(logging.DEBUG)
    log.propagate = False

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)  # the log file always contains the full conversation
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S"))
    log.addHandler(fh)

    ch = logging.StreamHandler(sys.stderr)
    ch.setLevel(logging.DEBUG if debug else logging.INFO)
    ch.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    log.addHandler(ch)

    # Keep library noise out of the console unless debugging.
    for name in ("autogen_core", "autogen_agentchat", "httpx", "openai"):
        logging.getLogger(name).setLevel(logging.DEBUG if debug else logging.WARNING)
    return log_path, json_path


class Transcript:
    """Collects every message exchanged between the coordinator and the agents."""

    def __init__(self, story_id: str, model: str):
        self.data: dict[str, Any] = {
            "story_id": story_id,
            "model": model,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "events": [],
            "decisions": [],
        }

    def record(self, step: str, agent: str, prompt: str, response: str, **meta: Any) -> None:
        self.data["events"].append({"step": step, "agent": agent, **meta, "prompt": prompt, "response": response})
        bar = "=" * 70
        log.debug("\n%s\n>>> [%s] %s — message to agent:\n%s\n%s\n<<< [%s] reply (%ss, tokens in/out: %s/%s):\n%s\n%s",
                  bar, step, agent, prompt, "-" * 70, agent, meta.get("seconds"),
                  meta.get("prompt_tokens"), meta.get("completion_tokens"), response, bar)

    def decision(self, text: str, **meta: Any) -> None:
        self.data["decisions"].append({"decision": text, **meta})
        log.info("DECISION: %s", text)

    def save(self, path: Path, **extra: Any) -> None:
        self.data.update(extra)
        self.data["finished_at"] = datetime.now().isoformat(timespec="seconds")
        ev = self.data["events"]
        self.data["usage"] = {
            "calls": len(ev),
            "prompt_tokens": sum(e.get("prompt_tokens") or 0 for e in ev),
            "completion_tokens": sum(e.get("completion_tokens") or 0 for e in ev),
        }
        path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
