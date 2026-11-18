#!/usr/bin/env python3
"""Run Apply Transform on every sample case in every document kind, render
before and after with Inkscape and print the pixel differences.

    python3 dev/compare.py [OUTDIR] [CASE ...]

Before/after SVGs and PNGs stay in OUTDIR (default ./compare-out) so they can
be looked at. Needs inkex on PYTHONPATH (/usr/share/inkscape/extensions).
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "tests"))

import pixeldiff
import samples


def main():
    args = sys.argv[1:]
    out = args.pop(0) if args else "compare-out"
    cases = args or list(samples.CASES)
    os.makedirs(out, exist_ok=True)
    pairs = []
    for case in cases:
        for kind in samples.KINDS:
            base = os.path.join(out, f"{case}-{kind}")
            with open(base + "-before.svg", "w") as f:
                f.write(samples.make(case, kind))
            res = subprocess.run(
                [sys.executable, os.path.join(REPO, "applytransform.py"), base + "-before.svg"],
                capture_output=True,
                text=True,
            )
            with open(base + "-after.svg", "w") as f:
                f.write(res.stdout)
            msg = res.stderr.strip().replace("\n", " | ")
            pairs.append((case, kind, base, res.returncode, msg))
    svgs = [p for _, _, b, rc, _ in pairs if rc == 0 for p in (b + "-before.svg", b + "-after.svg")]
    pixeldiff.render(svgs)
    for case, kind, base, rc, msg in pairs:
        if rc:
            print(f"{case:24} {kind:7} CRASH {msg[-200:]}")
            continue
        bad, mx, ink = pixeldiff.diff(base + "-before.png", base + "-after.png")
        flag = "ok " if bad == 0 else "BAD"
        print(f"{case:24} {kind:7} {flag} differing={bad:7} max={mx:3} ink={ink:7} {msg[:150]}")


if __name__ == "__main__":
    main()
