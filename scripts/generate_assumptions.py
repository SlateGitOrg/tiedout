"""Regenerate assumptions/base.yaml from the seeded driver model."""

from __future__ import annotations

import sys
from pathlib import Path

from tiedout.history import DEFAULT_SEED, dump_assumptions, generate_assumptions


def main(argv: list[str]) -> None:
    seed = int(argv[1]) if len(argv) > 1 else DEFAULT_SEED
    target = Path(__file__).resolve().parents[1] / "assumptions" / "base.yaml"
    target.write_text(dump_assumptions(generate_assumptions(seed)), encoding="utf-8")
    print(f"wrote {target.name} (seed {seed})")


if __name__ == "__main__":
    main(sys.argv)
