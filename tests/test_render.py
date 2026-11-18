"""The key check: render every sample before and after Apply Transform with
Inkscape and compare the PNGs pixel by pixel. Skipped without Inkscape.

All files are rendered in one Inkscape call (it takes a list of files), so
the whole matrix costs one Inkscape start.
"""

import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pixeldiff
import samples

from applytransform import ApplyTransform

pytestmark = pytest.mark.skipif(not pixeldiff.have_inkscape(), reason="needs Inkscape")

MATRIX = [(c, k) for c in samples.CASES for k in samples.KINDS]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp("render")
    svgs = []
    for case, kind in MATRIX:
        base = out / f"{case}-{kind}"
        before = base.with_name(base.name + "-before.svg")
        after = base.with_name(base.name + "-after.svg")
        before.write_text(samples.make(case, kind))
        buf = io.BytesIO()
        ApplyTransform().run([str(before)], output=buf)
        after.write_bytes(buf.getvalue())
        svgs += [str(before), str(after)]
    pixeldiff.render(svgs)
    return out


@pytest.mark.parametrize("case,kind", MATRIX)
def test_render_unchanged(rendered, case, kind):
    base = rendered / f"{case}-{kind}"
    bad, worst, ink = pixeldiff.diff(f"{base}-before.png", f"{base}-after.png")
    assert ink > 1000, "nothing was drawn"
    if case in samples.APPROXIMATE:
        pytest.skip("stroke under non-uniform scale is approximate by design")
    assert bad == 0, f"{bad} pixels differ (max {worst})"
