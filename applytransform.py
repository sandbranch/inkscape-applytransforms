#!/usr/bin/env python3
#
# License: GPL2
# Copyright Mark "Klowner" Riedesel
# https://github.com/Klowner/inkscape-applytransforms
#
# Rewritten for Inkscape 1.4 (sandbranch fork, branch inkscape-1.4): the
# drawing must look the same after the transforms are applied, which is
# checked by rendering before and after (tests/test_render.py).
#
"""Apply (bake) transforms into the geometry of the selected objects, or of
the whole drawing when nothing is selected.

What happens to each kind of element:

* path: the path data is transformed. Lines stay lines and arcs stay arcs.
* rect: stays a rect under translate and axis-aligned scale (flips too),
  otherwise it becomes a path.
* circle / ellipse: a circle stays a circle under translate, rotate and
  uniform scale; an ellipse stays an ellipse under translate and
  axis-aligned scale (a circle scaled unevenly becomes an ellipse). Anything
  else becomes an exact path of elliptical arcs.
* line, polyline, polygon: points are transformed.
* image: x, y, width and height are updated under translate and positive
  axis-aligned scale; otherwise the image keeps a transform.
* text: positions (x, y, dx, dy), font size and the other lengths in its
  style (letter and word spacing, absolute line height, stroke) take the
  scale and translation, as Inkscape itself does when it stores transforms
  optimized. Only a rotation, flip, skew or non-uniform part stays, as a
  transform attribute around the text's anchor, so text that was only moved
  and scaled ends up with no transform. Text on a path, flowed text, text in
  a shape and text with a filter, clip or mask keep the whole transform.
* use (clones) and objects with a filter keep the whole transform as
  their own transform attribute, which renders exactly the same. Clones are
  compensated for the transform that went into their original.
* stroke width, dashes and dash offset are multiplied by sqrt(|det|), as
  Inkscape does. This is exact for translate, rotate and uniform scale; a
  stroke under non-uniform scale or skew can not be expressed as one width
  and is approximated (a warning says so).
* gradients, patterns, clip paths and masks used by a transformed object are
  copied and transformed with it, so they stay in place.
"""

import math
import re

import inkex
from inkex.paths import Path
from inkex.styles import Style
from inkex.transforms import Transform

# Elements whose content is not drawn where it stands: never walk into them.
RESOURCES = {
    "defs",
    "clipPath",
    "mask",
    "pattern",
    "marker",
    "symbol",
    "linearGradient",
    "radialGradient",
    "filter",
    "metadata",
    "namedview",
    "style",
    "script",
    "title",
    "desc",
    "meshgradient",
    "hatch",
}
CONTAINERS = {"g", "a", "switch", "svg"}
SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
KEEP = {"text", "use", "image", "foreignObject", "flowRoot"}

GEOMETRY_ATTRS = {
    "x",
    "y",
    "width",
    "height",
    "rx",
    "ry",
    "cx",
    "cy",
    "r",
    "points",
    "x1",
    "y1",
    "x2",
    "y2",
    "d",
}
# Inkscape attributes that regenerate the geometry from parameters that are
# not transformed (stars, spirals, arcs, path effects). Removing them bakes
# the shape as it is drawn now.
INKSCAPE_GENERATORS = {
    "original-d",
    "path-effect",
    "flatsided",
    "rounded",
    "randomized",
    "transform-center-x",
    "transform-center-y",
}

URL_RE = re.compile(r"url\(\s*['\"]?#([^)'\"]+)['\"]?\s*\)")
LENGTH_RE = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-zA-Z%]*)\s*$")
NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
EPS = 1e-9


def local(tag):
    """Tag name without namespace (None for comments and processing
    instructions)."""
    if not isinstance(tag, str):
        return None
    return tag.rsplit("}", 1)[-1]


def fmt(value):
    """Number for an attribute. inkex writes 6 significant digits, which
    loses about 0.01 px on a large drawing; CAD and plotters want more."""
    text = f"{value:.10g}"
    return "0" if text == "-0" else text


def tstr(t):
    """Transform attribute text, at full precision."""
    return "matrix(" + " ".join(fmt(v) for v in t.to_hexad()) + ")"


def path_str(path):
    """Path data text, at full precision."""
    return " ".join(
        seg.letter + (" " + " ".join(fmt(float(a)) for a in seg.args) if seg.args else "")
        for seg in path
    )


def is_identity(t):
    return t == Transform()


def axis_aligned(t):
    return abs(t.b) < EPS and abs(t.c) < EPS


def similarity(t):
    """True for translate + rotate + uniform scale (+ reflection)."""
    return (abs(t.a - t.d) < EPS and abs(t.b + t.c) < EPS) or (
        abs(t.a + t.d) < EPS and abs(t.b - t.c) < EPS
    )


def stroke_scale(t):
    return math.sqrt(abs(t.a * t.d - t.b * t.c))


# What may be inside a text element we bake.
TEXT_PARTS = {"text", "tspan", "a", "title", "desc"}
# Style properties of text that are lengths and scale with it.
TEXT_LENGTHS = (
    "font-size",
    "letter-spacing",
    "word-spacing",
    "line-height",
    "baseline-shift",
    "inline-size",
    "shape-padding",
    "text-indent",
    "stroke-width",
    "stroke-dasharray",
    "stroke-dashoffset",
)
ABSOLUTE_UNITS = {"", "px", "pt", "pc", "mm", "cm", "in", "q"}
FONT_RELATIVE_UNITS = {"em", "ex", "ch"}
# keywords that stay as they are (relative or not a length)
TEXT_KEYWORDS = {
    "normal",
    "none",
    "auto",
    "inherit",
    "initial",
    "unset",
    "larger",
    "smaller",
    "sub",
    "super",
    "baseline",
}
# percentages relative to the font size or line height (others are relative
# to the viewport, which does not scale with the text)
PERCENT_OK = {"font-size", "line-height", "baseline-shift"}


def scale_text_length(prop, value, factor):
    """Scale one text style value by factor. Lengths relative to the font
    size stay as they are (the font size is scaled); a unitless line height
    is a multiplier. Raises ValueError for values that can not be scaled."""
    text = value.strip()
    if text.lower() in TEXT_KEYWORDS:
        return value
    if prop == "stroke-dasharray":
        parts = [p for p in re.split(r"[\s,]+", text) if p]
        return ",".join(scale_text_length("stroke-width", p, factor) for p in parts)
    m = LENGTH_RE.match(text)
    if not m:
        raise ValueError(value)
    unit = m.group(2).lower()
    if unit in FONT_RELATIVE_UNITS or (unit == "%" and prop in PERCENT_OK):
        return value
    if unit == "" and prop == "line-height":
        return value
    if unit not in ABSOLUTE_UNITS:
        raise ValueError(value)
    return fmt(float(m.group(1)) * factor) + m.group(2)


def scale_length(value, factor):
    """Multiply a CSS length string, keeping its unit."""
    m = LENGTH_RE.match(str(value))
    if not m:
        return None
    return fmt(float(m.group(1)) * factor) + m.group(2)


class ApplyTransform(inkex.EffectExtension):
    def effect(self):
        self.warnings = set()
        # How much transform went into each element's content (excluding
        # its own transform). A clone of that element must take it back out.
        self.pushed = {}
        selected = list(self.svg.selection.values())
        roots = selected if selected else list(self.svg)
        for root in roots:
            self.record(root, Transform())
        for root in roots:
            self.fuse(root, Transform())
        for msg in sorted(self.warnings):
            inkex.utils.errormsg(msg)

    # -- pass 1 ----------------------------------------------------------

    def record(self, node, pushed):
        name = local(node.tag)
        if name is None or name in RESOURCES:
            return
        self.pushed[node] = pushed
        total = pushed @ Transform(node.attrib.get("transform"))
        if name in CONTAINERS and not self.keeps_transform(node, total):
            for child in node:
                self.record(child, total)

    def keeps_transform(self, node, total):
        """Containers that can not be flattened keep their total transform."""
        if is_identity(total):
            return False
        if self.style_url(node, "filter") is not None:
            return True
        if local(node.tag) == "svg":
            return True
        for prop in ("clip-path", "mask"):
            res = self.style_url(node, prop)
            if res is not None and not self.can_move_clip(res, node):
                return True
        return False

    # -- pass 2 ----------------------------------------------------------

    def fuse(self, node, pushed):
        name = local(node.tag)
        if name is None or name in RESOURCES:
            return
        total = pushed @ Transform(node.attrib.get("transform"))
        if "transform" in node.attrib:
            del node.attrib["transform"]

        if name in CONTAINERS:
            if self.keeps_transform(node, total):
                self.keep(node, total)
                return
            self.move_resources(node, total, None)
            for child in list(node):
                self.fuse(child, total)
            return

        if is_identity(total):
            return
        if name == "use":
            self.fuse_use(node, total)
        elif name == "image":
            self.fuse_image(node, total)
        elif name in SHAPES:
            self.fuse_shape(node, total)
        elif name == "text" and self.fuse_text(node, total):
            pass
        else:
            # text we can not bake and anything we do not know: exact, just
            # not flattened
            if name in ("text", "flowRoot"):
                self.warnings.add(
                    "Text keeps a transform attribute (convert it to a path first "
                    "to bake it into the geometry)."
                )
            self.keep(node, total)

    def keep(self, node, total):
        if local(node.tag) == "svg":
            # a nested svg can not carry a transform in SVG 1.1: wrap it
            group = inkex.Group()
            node.addprevious(group)
            group.append(node)
            group.attrib["transform"] = tstr(total)
        else:
            node.attrib["transform"] = tstr(total)

    def fuse_use(self, node, total):
        target = node.href
        undo = Transform()
        if target is not None and target in self.pushed:
            undo = -self.pushed[target]
        x = node.to_dimensionless(node.get("x", "0"))
        y = node.to_dimensionless(node.get("y", "0"))
        for att in ("x", "y"):
            if att in node.attrib:
                del node.attrib[att]
        extra = Transform(translate=(x, y)) @ undo
        effects = [
            p for p in ("clip-path", "mask", "filter") if self.style_url(node, p) is not None
        ]
        if effects and not is_identity(extra):
            # The clip, mask or filter of a clone lives in the clone's user
            # space, which must not change: move them to a wrapper group
            # that has that user space, and put the compensation on the use.
            group = inkex.Group()
            node.addprevious(group)
            group.append(node)
            group.attrib["transform"] = tstr(total)
            own = node.style
            for prop in effects:
                value = own.get(prop) or node.get(prop)
                group.style[prop] = value
                if prop in own:
                    del own[prop]
                if prop in node.attrib:
                    del node.attrib[prop]
            node.style = own
            node.attrib["transform"] = tstr(extra)
        else:
            node.attrib["transform"] = tstr(total @ extra)

    def fuse_image(self, node, total):
        par = node.get("preserveAspectRatio", "xMidYMid")
        uniform = abs(total.a - total.d) < EPS or par.strip().startswith("none")
        if axis_aligned(total) and total.a > 0 and total.d > 0 and uniform:
            if not self.local_resources_movable(node, total):
                return self.keep(node, total)
            x = node.to_dimensionless(node.get("x", "0"))
            y = node.to_dimensionless(node.get("y", "0"))
            w = node.to_dimensionless(node.get("width", "0"))
            h = node.to_dimensionless(node.get("height", "0"))
            bbox = (x, y, w, h)
            nx, ny = total.apply_to_point((x, y))
            node.set("x", fmt(nx))
            node.set("y", fmt(ny))
            node.set("width", fmt(w * total.a))
            node.set("height", fmt(h * total.d))
            self.move_resources(node, total, bbox)
        else:
            self.keep(node, total)

    # -- text --------------------------------------------------------------

    def fuse_text(self, node, total):
        """Bake the scale and translation of total into a text element: its
        positions and lengths are scaled by e = sqrt(|det|), and what is left
        (rotation, flip, skew, non-uniform scale, all with determinant +-1)
        stays as the transform, around the text's anchor point.

        With c the anchor after the transform and S(p) = e p + (c - e a):
        total = residual @ S, where residual has the linear part of total
        divided by e and keeps c in place. Returns False, changing nothing,
        when the text can not be baked exactly."""
        e = stroke_scale(total)
        if e < EPS:
            return False
        try:
            changes = self.text_changes(node, e)
        except ValueError:
            return False
        if changes is None:
            return False

        ax = self.first_number(node.get("x"))
        ay = self.first_number(node.get("y"))
        cx, cy = total.apply_to_point((ax, ay))
        shift = (cx - e * ax, cy - e * ay)
        lin = Transform((total.a / e, total.b / e, total.c / e, total.d / e, 0, 0))
        residual = Transform(translate=(cx, cy)) @ lin @ Transform(translate=(-cx, -cy))
        bake = Transform((e, 0, 0, e, shift[0], shift[1]))

        # paint servers and clip paths in user space move with the content
        self.move_resources(node, bake, None, node.specified_style())
        for elem in node.iterdescendants():
            if isinstance(elem.tag, str):
                own = Style(elem.style)
                for prop in ("fill", "stroke"):
                    if elem.get(prop) is not None and prop not in own:
                        own[prop] = elem.get(prop)
                self.move_resources(elem, bake, None, own)

        for elem, kind, key, value in changes:
            if kind == "list":
                axis = {"x": 0, "y": 1}.get(key)
                new = [fmt(v * e + shift[axis]) if axis is not None else fmt(v * e) for v in value]
                elem.set(key, " ".join(new))
            else:
                own = elem.style
                own[key] = value
                elem.style = own
                if elem.get(key) is not None:
                    del elem.attrib[key]

        if not is_identity(residual):
            if abs(lin.a - lin.d) < EPS and abs(lin.b + lin.c) < EPS:
                angle = math.degrees(math.atan2(lin.b, lin.a))
                node.attrib["transform"] = f"rotate({fmt(angle)},{fmt(cx)},{fmt(cy)})"
            else:
                node.attrib["transform"] = tstr(residual)
        return True

    @staticmethod
    def first_number(value):
        nums = NUMBER_RE.findall(value or "")
        return float(nums[0]) if nums else 0.0

    def text_changes(self, node, e):
        """Everything fuse_text has to write, or None when the text can not
        be baked exactly (raises ValueError for lengths it can not scale)."""
        changes = []
        for elem in node.iter():
            if not isinstance(elem.tag, str):
                continue
            name = local(elem.tag)
            if name not in TEXT_PARTS:
                return None  # textPath, tref, flowed text, foreign content
            if name in ("title", "desc"):
                continue
            style = elem.specified_style() if elem is node else self.own_style(elem)
            for prop in ("filter", "clip-path", "mask"):
                if elem is not node and str(style.get(prop, "none")).strip() != "none":
                    return None
            if elem is node and not self.local_resources_movable(node, Transform()):
                return None
            if str(style.get("shape-inside", "none")).strip() not in ("none", ""):
                return None
            if "font" in style or "vector-effect" in style:
                return None
            for prop in ("fill", "stroke"):
                res = self.paint_server(style.get(prop))
                if res is not None and not self.can_move_paint(res):
                    return None
            for key in ("x", "y", "dx", "dy"):
                if elem.get(key) is not None:
                    changes.append((elem, "list", key, self.user_numbers(elem.get(key))))
            if elem.get("textLength") is not None:
                changes.append(
                    (elem, "list", "textLength", self.user_numbers(elem.get("textLength")))
                )
            for prop in TEXT_LENGTHS:
                value = style.get(prop)
                if value is None:
                    if elem is node and prop == "font-size":
                        return None  # size from the user agent: unknown
                    if elem is node and prop == "stroke-width" and self.text_stroked(node):
                        changes.append((elem, "style", prop, fmt(e)))
                    continue
                new = scale_text_length(prop, str(value), e)
                if new != str(value) or (elem is node and elem.get(prop) is not None):
                    changes.append((elem, "style", prop, new))
        return changes

    def text_stroked(self, node):
        if str(node.specified_style().get("stroke", "none")).strip() != "none":
            return True
        return any(
            str(self.own_style(el).get("stroke", "none")).strip() != "none"
            for el in node.iterdescendants()
            if isinstance(el.tag, str)
        )

    @staticmethod
    def own_style(elem):
        """Style set on the element itself: style attribute and
        presentation attributes."""
        own = Style(elem.style)
        for prop in TEXT_LENGTHS + ("fill", "stroke", "filter", "clip-path", "mask"):
            if elem.get(prop) is not None and prop not in own:
                own[prop] = elem.get(prop)
        return own

    @staticmethod
    def user_numbers(value):
        """A list of coordinates in user units (no units or px only)."""
        out = []
        for token in re.split(r"[\s,]+", value.strip()):
            if not token:
                continue
            m = LENGTH_RE.match(token)
            if not m or m.group(2) not in ("", "px"):
                raise ValueError(token)
            out.append(float(m.group(1)))
        return out

    # -- shapes ------------------------------------------------------------

    def local_resources_movable(self, node, total):
        if self.style_url(node, "filter") is not None:
            return False
        for prop in ("clip-path", "mask"):
            res = self.style_url(node, prop)
            if res is not None and not self.can_move_clip(res, node):
                return False
        style = node.specified_style()
        for prop in ("fill", "stroke"):
            res = self.paint_server(style.get(prop))
            if res is not None and not self.can_move_paint(res):
                return False
        return True

    def fuse_shape(self, node, total):
        if not self.local_resources_movable(node, total):
            self.keep(node, total)
            return
        name = local(node.tag)
        try:
            path = node.get_path()
        except Exception:  # unparsable geometry: leave it exact
            self.keep(node, total)
            return
        box = path.bounding_box()
        bbox = (box.left, box.top, box.width, box.height) if box else None
        style = node.specified_style()

        self.scale_stroke(node, style, total)
        self.move_resources(node, total, bbox, style)

        if name == "rect" and axis_aligned(total):
            self.fuse_rect(node, total)
        elif name == "circle" and similarity(total):
            c = total.apply_to_point(
                (
                    node.to_dimensionless(node.get("cx", "0")),
                    node.to_dimensionless(node.get("cy", "0")),
                )
            )
            node.set("cx", fmt(c[0]))
            node.set("cy", fmt(c[1]))
            node.set("r", fmt(node.to_dimensionless(node.get("r", "0")) * stroke_scale(total)))
        elif name in ("circle", "ellipse") and axis_aligned(total):
            self.fuse_ellipse(node, total)
        elif name == "line":
            for a, b in (("x1", "y1"), ("x2", "y2")):
                p = total.apply_to_point(
                    (
                        node.to_dimensionless(node.get(a, "0")),
                        node.to_dimensionless(node.get(b, "0")),
                    )
                )
                node.set(a, fmt(p[0]))
                node.set(b, fmt(p[1]))
        elif name in ("polyline", "polygon"):
            nums = [float(v) for v in NUMBER_RE.findall(node.get("points", ""))]
            pts = []
            for i in range(0, len(nums) - 1, 2):
                p = total.apply_to_point((nums[i], nums[i + 1]))
                pts.append(f"{fmt(p[0])},{fmt(p[1])}")
            node.set("points", " ".join(pts))
        else:
            # path, or a shape that can not stay what it is
            new_path = Path(path).to_absolute().transform(total)
            if name != "path":
                node = self.replace_with_path(node)
            node.set("d", path_str(new_path))
            self.drop_generators(node)

    def fuse_rect(self, node, total):
        x = node.to_dimensionless(node.get("x", "0"))
        y = node.to_dimensionless(node.get("y", "0"))
        w = node.to_dimensionless(node.get("width", "0"))
        h = node.to_dimensionless(node.get("height", "0"))
        p1 = total.apply_to_point((x, y))
        p2 = total.apply_to_point((x + w, y + h))
        node.set("x", fmt(min(p1[0], p2[0])))
        node.set("y", fmt(min(p1[1], p2[1])))
        node.set("width", fmt(abs(w * total.a)))
        node.set("height", fmt(abs(h * total.d)))
        rx, ry = node.get("rx"), node.get("ry")
        if rx is None and ry is None:
            return
        rx = node.to_dimensionless(rx if rx is not None else ry)
        ry = node.to_dimensionless(ry if ry is not None else rx)
        if rx <= 0 and ry > 0:
            rx = ry
        if ry <= 0 and rx > 0:
            ry = rx
        node.set("rx", fmt(abs(rx * total.a)))
        node.set("ry", fmt(abs(ry * total.d)))

    def fuse_ellipse(self, node, total):
        if local(node.tag) == "circle":
            rx = ry = node.to_dimensionless(node.get("r", "0"))
        else:
            rx = node.to_dimensionless(node.get("rx", node.get("ry", "0")))
            ry = node.to_dimensionless(node.get("ry", node.get("rx", "0")))
        c = total.apply_to_point(
            (node.to_dimensionless(node.get("cx", "0")), node.to_dimensionless(node.get("cy", "0")))
        )
        if local(node.tag) == "circle":
            new = inkex.Ellipse()
            for key, value in node.attrib.items():
                if key != "r":
                    new.set(key, value)
            node.getparent().replace(node, new)
            node = new
        node.set("cx", fmt(c[0]))
        node.set("cy", fmt(c[1]))
        node.set("rx", fmt(abs(rx * total.a)))
        node.set("ry", fmt(abs(ry * total.d)))

    def replace_with_path(self, node):
        new = inkex.PathElement()
        for key, value in node.attrib.items():
            if local(key) not in GEOMETRY_ATTRS or "}" in key:
                new.set(key, value)
        node.getparent().replace(node, new)
        return new

    @staticmethod
    def drop_generators(node):
        for key in list(node.attrib):
            if (
                key.startswith("{" + inkex.NSS["sodipodi"] + "}")
                and not key.endswith("}nodetypes")
                or key.startswith("{" + inkex.NSS["inkscape"] + "}")
                and local(key) in INKSCAPE_GENERATORS
            ):
                del node.attrib[key]

    # -- style -------------------------------------------------------------

    def scale_stroke(self, node, style, total):
        factor = stroke_scale(total)
        if abs(factor - 1) < EPS:
            return
        if style.get("stroke", "none") in ("none", None):
            return
        if style.get("vector-effect") == "non-scaling-stroke":
            return
        if not similarity(total):
            self.warnings.add(
                "Stroke widths under non-uniform scaling or skew are approximated "
                "(one stroke width can not be stretched in one direction only)."
            )
        own = node.style
        width = scale_length(style.get("stroke-width", "1"), factor)
        if width is not None:
            own["stroke-width"] = width
        dash = style.get("stroke-dasharray")
        if dash and dash.strip() != "none":
            parts = [scale_length(v, factor) for v in re.split(r"[\s,]+", dash.strip())]
            if all(p is not None for p in parts):
                own["stroke-dasharray"] = ",".join(parts)
        offset = style.get("stroke-dashoffset")
        if offset:
            new = scale_length(offset, factor)
            if new is not None:
                own["stroke-dashoffset"] = new
        node.style = own

    def style_url(self, node, prop):
        """The element referenced by url() in this node's own clip-path, mask
        or filter (these are not inherited)."""
        value = node.style.get(prop) or node.get(prop)
        if not value:
            return None
        m = URL_RE.search(str(value))
        if not m:
            return None
        return self.svg.getElementById(m.group(1))

    def paint_server(self, value):
        if not value:
            return None
        m = URL_RE.search(str(value))
        if not m:
            return None
        return self.svg.getElementById(m.group(1))

    # -- resources (paint servers, clip paths, masks) -----------------------

    @staticmethod
    def inherited(elem, attr, default=None):
        """Gradient and pattern attributes are inherited through href."""
        seen = set()
        while elem is not None and elem not in seen:
            seen.add(elem)
            # attrib, not get(): get() rounds transforms to 6 digits
            if elem.attrib.get(attr) is not None:
                return elem.attrib.get(attr)
            elem = elem.href
        return default

    def can_move_paint(self, res):
        name = local(res.tag)
        if name in ("linearGradient", "radialGradient"):
            return True
        if name == "pattern":
            units = self.inherited(res, "patternUnits", "objectBoundingBox")
            content = self.inherited(res, "patternContentUnits", "userSpaceOnUse")
            return (
                units == "userSpaceOnUse"
                and content == "userSpaceOnUse"
                and self.inherited(res, "viewBox") is None
            )
        return False  # mesh gradients, hatches: keep the transform

    def can_move_clip(self, res, node):
        name = local(res.tag)
        if name == "clipPath":
            return res.get("clipPathUnits", "userSpaceOnUse") == "userSpaceOnUse"
        if name == "mask":
            if res.get("maskContentUnits", "userSpaceOnUse") != "userSpaceOnUse":
                return False
            # the region of a bounding box mask is easy for shapes only
            return res.get("maskUnits", "objectBoundingBox") == "userSpaceOnUse" or local(
                node.tag
            ) in SHAPES | {"image"}
        return False

    def new_id(self, prefix):
        return self.svg.get_unique_id(prefix)

    def move_resources(self, node, total, bbox, style=None):
        """Copy the clip path, mask and paint servers of node, transformed by
        total, so they stay where they were drawn."""
        if is_identity(total):
            return
        for prop in ("clip-path", "mask"):
            res = self.style_url(node, prop)
            if res is None:
                continue
            copy = self.transformed_clip(res, total, bbox)
            if prop in node.style:
                own = node.style
                own[prop] = f"url(#{copy.get('id')})"
                node.style = own
            if node.get(prop):
                node.set(prop, f"url(#{copy.get('id')})")
        if style is None:
            return
        own = node.style
        changed = False
        for prop in ("fill", "stroke"):
            res = self.paint_server(style.get(prop))
            if res is None:
                continue
            copy = self.transformed_paint(res, total, bbox)
            if copy is None:
                continue
            value = str(style.get(prop))
            own[prop] = URL_RE.sub(f"url(#{copy.get('id')})", value)
            if node.get(prop) is not None:
                del node.attrib[prop]
            changed = True
        if changed:
            node.style = own

    def transformed_clip(self, res, total, bbox):
        copy = res.duplicate()  # fresh ids for the copy and its children
        inner = total @ Transform(res.attrib.get("transform"))
        if "transform" in copy.attrib:
            del copy.attrib["transform"]
        if local(res.tag) == "mask":
            self.transform_mask_region(copy, total, bbox)
        for child in list(copy):
            self.record(child, inner)
        for child in list(copy):
            self.fuse(child, inner)
        return copy

    def transform_mask_region(self, mask, total, bbox):
        def length(att, default, ref):
            value = mask.get(att, default)
            if value.endswith("%"):
                return float(value[:-1]) / 100 * ref
            return mask.to_dimensionless(value) * (ref if obb else 1)

        obb = mask.get("maskUnits", "objectBoundingBox") != "userSpaceOnUse"
        if obb:
            if not bbox:
                return
            bx, by, bw, bh = bbox
            x = bx + length("x", "-10%", bw)
            y = by + length("y", "-10%", bh)
            w = length("width", "120%", bw)
            h = length("height", "120%", bh)
        else:
            if mask.get("x") is None or mask.get("width") is None:
                # default region is relative to the viewport: leave it
                return
            x = mask.to_dimensionless(mask.get("x"))
            y = mask.to_dimensionless(mask.get("y", "0"))
            w = mask.to_dimensionless(mask.get("width"))
            h = mask.to_dimensionless(mask.get("height", "0"))
        corners = [
            total.apply_to_point(p) for p in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))
        ]
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        mask.set("maskUnits", "userSpaceOnUse")
        mask.set("x", fmt(min(xs)))
        mask.set("y", fmt(min(ys)))
        mask.set("width", fmt(max(xs) - min(xs)))
        mask.set("height", fmt(max(ys) - min(ys)))

    def transformed_paint(self, res, total, bbox):
        name = local(res.tag)
        if name == "pattern":
            # a new pattern that links to the old one for its tiles
            copy = inkex.Pattern()
            copy.set("id", self.new_id("pattern"))
            copy.set("xlink:href", "#" + res.get("id"))
            copy.attrib["patternTransform"] = tstr(
                total @ Transform(self.inherited(res, "patternTransform"))
            )
            res.addnext(copy)
            return copy

        # gradients: a new gradient that links to the old one for its stops
        # and carries every geometric attribute explicitly.
        units = self.inherited(res, "gradientUnits", "objectBoundingBox")
        gtrans = Transform(self.inherited(res, "gradientTransform"))
        if name == "linearGradient":
            copy = inkex.LinearGradient()
            atts = {"x1": "0%", "y1": "0%", "x2": "100%", "y2": "0%"}
        else:
            copy = inkex.RadialGradient()
            atts = {"cx": "50%", "cy": "50%", "r": "50%"}
        values = {k: self.inherited(res, k, d) for k, d in atts.items()}
        if name == "radialGradient":
            values["fx"] = self.inherited(res, "fx", values["cx"])
            values["fy"] = self.inherited(res, "fy", values["cy"])
            fr = self.inherited(res, "fr")
            if fr is not None:
                values["fr"] = fr
        spread = self.inherited(res, "spreadMethod")

        if units == "userSpaceOnUse":
            # percentages are relative to the viewport, which does not change
            new_values = values
            bmat = Transform()
        else:
            if not bbox or bbox[2] <= 0 or bbox[3] <= 0:
                return None
            new_values = {}
            for k, v in values.items():
                v = str(v).strip()
                new_values[k] = fmt(float(v[:-1]) / 100) if v.endswith("%") else v
            bmat = Transform((bbox[2], 0, 0, bbox[3], bbox[0], bbox[1]))

        copy.set("id", self.new_id(name))
        copy.set("xlink:href", "#" + res.get("id"))
        copy.set("gradientUnits", "userSpaceOnUse")
        for k, v in new_values.items():
            copy.set(k, v)
        if spread:
            copy.set("spreadMethod", spread)
        copy.attrib["gradientTransform"] = tstr(total @ bmat @ gtrans)
        res.addnext(copy)
        return copy


if __name__ == "__main__":
    ApplyTransform().run()
