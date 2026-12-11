"""Run every input in examples/inputs/ and save outputs to examples/outputs/.

Usage:
    python run_examples.py            # all examples
    python run_examples.py public_01 public_04
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    wanted = set(sys.argv[1:])
    inputs = sorted((ROOT / "examples" / "inputs").glob("*.json"))
    failed = []
    for inp in inputs:
        if wanted and inp.stem not in wanted:
            continue
        out = ROOT / "examples" / "outputs" / f"{inp.stem}_output.json"
        print(f"\n===== {inp.stem} =====", flush=True)
        rc = subprocess.call([sys.executable, str(ROOT / "main.py"), "--input", str(inp), "--output", str(out)])
        if rc != 0:
            failed.append(inp.stem)
    print("\nFailed:", ", ".join(failed) if failed else "none")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
