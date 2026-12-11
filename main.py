"""Personalized children's story generator — a 3-agent AutoGen system (Author, Editor, Storyteller).

Usage:
    python main.py --input input.json --output output.json [--debug] [--mock]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import warnings
from pathlib import Path

# AvalAI returns dated model names (e.g. gpt-4o-mini-2024-07-18); AutoGen's harmless mismatch warning is hidden.
warnings.filterwarnings("ignore", message="Resolved model mismatch")

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from agents.author import create_author  # noqa: E402
from agents.editor import create_editor  # noqa: E402
from agents.storyteller import create_storyteller  # noqa: E402
from core.config import Settings, make_model_client  # noqa: E402
from core.orchestrator import run_pipeline  # noqa: E402
from core.request import normalize_input  # noqa: E402
from core.transcript import Transcript, log, setup_logging  # noqa: E402


async def generate(input_path: Path, output_path: Path, log_dir: Path, debug: bool, mock: bool) -> dict:
    data = json.loads(input_path.read_text(encoding="utf-8-sig"))
    story_id = str(data.get("story_id") or input_path.stem)
    log_path, json_path = setup_logging(log_dir, story_id, debug)
    req = normalize_input(data)

    settings = Settings.from_env()
    model_name = "mock-replay" if mock else settings.model
    transcript = Transcript(req.story_id, model_name)
    log.info("Model: %s | base_url: %s | max revisions: %d", model_name, settings.base_url, settings.max_revisions)

    if mock:
        from core.mock import mock_clients
        clients = mock_clients(req)
    else:
        clients = (
            make_model_client(settings, settings.author_temperature),
            make_model_client(settings, settings.editor_temperature),
            make_model_client(settings, settings.storyteller_temperature),
        )
    agents = (create_author(clients[0]), create_editor(clients[1]), create_storyteller(clients[2]))

    try:
        result = await run_pipeline(agents, req, transcript, settings.max_revisions,
                                    settings.max_storyteller_revisions)
    finally:
        for c in clients:
            try:
                await c.close()
            except Exception:
                pass

    output = result["output"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    transcript.save(json_path, input=data, brief=req.brief(), summary=result["summary"], output=output,
                    privacy_dropped_fields=req.dropped_fields)
    log.info("Done. Output: %s | Log: %s | Transcript: %s", output_path, log_path, json_path)
    return output


def main() -> int:
    p = argparse.ArgumentParser(description="Multi-agent personalized children's story generator (AutoGen + AvalAI)")
    p.add_argument("--input", required=True, help="path to input JSON")
    p.add_argument("--output", required=True, help="path to output JSON")
    p.add_argument("--log-dir", default=str(PROJECT_ROOT / "logs"), help="directory for logs (default: ./logs)")
    p.add_argument("--debug", action="store_true", help="print the full agent conversation to the console")
    p.add_argument("--mock", action="store_true", help="offline test with replayed responses (no API key needed)")
    args = p.parse_args()

    try:
        asyncio.run(generate(Path(args.input), Path(args.output), Path(args.log_dir), args.debug, args.mock))
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
