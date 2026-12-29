#!/usr/bin/env python3
"""Render every named scenario to a deterministic SVG in ``docs/images/``.

These are the screenshots embedded in the README. They are generated, never
edited by hand: CI runs this on every change to the renderer or the
scenarios and commits the result back (see
``.github/workflows/screenshots.yml``), so the pictures in the documentation
cannot drift from what the cluster actually draws.

    tools/screenshots.py [output-dir]

Filenames are the scenario names, stable across runs, so the Markdown
references never need updating and a re-render shows up as a content diff
rather than a rename. SVG rather than PNG because that is what the renderer
produces: it is text, it diffs, and a committed SVG cannot disagree with a
browser screenshot of the same state. The state each scenario starts from
matches ``ntorq.cli render`` defaults (the rider's odometer, half a tank,
the clock in the reference photograph), so a screenshot here and
``python3 -m ntorq.cli render --scenario <name>`` are the same bytes.
"""

from __future__ import annotations

import pathlib
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from ntorq import display  # noqa: E402
from ntorq.cluster import FUEL_HALF_L, ClusterState  # noqa: E402
from ntorq.scenarios import SCENARIOS  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "images"


def render_scenario(name: str) -> str:
    state = ClusterState(
        name="TVSBT0000001",
        odometer_tenths=165_930,
        fuel_litres=FUEL_HALF_L,
        now=12 * 3600 + 22 * 60,  # the clock in the rider's photograph
    )
    SCENARIOS[name](state)
    return display.render_svg(state)


def main(argv: list[str]) -> int:
    out_dir = pathlib.Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    written: set[str] = set()
    for name in SCENARIOS:
        svg = render_scenario(name)
        if not svg.strip():
            print(f"{name}: renderer produced an empty SVG", file=sys.stderr)
            return 1
        # Well-formed or it does not get committed: a malformed SVG renders
        # as a broken image in the README and nowhere else complains.
        ET.fromstring(svg)
        path = out_dir / f"{name}.svg"
        path.write_text(svg, encoding="utf-8")
        written.add(path.name)
        print(f"{path}  ({len(svg)} bytes)")

    # The directory is generated output. A scenario that was renamed or
    # removed must not leave an orphaned screenshot behind for the README
    # to keep pointing at.
    for stale in sorted(out_dir.glob("*.svg")):
        if stale.name not in written:
            stale.unlink()
            print(f"{stale}  (removed: no such scenario)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
