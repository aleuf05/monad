"""Projection of SW-001 geometry and annotation specifications into SVG."""
from html import escape
from math import degrees, pi, radians, tau

import numpy as np

from model import Arc, bearing, direction, extrema, right, unit

SCALE = 7.4
VIEWBOX = "0 0 1100 880"


def project(p):
    return np.array([244 + SCALE * p[0], 574 - SCALE * p[1]])


def xy(p):
    return " ".join(f"{value:.6f}" for value in project(p))


def line(a, b, css=""):
    x1, y1 = project(a)
    x2, y2 = project(b)
    return (f'<line class="{css}" x1="{x1:.6f}" y1="{y1:.6f}" '
            f'x2="{x2:.6f}" y2="{y2:.6f}"/>')


def label(p, value, css="", anchor="middle"):
    x, y = project(p)
    return (f'<text class="{css}" x="{x:.6f}" y="{y:.6f}" '
            f'text-anchor="{anchor}">{escape(value)}</text>')


def arc_command(edge):
    return (f"A {edge.radius * SCALE:.6f} {edge.radius * SCALE:.6f} 0 "
            f"{int(abs(edge.sweep) > pi)} {int(edge.sweep < 0)} {xy(edge.end)}")


def path(edges):
    commands = [f"M {xy(edges[0].start)}"]
    for edge in edges:
        commands.append(arc_command(edge) if isinstance(edge, Arc) else f"L {xy(edge.end)}")
    return " ".join([*commands, "Z"])


def circle(center, radius, css=""):
    x, y = project(center)
    return f'<circle class="{css}" cx="{x:.6f}" cy="{y:.6f}" r="{radius * SCALE:.6f}"/>'


def dimension(a, b, axis, offset, text):
    a, b = (np.array(p, dtype=float) for p in sorted((a, b), key=lambda p: p[axis]))
    other = 1 - axis
    extensions = []
    tips = []
    for point in (a, b):
        tip = point.copy()
        tip[other] = offset
        sign = 1 if offset > point[other] else -1
        start, end = point.copy(), tip.copy()
        start[other] += sign * 1.3
        end[other] += sign * 1.1
        extensions.append(line(start, end, "extension"))
        tips.append(tip)
    middle = sum(tips) / 2
    if axis == 0:
        caption = label(middle + [0, 1.1], text, "dim-text")
    else:
        caption = label(middle + [1.15, -.6], text, "dim-text", "start")
    return "".join(extensions) + line(*tips, "dimension") + caption


def annotation_values(spec, points, features):
    outer = extrema([features[name] for name in spec["profiles"]["outer"]])
    for a in spec["annotations"]:
        kind = a["kind"]
        if kind in ("horizontal", "vertical"):
            axis = int(kind == "vertical")
            yield abs(points[a["to"]][axis] - points[a["from"]][axis])
        elif kind == "linear":
            yield np.linalg.norm(points[a["to"]] - points[a["from"]])
        elif kind in ("radius", "diameter"):
            yield features[a["feature"]].radius * (2 if kind == "diameter" else 1)
        elif kind == "ordinate":
            yield (points[a["point"]] - points["A"])[a["axis"]]
        elif kind == "envelope":
            axis = a["axis"]
            yield outer[axis][1][axis] - outer[axis][0][axis]
        elif kind == "angular":
            first, last = (points[name] - points[a["vertex"]] for name in a["rays"])
            yield degrees(np.arctan2(abs(first[0] * last[1] - first[1] * last[0]), first @ last))


def format_dimension(a, value, reference):
    kind = a["kind"]
    text = a.get("prefix", "") + {"radius": "R", "diameter": "⌀"}.get(kind, "")
    text += f"{value:.2f}".rstrip("0").rstrip(".") + ("°" if kind == "angular" else "")
    return f"({text})" if reference else text


def render(spec, points, features):
    profiles = spec["profiles"]
    outline = path([features[name] for name in profiles["outer"]])
    cutout = path([features[name] for name in profiles["cutout"]])
    holes = [features[name] for name in profiles["holes"]]
    hole_paths = []
    for hole in holes:
        first = Arc(hole.center, hole.radius, 0, pi)
        last = Arc(hole.center, hole.radius, pi, pi)
        hole_paths.append(path([first, last]))
    geometry = '<path class="part" fill-rule="evenodd" d="' + " ".join([outline, cutout, *hole_paths]) + '"/>'
    construction = [circle(points[name], features["lobe_A"].radius, "guide") for name in ("A", "B", "C", "T")]
    construction.extend([line((-15, 0), (89, 0), "centerline"),
                         line(points["B"], points["T"], "centerline"),
                         line(points["A"], points["O"], "guide"),
                         line(points["B"], points["O"], "guide")])
    for first, last in (("P", "Q"), ("Q", "S"), ("S", "P")):
        construction.append(line(points[first], points[last], "guide"))
    construction.append(label(points["O"] + [0, -2], "O", "guide-text"))
    construction.extend(line(points["O"] + direction(i * pi / 2) * .6,
                             points["O"] + direction(i * pi / 2) * 1.4, "centerline") for i in range(4))
    datums = []
    for name in ("A", "B", "C", "T", "P", "Q", "S"):
        p = points[name]
        datums.extend([line(p - [1.25, 0], p + [1.25, 0], "centerline"),
                       line(p - [0, 1.25], p + [0, 1.25], "centerline"),
                       label(p + [-1.7, -.9], name, "datum", "end")])
    outer = extrema([features[name] for name in profiles["outer"]])
    annotations, table = [], {}
    for a, value in zip(spec["annotations"], annotation_values(spec, points, features)):
        key, kind = a["parameter"], a["kind"]
        caption = format_dimension(a, value, key in spec["reference"])
        if kind in ("horizontal", "vertical"):
            axis = int(kind == "vertical")
            markup = dimension(points[a["from"]], points[a["to"]], axis, a["offset"], caption)
        elif kind == "linear":
            start, end = (points[a[name]] for name in ("from", "to"))
            normal = unit(right(end - start))
            offset = normal * a["offset"]
            first, last = start + offset, end + offset
            markup = line(start, first, "extension") + line(end, last, "extension")
            markup += line(first, last, "dimension") + label((first + last) / 2 + [0, 1.1], caption, "dim-text")
        elif kind == "envelope":
            axis = a["axis"]
            markup = dimension(*outer[axis], axis, a["offset"], caption)
        elif kind in ("radius", "diameter"):
            edge = features[a["feature"]]
            angle = radians(a["angle"])
            assert edge.includes(angle)
            tip = edge.center + edge.radius * direction(angle)
            elbow = np.array(a["label"], dtype=float)
            tail = elbow + [9, 0]
            markup = line(tail, elbow, "extension") + line(elbow, tip, "leader")
            markup += label(elbow + [1, 1.1], caption, "dim-text", "start")
        elif kind == "angular":
            vertex = points[a["vertex"]]
            first, last = (bearing(points[name] - vertex) for name in a["rays"])
            angular = Arc(vertex, a["offset"], first, (last - first) % tau)
            markup = line(vertex, angular.start, "extension") + line(vertex, angular.end, "extension")
            markup += f'<path class="angular" d="M {xy(angular.start)} {arc_command(angular)}"/>'
            markup += label(vertex + direction((first + last) / 2) * (a["offset"] + 4), caption, "dim-text")
        else:
            table[key] = caption
            continue
        annotations.append(f'<g data-dimension="{key}">{markup}</g>')

    rows = [("P", "cut_left_x", "cut_base_y"), ("Q", "cut_right_x", "cut_base_y"),
            ("S", "cut_tip_x", "cut_tip_y")]
    ordinate = ['<rect x="767" y="104" width="196" height="137" rx="5" class="table"/>',
                '<text x="783" y="126" class="table-title">CUTOUT ORDINATES · mm</text>',
                '<text x="865" y="148" class="table-head">X</text><text x="930" y="148" class="table-head">Y</text>']
    for i, (name, x, y) in enumerate(rows):
        row = 171 + i * 25
        ordinate.append(f'<text x="784" y="{row}" class="datum">{name}</text>')
        for position, key in ((865, x), (930, y)):
            ordinate.append(f'<text x="{position}" y="{row}" text-anchor="middle" class="dim-text" data-dimension="{key}">{table[key]}</text>')
    notes = ('<text x="66" y="816" class="sheet-note">A = origin · AB and PQ horizontal · BT vertical · holes concentric at A, B, C · ( ) reference</text>'
             '<text x="66" y="838" class="sheet-note">B→T→C→A: right-hand external tangents, outer arcs counterclockwise between contacts · P/Q/S: interior minor fillets</text>'
             '<text x="66" y="860" class="sheet-note">Relief circle externally tangent to A and B lobes, center below AB, upper minor arc retained · all linear dimensions in mm</text>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="{VIEWBOX}" role="img" aria-labelledby="drawing-title">
<title id="drawing-title">{escape(spec["id"] + " " + spec["title"])}</title>
<style>
.part{{fill:#f4f7fb;stroke:#17263a;stroke-width:2.6;stroke-linejoin:round}}
.extension,.dimension,.leader,.angular,.centerline,.guide{{stroke:#587b9c;stroke-width:1;fill:none}}
.dimension,.angular{{marker-start:url(#arrow);marker-end:url(#arrow)}}
.leader{{marker-end:url(#arrow)}}.centerline{{stroke-dasharray:8 3 2 3}}.guide{{stroke-dasharray:5 5;opacity:.65}}
text{{font-family:system-ui,sans-serif}}.dim-text,.datum,.guide-text,.table-head{{fill:#1f5683;font-size:15px;font-weight:600}}
.dim-text,.datum,.guide-text{{paint-order:stroke;stroke:white;stroke-width:3px;stroke-linejoin:round}}
.guide-text,.sheet-note,.table-title,.table-head{{font-size:13px}}.sheet-note,.table-title{{fill:#3d526c}}
.table-title{{font-weight:680}}.table-head{{text-anchor:middle}}.table{{fill:#f7faff;stroke:#dce6f1}}
</style>
<defs><marker id="arrow" viewBox="0 0 8 6" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto-start-reverse">
<path d="M 0 0 L 8 3 L 0 6 L 2.5 3 Z" fill="#416a8c"/></marker></defs>
<rect width="1100" height="880" fill="white"/>
{geometry}
<g id="construction" visibility="hidden">{"".join(construction)}</g>
<g id="dimensions">{"".join(datums + annotations + ordinate)}{notes}</g>
</svg>
'''
