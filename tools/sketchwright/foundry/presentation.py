"""SVG projections and deterministic publication artifacts for Foundry plates."""
from html import escape
from math import pi
from pathlib import Path
import json
import tempfile
from xml.etree import ElementTree as ET

import numpy as np

from build import check_dxf, export_dxf
from foundry.geometry import construct, geometry_checks, reconstruction, specification
from model import Arc, extrema
from verify import TOL

SVG = "http://www.w3.org/2000/svg"


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def profile_bounds(features, profiles):
    axes = extrema([features[name] for name in profiles["outer"]])
    return np.array([axes[0][0][0], axes[1][0][1]]), np.array([axes[0][1][0], axes[1][1][1]])


def projection(origin, scale):
    def project(point):
        return np.asarray(origin) + scale * np.asarray(point) * [1, -1]
    return project


def coords(point):
    return " ".join(f"{v:.6f}" for v in point)


def body(features, profiles, project, scale):
    def path(loop):
        commands = ["M " + coords(project(features[loop[0]].start))]
        for name in loop:
            edge = features[name]
            parts = []
            if isinstance(edge, Arc):
                parts = [(edge.point(.5), pi), (edge.end, pi)] if abs(edge.sweep) > 6.28 else [(edge.end, edge.sweep)]
            if parts:
                radius = f"{edge.radius * scale:.6f}"
                commands.extend(f"A {radius} {radius} 0 {int(abs(sweep) > pi)} {int(sweep < 0)} {coords(project(end))}"
                                for end, sweep in parts)
            else:
                commands.append("L " + coords(project(edge.end)))
        return " ".join([*commands, "Z"])

    loops = [loop for key, loop in profiles.items() if key != "holes"]
    loops.extend([hole] for hole in profiles["holes"])
    return '<path class="part" fill-rule="evenodd" d="' + " ".join(map(path, loops)) + '"/>'


def preview(features, profiles, scale):
    low, high = profile_bounds(features, profiles)
    x, y = (low + high) / 2
    project = projection([140 - scale * x, 103 + scale * y], scale)
    part = body(features, profiles, project, scale)
    return (f'<svg xmlns="{SVG}" viewBox="0 0 280 206" role="img" aria-label="Candidate profile">'
            '<style>.part{fill:#dbe8e9;stroke:#193641;stroke-width:2.1;stroke-linejoin:round}</style>'
            f'{part}</svg>')


def text(x, y, value, css="", attrs=""):
    return f'<text x="{x:.3f}" y="{y:.3f}" class="{css}" {attrs}>{escape(str(value))}</text>'


def line(a, b, css):
    return f'<path class="{css}" d="M {coords(a)} L {coords(b)}"/>'


def number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def drawing(spec, features, profiles):
    low, high = profile_bounds(features, profiles)
    low, high = np.minimum(low, 0), np.maximum(high, 0)
    midpoint = (low + high) / 2
    scale = min(535 / max(high[0] - low[0], 1), 560 / max(high[1] - low[1], 1))
    project = projection([335 - scale * midpoint[0], 413 + scale * midpoint[1]], scale)
    part = body(features, profiles, project, scale)
    points = spec["construction"]
    driving = spec["driving"]
    origin = project([0, 0])
    axes = []
    if 34 < origin[0] < 640:
        axes.append(line([origin[0], 100], [origin[0], 747], "guide"))
    if 100 < origin[1] < 747:
        axes.append(line([34, origin[1]], [640, origin[1]], "guide"))
    guides = list(axes)
    marks, table, boxes = [], [], []
    mark_positions = {key: project(p) for key, p in points.items()}
    for group, loop in profiles.items():
        if group == "outer" or group.startswith("window_"):
            polygon = [edge.removesuffix("-side") for edge in loop if edge.endswith("-side")]
            guides.extend(line(mark_positions[a], mark_positions[b], "guide")
                          for a, b in zip(polygon, polygon[1:] + polygon[:1]))
        if group.startswith("slot_"):
            prefix = "S" + group.split("_")[1]
            guides.append(line(mark_positions[prefix + "A"], mark_positions[prefix + "B"], "guide"))

    if 34 < origin[0] < 640:
        marks.append(text(origin[0] + 5, 98, "Y", "tag"))
    if 100 < origin[1] < 747:
        marks.append(text(636, origin[1] - 6, "X", "tag"))
    if min(np.linalg.norm(p - origin) for p in mark_positions.values()) > 25:
        x, y = origin + [6, 16]
        boxes.append((x - 3, y - 14, x + 27, y + 4))
        marks.append(text(x, y, "0,0", "tag"))
    for label, p in mark_positions.items():
        marks.extend((line(p + [-4, 0], p + [4, 0], "leader"), line(p + [0, -4], p + [0, 4], "leader")))
        base_direction = p - np.array([335, 413])
        lift = -1 if base_direction[1] < 0 else 1
        side = -1 if base_direction[0] < 0 else 1
        width = len(label) * 8 + 5
        clearance = driving.get(label + ".D", 0) * scale / 2
        horizontal = (11, -14, 28, -36, 52, -56)
        options = [(side * np.copysign(abs(step) + clearance, step), lift * rise)
                   for step in horizontal for rise in (9, -14, 23, -30, 39, -51, 68, -73)]
        for dx, dy in options:
            x = p[0] + dx - (width if dx < 0 else 0)
            y = p[1] + dy
            box = (x - 3, y - 14, x + width, y + 4)
            if box[0] < 22 or box[2] > 642 or box[1] < 78 or box[3] > 780:
                continue
            if any(box[0] < other[2] and box[2] > other[0] and box[1] < other[3] and box[3] > other[1]
                   for other in boxes):
                continue
            if any(box[0] <= q[0] <= box[2] and box[1] <= q[1] <= box[3]
                   for name, q in mark_positions.items() if name != label):
                continue
            boxes.append(box)
            marks.append(line(p, [x if dx > 0 else x + width, y - 5], "leader"))
            marks.append(text(x, y, label, "tag"))
            break
        else:
            raise ValueError("datum labels are too crowded to draw clearly")

    rows = list(points)
    columns = 2 if len(rows) > 29 else 1
    row_count = (len(rows) + columns - 1) // columns
    table_x = 672
    table_width = 400
    for column in range(columns):
        start_x = table_x + column * table_width / columns
        cell_width = table_width / columns
        xs = [start_x + cell_width * fraction for fraction in (.06, .34, .55, .75)]
        table.extend(text(x, 126, heading, "head") for x, heading in zip(xs, ("Datum", "X", "Y", "Size")))
        for index, label in enumerate(rows[column * row_count:(column + 1) * row_count]):
            y = 151 + index * 21
            if index % 2 == 0:
                table.append(f'<rect x="{start_x:.2f}" y="{y - 15}" width="{cell_width}" height="21" fill="#eef4f5"/>')
            table.append(text(xs[0], y, label, "head"))
            for x, field in zip(xs[1:], ("X", "Y")):
                key = f"{label}.{field}"
                table.append(text(x, y, number(driving[key]), "value", f'data-driving="{key}"'))
            key = (label[:-1] if label.startswith("S") else label) + (".D" if label.startswith("H") else ".R")
            if key in driving:
                prefix = "Ø" if key.endswith(".D") else "R"
                table.append(text(xs[3], y, prefix + number(driving[key]), "value", f'data-driving="{key}"'))
    footer_y = max(811, 173 + 21 * row_count)
    height = footer_y + 62
    y2, y3 = footer_y + 19, footer_y + 38
    notes = (text(35, footer_y, "Millimeters · X right, Y up · Blank size at a polygon vertex means a sharp corner.", "note")
             + text(35, y2, "Join each P or W group in order and close it. Retain the minor tangent fillet nearest each original corner.", "note")
             + (text(35, y3, "Each slot uses exterior common tangents and outward semicircles at the tabulated centers.", "note")
                if any(name.startswith("slot_") for name in profiles) else ""))
    return f'''<svg xmlns="{SVG}" viewBox="0 0 1100 {height}" role="img" aria-labelledby="drawing-title">
<title id="drawing-title">{escape(spec["id"] + " " + spec["title"])}</title>
<style>
.part{{fill:#edf4f3;stroke:#172c3a;stroke-width:2.6;stroke-linejoin:round}}
.guide,.leader{{fill:none;stroke:#398099;stroke-width:1}}
.guide{{stroke-dasharray:6 4;opacity:.7}}.leader{{opacity:.7}}
text{{font-family:system-ui,sans-serif;fill:#284c60}}.tag{{font-size:13px;font-weight:650;paint-order:stroke;stroke:white;stroke-width:3.6}}
.head,.value,.note{{font-size:13px}}.head{{font-weight:650}}.value{{font-variant-numeric:tabular-nums}}
.title{{font-weight:700;font-size:20px}}.kicker{{font-size:12px;letter-spacing:.07em}}
</style>
<rect width="1100" height="{height}" fill="white"/>
{part}
<g id="construction" visibility="hidden">{"".join(guides)}</g>
<g id="dimensions">
{text(35, 38, spec["id"] + "  /  PLAN VIEW", "kicker")}
{text(35, 63, spec["title"], "title")}
{text(672, 94, "DRIVING ORDINATES · mm", "kicker")}
{"".join(axes + marks + table)}{notes}
</g></svg>
'''


def audit_drawing(spec, svg):
    seen = {}
    root = ET.fromstring(svg)
    for node in root.iter(f"{{{SVG}}}text"):
        if key := node.get("data-driving"):
            value = float(node.text.lstrip("RØ"))
            if key in seen and seen[key] != value:
                raise ValueError(f"contradictory printed value at {key}")
            seen[key] = value
    if set(seen) != set(spec["driving"]):
        raise ValueError("the drawing does not cover every driving dimension")
    residual = max(abs(value - spec["driving"][key]) for key, value in seen.items())
    if residual > TOL:
        raise ValueError("dimension text disagrees with source")
    return residual


def develop(candidate, difficulty, lesson, exercise_id, output, progress):
    progress("Geometry development")
    features, profiles, pairs = construct(candidate)
    progress("Dimensional specification")
    spec = specification(candidate, exercise_id, difficulty, lesson, profiles, pairs)
    progress("Constraint reconstruction")
    constraints = reconstruction(spec, features)
    progress("Verification")
    geometry = geometry_checks(spec, features, pairs)
    if geometry["minimum_boundary_gap_mm"] < .4:
        raise ValueError("material clearance is under 0.4 mm")
    progress("Technical drawing generation")
    svg = drawing(spec, features, profiles)
    dim_error = audit_drawing(spec, svg)
    output.mkdir(mode=0o755)
    (output / "drawing.svg").write_text(svg)
    dxf = output / "reference.dxf"
    export_dxf(spec, features, dxf)
    dxf_result = check_dxf(spec, features, dxf)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        repeated, loops, _ = construct(candidate)
        compare = Path(temp) / "reference.dxf"
        export_dxf(spec, repeated, compare)
        if drawing(spec, repeated, loops) != svg or compare.read_bytes() != dxf.read_bytes():
            raise ValueError("drawing or DXF failed deterministic regeneration")
    report = {"geometry": geometry, "constraints": constraints, "dimensions": len(spec["driving"]),
              "max_driving_dimension_residual_mm": dim_error, "dxf": dxf_result,
              "deterministic_svg_and_dxf": True, "candidate_geometry_preserved": True}
    dump(output / "exercise.json", spec)
    dump(output / "verification.json", report)
    return spec, report
