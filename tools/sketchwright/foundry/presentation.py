"""SVG projections and deterministic publication artifacts for Foundry plates."""
from math import pi
from pathlib import Path
import json
import tempfile

import numpy as np

from build import check_dxf, export_dxf
from foundry.geometry import construct, geometry_checks, reconstruction, specification
from model import Arc, extrema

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


def prepare_drawing(spec, features, profiles):
    from foundry.dimension_svg import engineering_drawing
    svg, plan, report = engineering_drawing(spec, features, profiles, body)
    spec["dimension_plan"] = plan
    kinds = {item["kind"] for item in plan["dimensions"]}
    relations = {item["kind"] for item in plan["relations"]}
    skills = ["Engineering dimensions"]
    if "angle" in kinds:
        skills.append("Inclined edges")
    if "equal-vector" in relations:
        skills.append("Parallelism and equality")
    if relations & {"center-x", "center-y"}:
        skills.append("Symmetry")
    if "radius" in kinds:
        skills.append("Tangency and fillets")
    if "diameter" in kinds:
        skills.append("Hole location")
    spec["skills"] = skills
    spec["instructions"] = [
        ["Lay out the profile", "Use the datum identified on the sheet. Locate the untrimmed corners from the outer profile dimensions and relationship notes. Close the contour before adding tangent fillets."],
        ["Locate the interior features", "Use the hole and interior feature view for center locations, diameter callouts, windows and slots. The size notes identify all members of repeated callouts."],
        ["Apply the relationships", "Where the sheet specifies symmetry, equality or common axes, apply those constraints once. Parenthesized overall dimensions are references."],
        ["Practice focus", spec["lesson"]],
    ]
    return svg, report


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
    svg, printed = prepare_drawing(spec, features, profiles)
    output.mkdir(mode=0o755)
    (output / "drawing.svg").write_text(svg)
    dxf = output / "reference.dxf"
    export_dxf(spec, features, dxf)
    dxf_result = check_dxf(spec, features, dxf)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        repeated, loops, _ = construct(candidate)
        compare = Path(temp) / "reference.dxf"
        export_dxf(spec, repeated, compare)
        repeated_svg, repeated_report = prepare_drawing(spec, repeated, loops)
        if (repeated_svg != svg or repeated_report != printed
                or compare.read_bytes() != dxf.read_bytes()):
            raise ValueError("drawing or DXF failed deterministic regeneration")
    report = {"geometry": geometry, "constraints": constraints, "dimensions": printed["driving_callouts"],
              "published_drawing": printed, "dxf": dxf_result,
              "deterministic_svg_and_dxf": True, "candidate_geometry_preserved": True}
    dump(output / "exercise.json", spec)
    dump(output / "verification.json", report)
    return spec, report
