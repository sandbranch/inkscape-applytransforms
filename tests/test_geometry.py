"""Geometry checks that need no Inkscape: every drawn object must end up in
the same place, at the same size, with the same stroke, after its transforms
are applied, in mm, px and scaled documents.

Each test here fails on the upstream code (Klowner/inkscape-applytransforms
979f98d) and passes on the inkscape-1.4 branch.
"""

import io
import math
import os
import re
import sys

import inkex
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import samples

from applytransform import ApplyTransform

KINDS = list(samples.KINDS)


def run(svg_text, tmp_path, *args):
    src = tmp_path / "in.svg"
    src.write_text(svg_text)
    out = io.BytesIO()
    ApplyTransform().run([*args, str(src)], output=out)
    return inkex.load_svg(out.getvalue()).getroot()


def load(svg_text):
    return inkex.load_svg(io.BytesIO(svg_text.encode())).getroot()


def drawn_box(elem):
    """Bounding box of an element in document coordinates."""
    if isinstance(elem, inkex.Use):
        target = elem.href
        t = elem.composed_transform()
        if elem.get("x") or elem.get("y"):
            t = t @ inkex.Transform(translate=(float(elem.get("x", 0)), float(elem.get("y", 0))))
        return target.path.transform(t @ target.transform).bounding_box()
    if isinstance(elem, inkex.Image):
        x, y = float(elem.get("x", 0)), float(elem.get("y", 0))
        w, h = float(elem.get("width")), float(elem.get("height"))
        path = inkex.Path(f"M {x},{y} h {w} v {h} h {-w} z")
        return path.transform(elem.composed_transform()).bounding_box()
    return elem.path.transform(elem.composed_transform()).bounding_box()


def same_box(a, b, tol):
    return all(
        abs(x - y) <= tol
        for x, y in zip((a.left, a.top, a.right, a.bottom), (b.left, b.top, b.right, b.bottom))
    )


SHAPE_TAGS = ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "use")
BOX_TAGS = SHAPE_TAGS + ("image",)
GEOMETRY_CASES = [c for c in samples.CASES if not c.startswith("text")]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", GEOMETRY_CASES)
def test_objects_stay_in_place(case, kind, tmp_path):
    text = samples.make(case, kind)
    before = load(text)
    after = run(text, tmp_path)
    k = samples.KINDS[kind][1]
    checked = 0
    for elem in before.iter():
        if not isinstance(elem.tag, str) or elem.TAG not in BOX_TAGS:
            continue
        eid = elem.get("id")
        if not eid or elem.getparent().TAG in ("clipPath", "mask", "pattern", "defs"):
            continue
        new = after.getElementById(eid)
        assert new is not None, f"{eid} disappeared"
        a, b = drawn_box(elem), drawn_box(new)
        # inkex measures arcs through a bezier approximation, so allow
        # 0.02 mm; the upstream errors are whole millimetres
        assert same_box(a, b, 0.02 * k), f"{case}/{kind} {eid}: {a} became {b}"
        checked += 1
    assert checked


def stroke_px(elem):
    """Drawn stroke width of a shape, in document user units."""
    style = elem.specified_style()
    m = re.match(r"([\d.eE+-]+)\s*([a-z%]*)", str(style.get("stroke-width", "1")))
    value = inkex.units.convert_unit(m.group(1) + (m.group(2) or "px"), "px")
    t = elem.composed_transform()
    return value * math.sqrt(abs(t.a * t.d - t.b * t.c))


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "case",
    ["nested", "scale_uniform", "circle_uniform", "rect_rotate", "line_poly", "stroke_units"],
)
def test_stroke_widths_unchanged(case, kind, tmp_path):
    """Stroke widths, including inherited ones under nested groups, draw at
    the same width (upstream scaled a group's stroke-width by that group's
    own transform only, so children of a scaled inner group drew too thin)."""
    text = samples.make(case, kind)
    before, after = load(text), run(text, tmp_path)
    for elem in before.iter():
        if not isinstance(elem.tag, str) or elem.TAG not in SHAPE_TAGS or not elem.get("id"):
            continue
        if elem.specified_style().get("stroke", "none") == "none":
            continue
        a = stroke_px(elem)
        b = stroke_px(after.getElementById(elem.get("id")))
        assert a == pytest.approx(b, rel=1e-6), f"{case}/{kind} {elem.get('id')}"


@pytest.mark.parametrize("kind", KINDS)
def test_dashes_scale_with_the_stroke(kind, tmp_path):
    k = samples.KINDS[kind][1]
    after = run(samples.make("scale_uniform", kind), tmp_path)
    style = after.getElementById("p2").style
    dashes = [float(v) for v in style["stroke-dasharray"].split(",")]
    assert dashes == pytest.approx([6 * k * 1.7, 3 * k * 1.7])
    assert float(style["stroke-dashoffset"]) == pytest.approx(2 * k * 1.7)


KEEPS_A_TRANSFORM = ("text", "text_skew", "text_flip", "image", "clone", "clone_clipped", "blur")
NO_TRANSFORM_LEFT = [c for c in samples.CASES if c not in KEEPS_A_TRANSFORM]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", NO_TRANSFORM_LEFT)
def test_no_transform_left(case, kind, tmp_path):
    after = run(samples.make(case, kind), tmp_path)
    layer = after.getElementById("layer1")
    left = [
        e.get("id") or e.TAG
        for e in layer.iter()
        if isinstance(e.tag, str) and e.attrib.get("transform")
    ]
    assert not left


@pytest.mark.parametrize("kind", KINDS)
def test_shapes_stay_shapes_when_they_can(kind, tmp_path):
    k = samples.KINDS[kind][1]
    # translate + uniform scale + rotate: a circle stays a circle
    c = run(samples.make("circle_uniform", kind), tmp_path).getElementById("c1")
    assert c.TAG == "circle"
    assert float(c.get("r")) == pytest.approx(25 * k * 1.4, rel=1e-9)
    # axis-aligned non-uniform scale: the circle becomes an ellipse
    e = run(samples.make("circle_nonuniform", kind), tmp_path).getElementById("c1")
    assert e.TAG == "ellipse"
    assert float(e.get("rx")) == pytest.approx(60 * k)
    assert float(e.get("ry")) == pytest.approx(18 * k)
    # skew: a path of elliptical arcs (upstream kept a circle, wrongly)
    p = run(samples.make("circle_skew", kind), tmp_path).getElementById("c1")
    assert p.TAG == "path"
    assert "A" in p.get("d")
    # a rect stays a rect under axis-aligned scale, else becomes a path
    r = run(samples.make("rect_translate_scale", kind), tmp_path).getElementById("r2")
    assert r.TAG == "rect"
    assert float(r.get("rx")) == pytest.approx(10 * k * 1.5)
    assert float(r.get("ry")) == pytest.approx(10 * k * 0.7)
    r = run(samples.make("rect_skew", kind), tmp_path).getElementById("r1")
    assert r.TAG == "path"


def test_arcs_keep_their_end_points(tmp_path):
    """Upstream converted arcs to curves through CubicSuperPath, which put
    the end of an arc whose radii had to be enlarged in the wrong place."""
    after = run(samples.make("translate", "mm"), tmp_path)
    d = after.getElementById("p2").path.to_absolute()
    ends = list(d.end_points)
    assert ends[-2].x == pytest.approx(30 + 10 + 50 - 30)
    assert ends[-2].y == pytest.approx(40 + 100 + 20 + 10)


def test_full_precision(tmp_path):
    """inkex writes 6 significant digits; the result must not lose more
    than floating point does."""
    after = run(samples.make("circle_uniform", "mm"), tmp_path)
    c = after.getElementById("c1")
    assert c.get("r") == "35"
    assert c.style["stroke-width"] == "2.8"


def test_selection_only(tmp_path):
    text = samples.make("nested", "mm").replace(
        '<g id="layer1" inkscape:groupmode="layer">',
        '<g id="layer1" inkscape:groupmode="layer">'
        '<g id="other" transform="translate(5,5)"><path id="o1" d="M 0,0 L 10,0"/></g>',
    )
    before = load(text)
    after = run(text, tmp_path, "--id=other")
    assert after.getElementById("other").attrib.get("transform") is None
    assert after.getElementById("o1").get("d") == "M 5 5 L 15 5"
    # p1 is not selected: untouched, and its groups keep their transforms
    assert after.getElementById("p1").get("d") == before.getElementById("p1").get("d")
    assert after.getElementById("p1").getparent().attrib.get("transform")


def test_gradient_copy_keeps_stops(tmp_path):
    after = run(samples.make("gradient_user", "mm"), tmp_path)
    r1 = after.getElementById("r1")
    grad = after.getElementById(re.search(r"#([^)]+)", r1.style["fill"]).group(1))
    assert grad.get("gradientUnits") == "userSpaceOnUse"
    assert grad.href.get("id") == "lg"


def px(value):
    assert value.endswith("px")
    return float(value[:-2])


@pytest.mark.parametrize("kind", KINDS)
def test_text_takes_scale_and_translation(kind, tmp_path):
    """Moved and scaled text ends up with no transform: positions, font
    sizes, spacing and stroke take the scale (as Inkscape does when it stores
    transforms optimized). Relative sizes (%) and the unitless line height
    stay as they are."""
    k = samples.KINDS[kind][1]
    after = run(samples.make("text_lines", kind), tmp_path)
    t1, t2 = after.getElementById("t1"), after.getElementById("t2")
    assert t1.attrib.get("transform") is None and t2.attrib.get("transform") is None
    assert float(t1.get("x")) == pytest.approx(15 * k + 1.6 * 20 * k)
    assert float(t1.get("y")) == pytest.approx(25 * k + 1.6 * 40 * k)
    assert px(t1.style["font-size"]) == pytest.approx(9 * k * 1.6)  # inherited from the group
    assert px(t1.style["letter-spacing"]) == pytest.approx(0.5 * k * 1.6)
    assert float(t1.style["stroke-width"]) == pytest.approx(0.3 * k * 1.6)
    assert t1.style["line-height"] == "1.25"
    assert px(after.getElementById("s2").style["font-size"]) == pytest.approx(12 * k * 1.6)
    xs = [float(v) for v in after.getElementById("s3").get("x").split()]
    assert xs == pytest.approx([15 * k + 1.6 * v * k for v in (20, 30, 40)])
    s4 = after.getElementById("s4")
    assert [float(v) for v in s4.get("dx").split()] == pytest.approx([3.2 * k, 6.4 * k])
    assert s4.style["font-size"] == "150%"


def test_text_keeps_rotation_around_its_anchor(tmp_path):
    after = run(samples.make("text", "mm"), tmp_path)
    t1 = after.getElementById("t1")
    assert t1.style["font-size"] == "14.4"
    m = re.fullmatch(r"rotate\(([^,]+),([^,]+),([^)]+)\)", t1.attrib["transform"])
    assert float(m.group(1)) == pytest.approx(10)
    assert (float(m.group(2)), float(m.group(3))) == pytest.approx(
        (float(t1.get("x")), float(t1.get("y")))
    )


def test_text_on_path_keeps_its_transform(tmp_path):
    svg = samples.make("text", "mm").replace(
        ">Apply</text>",
        '><textPath xlink:href="#guide">Apply</textPath></text><path id="guide" d="M 0,0 L 50,0"/>',
    )
    after = run(svg, tmp_path)
    t1 = after.getElementById("t1")
    assert t1.style["font-size"] == "12"
    assert "matrix" in t1.attrib["transform"]
