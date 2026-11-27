"""Sample drawings for Apply Transform, in three kinds of document.

Every case is a small SVG with transformed content. The same drawing is made
in a mm document (A4, viewBox in mm), a px document (no viewBox) and a
scaled document (2 mm per user unit), because extensions written for px
documents often go wrong in the other two.

Coordinates below are written for a 210 x 297 user-unit page and multiplied
by K, the number of user units per mm of paper, for the other kinds.
"""

import base64
import io
import re

KINDS = {
    # name: (header attributes, user units per mm)
    "mm": ('width="210mm" height="297mm" viewBox="0 0 210 297"', 1.0),
    "px": ('width="793.70081" height="1122.5197"', 96 / 25.4),
    "scaled": ('width="210mm" height="297mm" viewBox="0 0 105 148.5"', 0.5),
}

NS = (
    'xmlns="http://www.w3.org/2000/svg" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" '
    'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
    'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"'
)


def _png_data_uri():
    """A small 4 x 4 checker PNG, embedded so the test needs no files."""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover
        return ""
    img = Image.new("RGB", (4, 4))
    for y in range(4):
        for x in range(4):
            img.putpixel((x, y), (200, 40, 40) if (x + y) % 2 else (40, 40, 200))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# Each case body uses {k} formatting helpers: numbers are in mm-page units and
# get multiplied by K through the n() helper in make().
CASES = {
    "translate": """
<g transform="translate({n30},{n40})">
  <path id="p1" d="M {n10},{n10} L {n80},{n10} {n80},{n60} C {n60},{n90} {n20},{n90} {n10},{n60} Z"
        style="fill:#4a90d9;stroke:#000000;stroke-width:{n2}"/>
  <path id="p2" d="m {n10},{n100} h {n50} v {n20} a {n15},{n10} 0 0 1 {n-30},{n10} z"
        style="fill:#e0a020;stroke:#202020;stroke-width:{n1.5}"/>
</g>""",
    "rotate": """
<g transform="rotate(30,{n100},{n100})">
  <path id="p1" d="M {n50},{n50} L {n150},{n50} {n150},{n120} Q {n100},{n160} {n50},{n120} Z"
        style="fill:#4a90d9;stroke:#000000;stroke-width:{n2}"/>
</g>""",
    "scale_uniform": """
<g transform="scale(1.7)" style="stroke-width:{n1}">
  <path id="p1" d="M {n20},{n20} L {n90},{n20} {n90},{n70} A {n20},{n20} 0 0 1 {n20},{n70} Z"
        style="fill:#4a90d9;stroke:#000000"/>
  <path id="p2" d="M {n20},{n90} L {n100},{n120}"
        style="fill:none;stroke:#c00000;stroke-width:{n2};stroke-dasharray:{n6},{n3};stroke-dashoffset:{n2}"/>
</g>""",
    "scale_nonuniform_fill": """
<g transform="matrix(2.2,0,0,0.8,{n10},{n20})">
  <path id="p1" d="M {n10},{n20} L {n80},{n20} {n80},{n90} A {n30},{n30} 0 0 1 {n10},{n90} Z"
        style="fill:#4a90d9;stroke:none"/>
</g>""",
    "skew_fill": """
<g transform="skewX(25) translate({n20},{n30})">
  <path id="p1" d="M {n20},{n20} L {n120},{n20} {n120},{n90} A {n40},{n25} 20 0 1 {n20},{n90} Z"
        style="fill:#4a90d9;stroke:none"/>
</g>""",
    "matrix": """
<g transform="matrix(0.8,0.5,-0.3,1.1,{n40},{n10})">
  <path id="p1" d="M {n20},{n20} L {n120},{n20} {n120},{n110} {n20},{n110} Z"
        style="fill:#4a90d9;stroke:none"/>
</g>""",
    "nested": """
<g transform="translate({n20},{n20})" style="stroke:#000000;stroke-width:{n1}">
  <g transform="scale(1.5)">
    <g transform="rotate(-15,{n50},{n50})">
      <path id="p1" d="M {n20},{n20} L {n100},{n20} {n100},{n80} {n20},{n80} Z" style="fill:#4a90d9"/>
      <path id="p2" d="M {n30},{n90} L {n110},{n90}" style="fill:none;stroke-width:{n3}"/>
    </g>
  </g>
</g>""",
    "rect_translate_scale": """
<g transform="matrix(1.5,0,0,0.7,{n20},{n30})">
  <rect id="r1" x="{n10}" y="{n10}" width="{n80}" height="{n60}" style="fill:#4a90d9;stroke:none"/>
  <rect id="r2" x="{n10}" y="{n100}" width="{n80}" height="{n60}" rx="{n10}" style="fill:#e0a020;stroke:none"/>
</g>""",
    "rect_rotate": """
<g transform="rotate(25,{n100},{n100})">
  <rect id="r1" x="{n50}" y="{n50}" width="{n100}" height="{n50}" rx="{n8}" style="fill:#4a90d9;stroke:#000000;stroke-width:{n2}"/>
</g>""",
    "rect_rotate_nonuniform": """
<g transform="rotate(25,{n100},{n100})">
  <g transform="scale(1.6,0.6)">
    <rect id="r1" x="{n40}" y="{n100}" width="{n60}" height="{n80}" style="fill:#4a90d9;stroke:none"/>
  </g>
</g>""",
    "rect_skew": """
<g transform="skewX(30)">
  <rect id="r1" x="{n20}" y="{n50}" width="{n80}" height="{n60}" rx="{n10}" style="fill:#4a90d9;stroke:none"/>
</g>""",
    "circle_uniform": """
<g transform="translate({n30},{n20}) scale(1.4) rotate(40)">
  <circle id="c1" cx="{n60}" cy="{n30}" r="{n25}" style="fill:#4a90d9;stroke:#000000;stroke-width:{n2}"/>
</g>""",
    "circle_nonuniform": """
<g transform="scale(2,0.6)">
  <circle id="c1" cx="{n50}" cy="{n100}" r="{n30}" style="fill:#4a90d9;stroke:none"/>
</g>""",
    "circle_skew": """
<g transform="skewX(35)">
  <circle id="c1" cx="{n50}" cy="{n100}" r="{n40}" style="fill:#4a90d9;stroke:none"/>
</g>""",
    "ellipse_rotate": """
<g transform="rotate(30,{n100},{n100})">
  <ellipse id="e1" cx="{n100}" cy="{n100}" rx="{n70}" ry="{n30}" style="fill:#4a90d9;stroke:none"/>
</g>""",
    "ellipse_scale": """
<g transform="matrix(1.3,0,0,-0.9,{n10},{n250})">
  <ellipse id="e1" cx="{n100}" cy="{n100}" rx="{n70}" ry="{n30}" style="fill:#4a90d9;stroke:none"/>
</g>""",
    "line_poly": """
<g transform="rotate(20) scale(1.3)" style="stroke:#000000;stroke-width:{n2};fill:none">
  <line id="l1" x1="{n30}" y1="{n10}" x2="{n120}" y2="{n40}"/>
  <polyline id="pl1" points="{n20} {n60} {n60} {n100} {n100} {n60} {n140} {n100}"/>
  <polygon id="pg1" points="{n30},{n130} {n90},{n120} {n70},{n180}" style="fill:#4a90d9"/>
</g>""",
    "text": """
<g transform="translate({n20},{n20}) rotate(10) scale(1.2)">
  <text id="t1" x="{n20}" y="{n40}" style="font-size:{n12};font-family:sans-serif;fill:#000000">Apply</text>
</g>""",
    "text_lines": """
<defs>
  <linearGradient id="tg" gradientUnits="userSpaceOnUse" x1="{n20}" y1="0" x2="{n90}" y2="0">
    <stop offset="0" style="stop-color:#c00000"/>
    <stop offset="1" style="stop-color:#0000c0"/>
  </linearGradient>
</defs>
<g transform="translate({n15},{n25}) scale(1.6)" style="font-size:{n9}px;font-family:sans-serif">
  <text id="t1" x="{n20}" y="{n40}" style="line-height:1.25;letter-spacing:{n0.5}px;fill:url(#tg);stroke:#202020;stroke-width:{n0.3}"
        xml:space="preserve"><tspan sodipodi:role="line" id="s1" x="{n20}" y="{n40}">Apply it</tspan><tspan
        sodipodi:role="line" id="s2" x="{n20}" y="{n51.25}" style="font-size:{n12}px">Bigger</tspan></text>
  <text id="t2" x="{n20}" y="{n90}" style="fill:#000000"><tspan id="s3" x="{n20} {n30} {n40}" y="{n90}">abc</tspan><tspan
        id="s4" x="{n60}" y="{n100}" dx="{n2} {n4}" dy="0 {n-3}" style="font-size:150%">def</tspan></text>
</g>""",
    "text_skew": """
<g transform="translate({n20},{n20}) skewX(20) scale(1.5,1.2)">
  <text id="t1" x="{n20}" y="{n40}" style="font-size:{n12}px;font-family:sans-serif;fill:#000000"><tspan
        id="s1" x="{n20}" y="{n40}">Skewed</tspan><tspan id="s2" x="{n20}" y="{n55}">text</tspan></text>
</g>""",
    "text_flip": """
<g transform="matrix(-1.3,0,0,1.3,{n200},{n10})">
  <text id="t1" x="{n20}" y="{n40}" style="font-size:{n12}px;font-family:sans-serif;fill:#000000">Mirror</text>
</g>""",
    "image": """
<g transform="translate({n20},{n20}) rotate(15)">
  <image id="i1" x="{n40}" y="{n40}" width="{n80}" height="{n80}" preserveAspectRatio="none"
         style="image-rendering:optimizeSpeed" xlink:href="{png}"/>
</g>""",
    "clone": """
<g transform="translate({n30},{n20}) scale(1.2)">
  <path id="orig" d="M {n10},{n10} L {n60},{n10} {n60},{n50} Z" style="fill:#4a90d9;stroke:none"/>
</g>
<use id="u1" xlink:href="#orig" transform="translate({n0},{n100})"/>
<g transform="rotate(10)">
  <use id="u2" xlink:href="#orig" transform="translate({n100},{n60})"/>
</g>""",
    "clip": """
<defs>
  <clipPath id="cp" clipPathUnits="userSpaceOnUse">
    <circle cx="{n70}" cy="{n70}" r="{n45}"/>
  </clipPath>
</defs>
<g transform="translate({n30},{n40}) rotate(20,{n70},{n70}) scale(1.2)">
  <rect id="r1" x="{n20}" y="{n20}" width="{n100}" height="{n100}" style="fill:#4a90d9;stroke:none" clip-path="url(#cp)"/>
</g>""",
    "mask": """
<defs>
  <mask id="mk" maskUnits="userSpaceOnUse">
    <rect x="{n10}" y="{n10}" width="{n60}" height="{n130}" style="fill:#ffffff"/>
  </mask>
</defs>
<g transform="translate({n30},{n40}) scale(1.3)">
  <rect id="r1" x="{n20}" y="{n20}" width="{n100}" height="{n100}" style="fill:#4a90d9;stroke:none" mask="url(#mk)"/>
</g>""",
    "gradient_user": """
<defs>
  <linearGradient id="stops">
    <stop offset="0" style="stop-color:#ff0000"/>
    <stop offset="1" style="stop-color:#0000ff"/>
  </linearGradient>
  <linearGradient id="lg" xlink:href="#stops" gradientUnits="userSpaceOnUse"
      x1="{n20}" y1="{n20}" x2="{n120}" y2="{n20}" gradientTransform="rotate(20,{n70},{n70})"/>
</defs>
<g transform="translate({n30},{n40}) rotate(30,{n70},{n70}) scale(1.2,0.9)">
  <rect id="r1" x="{n20}" y="{n20}" width="{n100}" height="{n100}" style="fill:url(#lg);stroke:none"/>
</g>""",
    "gradient_bbox": """
<defs>
  <radialGradient id="rg">
    <stop offset="0" style="stop-color:#ffff00"/>
    <stop offset="1" style="stop-color:#008000"/>
  </radialGradient>
</defs>
<g transform="rotate(30,{n70},{n70}) translate({n30},{n20})">
  <path id="p1" d="M {n20},{n20} L {n150},{n20} {n150},{n80} {n20},{n80} Z" style="fill:url(#rg);stroke:none"/>
</g>""",
    "blur": """
<defs>
  <filter id="bl" x="-0.5" y="-0.5" width="2" height="2"><feGaussianBlur stdDeviation="{n4}"/></filter>
</defs>
<g transform="translate({n30},{n40}) scale(1.5)">
  <rect id="r1" x="{n20}" y="{n20}" width="{n60}" height="{n60}" style="fill:#4a90d9;filter:url(#bl)"/>
</g>""",
    "image_scale": """
<g transform="matrix(1.5,0,0,1.5,{n20},{n30})">
  <image id="i1" x="{n20}" y="{n20}" width="{n80}" height="{n40}" preserveAspectRatio="none"
         style="image-rendering:optimizeSpeed" xlink:href="{png}"/>
</g>""",
    "pattern": """
<defs>
  <pattern id="base" patternUnits="userSpaceOnUse" width="{n10}" height="{n10}">
    <rect x="0" y="0" width="{n5}" height="{n5}" style="fill:#c00000"/>
  </pattern>
  <pattern id="pt" xlink:href="#base" patternTransform="rotate(10)"/>
</defs>
<g transform="translate({n30},{n40}) rotate(25) scale(1.3)">
  <rect id="r1" x="{n20}" y="{n20}" width="{n100}" height="{n80}" style="fill:url(#pt);stroke:none"/>
</g>""",
    "stroke_units": """
<g transform="scale(2)">
  <path id="p1" d="M {n20},{n20} L {n80},{n20} {n80},{n60}" style="fill:none;stroke:#000000;stroke-width:3px"/>
  <path id="p2" d="M {n20},{n40} L {n60},{n80}" style="fill:none;stroke:#000000;stroke-width:0.8mm"/>
</g>""",
    "marker": """
<defs>
  <marker id="arrow" orient="auto" refX="0" refY="0" style="overflow:visible">
    <path d="M 0,0 L -4,-2 L -4,2 Z" style="fill:#c00000;stroke:none"/>
  </marker>
</defs>
<g transform="translate({n20},{n30}) rotate(20) scale(1.5)">
  <path id="p1" d="M {n20},{n20} L {n100},{n40}"
        style="fill:none;stroke:#000000;stroke-width:{n1.5};marker-end:url(#arrow)"/>
</g>""",
    "clone_clipped": """
<defs>
  <clipPath id="cc" clipPathUnits="userSpaceOnUse">
    <circle cx="{n120}" cy="{n130}" r="{n30}"/>
  </clipPath>
</defs>
<g transform="translate({n20},{n10}) scale(1.4)">
  <rect id="orig" x="{n10}" y="{n10}" width="{n50}" height="{n40}" style="fill:#4a90d9;stroke:none"/>
</g>
<g transform="rotate(15)">
  <use id="u1" xlink:href="#orig" x="{n60}" y="{n80}" transform="scale(1.1)" clip-path="url(#cc)"/>
</g>""",
    "stroke_nonuniform": """
<g transform="scale(1.8,0.9)">
  <path id="p1" d="M {n20},{n40} L {n100},{n40} {n100},{n150} {n20},{n150} Z"
        style="fill:none;stroke:#000000;stroke-width:{n4}"/>
</g>""",
}

# Cases whose output can not match pixel for pixel by design (a single
# stroke-width can not represent a stroke under non-uniform scale). Their
# fill is still checked by the cases above that have no stroke.
APPROXIMATE = {"stroke_nonuniform"}


def make(case, kind):
    """Return the SVG text for one case in one document kind."""
    header, k = KINDS[kind]
    body = CASES[case]

    body = re.sub(r"\{n(-?[\d.]+)\}", lambda m: f"{float(m.group(1)) * k:.10g}", body)
    body = body.replace("{png}", _png_data_uri())
    return f'<svg {NS} {header} version="1.1">\n<g id="layer1" inkscape:groupmode="layer">{body}\n</g>\n</svg>\n'
