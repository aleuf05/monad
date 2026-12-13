"""Dimension plans and reconstruction from the printed engineering sheet."""
from dataclasses import dataclass, field
from math import atan2, cos, degrees, radians, sin
from xml.etree import ElementTree as ET

import numpy as np

from verify import TOL


@dataclass
class Plan:
    origin: str
    dimensions: list = field(default_factory=list)
    relations: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    def dimension(self, kind, a, b=None, *, view="profile", **hint):
        record = {"id": f"D{len(self.dimensions) + 1}", "kind": kind, "a": a, "view": view}
        if b is not None:
            record["b"] = b
        record.update(hint)
        self.dimensions.append(record)

    def relation(self, kind, *points):
        self.relations.append({"kind": kind, "points": points})

    def json(self):
        return {"origin": self.origin, "dimensions": self.dimensions,
                "relations": self.relations, "notes": self.notes}


def point_names(spec, loop):
    return [name.removesuffix("-side") for name in spec["profiles"][loop] if name.endswith("-side")]


def dims_for_loop(plan, points, names, view):
    for a, b in zip(names, names[1:]):
        dx, dy = points[b] - points[a]
        if abs(dx) < TOL:
            plan.relation("same-x", a, b)
            plan.dimension("vertical", a, b, view=view)
        elif abs(dy) < TOL:
            plan.relation("same-y", a, b)
            plan.dimension("horizontal", a, b, view=view)
        else:
            plan.dimension("aligned", a, b, view=view)
            plan.dimension("angle", a, b, view=view)


def locate(plan, points, a, b, view, *, lateral=None, vertical=None):
    x, y = points[b] - points[a]
    if abs(x) < TOL:
        plan.relation("same-x", a, b)
    else:
        plan.dimension("horizontal", a, b, view=view, side=lateral)
    if abs(y) < TOL:
        plan.relation("same-y", a, b)
    else:
        plan.dimension("vertical", a, b, view=view, side=vertical)


def crank(plan, points):
    for a, b, side in (("P1", "P2", "bottom"), ("P3", "P4", "bottom"), ("P6", "P7", "top")):
        plan.relation("same-y", a, b)
        plan.dimension("horizontal", a, b, side=side)
    plan.dimension("aligned", "P2", "P3", flip=1)
    plan.dimension("angle", "P2", "P3")
    plan.dimension("horizontal", "P4", "P5", side="top")
    plan.dimension("vertical", "P4", "P5", side="right")
    plan.dimension("vertical", "P5", "P6", side="right")
    plan.relation("same-x", "P4", "P6")
    plan.relation("equal-vector", "P8", "P7", "P2", "P3")
    plan.relation("equal-vector", "P9", "P8", "P1", "P2")
    plan.relation("same-x", "P10", "P1")
    plan.dimension("angle", "P10", "P9", flip=-1)
    plan.notes.extend([
        "Lay out the lower arm and the nose first. Use the paired sides to close the upper arm.",
    ])
    for a, b, side in (("P1", "H1", "left"), ("H1", "H2", "left"), ("H2", "H3", "right")):
        locate(plan, points, a, b, "features", vertical=side)


def cross(plan):
    plan.origin = "H1"
    axes = [
        ("P10", "P5", "horizontal", "top"), ("P2", "P7", "vertical", "right"),
        ("P8", "P7", "horizontal", "top"), ("P4", "P5", "vertical", "right"),
        ("H4", "H5", "horizontal", "top"), ("H2", "H3", "vertical", "right"),
    ]
    for a, b, kind, side in axes:
        plan.dimension(kind, a, b, view="features" if a.startswith("H") else "profile", side=side)
    for group in (("P1","P12","P9","P8"), ("P2","P3","P6","P7"), ("P4","P5"), ("P10","P11"),
                  ("H1","H2","H3")):
        for p in group[1:]:
            plan.relation("same-x", group[0], p)
    for group in (("P1","P2"), ("P3","P4","P11","P12"), ("P5","P6","P9","P10"), ("P7","P8"),
                  ("H1","H4","H5")):
        for p in group[1:]:
            plan.relation("same-y", group[0], p)
    for a, b in (("P8","P7"), ("P10","P5"), ("H4","H5")):
        plan.relation("center-x", a, b, "H1")
    for a, b in (("P2","P7"), ("P4","P5"), ("H2","H3")):
        plan.relation("center-y", a, b, "H1")
    plan.notes.extend([
        "Both outline and hole pattern are symmetric about the two centerlines through H1.",
        "The outline is orthogonal. The two arm widths and overall spans apply to the unfilleted outline.",
        "H2/H3 lie on the vertical centerline. H4/H5 lie on the horizontal centerline.",
    ])


def make_plan(spec, features):
    points = {name: np.asarray(p, dtype=float) for name, p in spec["construction"].items()}
    plan = Plan("P1")
    outer = point_names(spec, "outer")
    if spec["id"] == "SW-007" and len(outer) == 10 and len(spec["profiles"]["holes"]) == 3:
        crank(plan, points)
    elif spec["id"] == "SW-002" and len(outer) == 12 and len(spec["profiles"]["holes"]) == 5:
        cross(plan)
    else:
        dims_for_loop(plan, points, outer, "profile")
        previous = plan.origin
        for name in spec["profiles"]["holes"]:
            locate(plan, points, previous, name, "features")
            previous = name
    for group in spec["profiles"]:
        if group.startswith("window_"):
            names = point_names(spec, group)
            locate(plan, points, min(outer, key=lambda p: np.linalg.norm(points[p] - points[names[0]])),
                   names[0], "features")
            dims_for_loop(plan, points, names, "features")
        if group.startswith("slot_"):
            prefix = "S" + group.split("_")[1]
            a, b = prefix + "A", prefix + "B"
            choices = outer + spec["profiles"]["holes"]
            locate(plan, points, min(choices, key=lambda p: np.linalg.norm(points[p] - points[a])), a, "features")
            if np.all(np.abs(points[b] - points[a]) > TOL):
                plan.dimension("aligned", a, b, view="features")
                plan.dimension("angle", a, b, view="features")
            else:
                locate(plan, points, a, b, "features")
    groups = {}
    for name, rule in spec["primitives"].items():
        if rule[0] == "line":
            continue
        kind = "diameter" if rule[0] == "circle" else "radius"
        view = "profile" if name.startswith("P") else "features"
        groups.setdefault((kind, view, spec["driving"][rule[1]]), []).append(name)
    for (kind, view, _), members in groups.items():
        anchor = "P8-fillet" if spec["id"] == "SW-007" and "P8-fillet" in members else members[0]
        plan.dimension(kind, anchor, view=view, members=members)
    for axis in (0, 1):
        plan.dimension("overall", "outer", axis=axis, reference=True, view="profile")
    return plan


def measurement(dim, points, features, extrema):
    kind = dim["kind"]
    if kind in ("radius", "diameter"):
        return features[dim["a"]].radius * (2 if kind == "diameter" else 1)
    if kind == "overall":
        axis = dim["axis"]
        return extrema[axis][1][axis] - extrema[axis][0][axis]
    delta = points[dim["b"]] - points[dim["a"]]
    if kind == "horizontal":
        return abs(delta[0])
    if kind == "vertical":
        return abs(delta[1])
    if kind == "aligned":
        return np.linalg.norm(delta)
    # Acute angle to the horizontal ray pointing toward the endpoint.
    return degrees(atan2(abs(delta[1]), abs(delta[0])))


def relationship_text(rule):
    mode, p = rule["kind"], rule["points"]
    if mode == "same-x":
        return f"{p[0]} and {p[1]} lie on the same vertical."
    if mode == "same-y":
        return f"{p[0]} and {p[1]} lie on the same horizontal."
    if mode == "equal-vector":
        return f"{p[0]}→{p[1]} and {p[2]}→{p[3]} are parallel, equal and in the same direction."
    axis = "vertical" if mode == "center-x" else "horizontal"
    return f"{p[0]} and {p[1]} are symmetric in {p[2]}'s {axis} centerline (along the measured axis)."


def verify_printed(spec, plan, features, svg, extrema):
    """Solve supports with SVG label values and the published relationship rules."""
    from foundry.geometry import reconstruction
    from copy import deepcopy

    points = {name: np.asarray(p, dtype=float) for name, p in spec["construction"].items()}
    root = ET.fromstring(svg)
    printed = {node.get("data-dimension"): node.text for node in root.iter() if node.get("data-dimension")}
    if set(printed) != {item["id"] for item in plan.dimensions}:
        raise ValueError("dimension labels missing from the drawing")
    drawn_views = {
        view.get("data-view"): {node.get("data-datum"): np.array([float(node.get("cx")), -float(node.get("cy"))])
                                for node in view if node.get("data-datum")}
        for view in root.iter() if view.get("data-view")
    }
    sizes_shown = {node.get("data-size-note"): "".join(node.itertext()).strip()
                   for node in root.iter() if node.get("data-size-note")}
    notes = {node.get("data-relation"): "".join(node.itertext()).strip()
             for node in root.iter() if node.get("data-relation")}
    if notes != {str(i): relationship_text(rule) for i, rule in enumerate(plan.relations)}:
        raise ValueError("relationship notes for the reconstruction are missing from the drawing")

    point_index = {name: i for i, name in enumerate(points)}
    rows, values, sizes = [], [], {}

    def equation(terms, value=0):
        row = np.zeros(len(points) * 2)
        for point, axis, coefficient in terms:
            row[point_index[point] * 2 + axis] += coefficient
        rows.append(row)
        values.append(value)

    for axis in (0, 1):
        equation([(plan.origin, axis, 1)])
    for rule in plan.relations:
        mode, (a, b, *rest) = rule["kind"], rule["points"]
        if mode.startswith("same"):
            axis = int(mode.endswith("y"))
            equation([(b, axis, 1), (a, axis, -1)])
        elif mode.startswith("center"):
            axis = int(mode.endswith("y"))
            equation([(a, axis, 1), (b, axis, 1), (rest[0], axis, -2)])
        elif mode == "equal-vector":
            for axis in (0, 1):
                equation([(b, axis, 1), (a, axis, -1), (rest[1], axis, -1), (rest[0], axis, 1)])
    errors = []
    for dim in plan.dimensions:
        kind, a = dim["kind"], dim["a"]
        token = printed[dim["id"]].split(" × ")[-1].strip("()RØ° ")
        value = float(token)
        error = abs(value - measurement(dim, points, features, extrema))
        if dim.get("reference"):
            if error > .005001:
                raise ValueError("printed overall dimension disagrees with the profile")
            continue
        errors.append(error)
        if kind in ("radius", "diameter"):
            expected = len(dim["members"])
            prefix = printed[dim["id"]].split(" × ")
            if (expected > 1 and (len(prefix) != 2 or int(prefix[0]) != expected)):
                raise ValueError("repeated size count disagrees with the drawing")
            members = [m.removesuffix("-fillet").replace("-cap-"," cap ") for m in dim["members"]]
            if sizes_shown.get(dim["id"]) != f"{printed[dim['id']]} applies to {', '.join(members)}.":
                raise ValueError("the sheet omits a size callout's feature assignments")
            for member in dim["members"]:
                key = spec["primitives"][member][1]
                if key in sizes and sizes[key] != value:
                    raise ValueError("contradictory repeated sizes")
                sizes[key] = value
            continue
        b = dim["b"]
        # The endpoints and quadrant are explicit in the drawing's arrows.
        drawn = drawn_views[dim["view"]]
        delta = drawn[b] - drawn[a]
        sx, sy = np.sign(delta)
        if kind in ("horizontal", "vertical"):
            axis = int(kind == "vertical")
            equation([(b, axis, 1), (a, axis, -1)], value * np.sign(delta[axis]))
        elif kind == "angle":
            ux, uy = sx * cos(radians(value)), sy * sin(radians(value))
            equation([(b, 0, -uy), (a, 0, uy), (b, 1, ux), (a, 1, -ux)])
        elif kind == "aligned":
            angle = next(d for d in plan.dimensions if d["kind"] == "angle" and d["a"] == a and d["b"] == b)
            theta = radians(float(printed[angle["id"]].rstrip("°")))
            ux, uy = sx * cos(theta), sy * sin(theta)
            equation([(b, 0, ux), (a, 0, -ux), (b, 1, uy), (a, 1, -uy)], value)
    solved, _, rank, _ = np.linalg.lstsq(rows, values, rcond=None)
    residual = float(np.max(np.abs(np.asarray(rows) @ solved - values)))
    coords = solved.reshape(-1, 2) + points[plan.origin]
    mismatch = max(float(np.linalg.norm(coords[i] - points[name])) for name, i in point_index.items())
    required_sizes = {rule[1] for rule in spec["primitives"].values() if rule[0] != "line"}
    if rank != solved.size or max(mismatch, residual, *errors) >= TOL or sizes.keys() != required_sizes:
        raise ValueError(f"published drawing failed reconstruction (rank {rank}/{solved.size}, error {mismatch:.7g} mm)")
    # Carry the solved supports through the existing independent fillet, circle
    # and slot reconstruction. Geometry comparison stays against the exact model.
    rebuilt = deepcopy(spec)
    for name, index in point_index.items():
        rebuilt["driving"][name + ".X"], rebuilt["driving"][name + ".Y"] = coords[index]
    rebuilt["driving"].update(sizes)
    geometry = reconstruction(rebuilt, features)
    return {"method": "Printed SVG dimensions and visible geometric relationships",
            "driving_callouts": len(errors), "reference_callouts": sum(bool(d.get("reference")) for d in plan.dimensions),
            "rank": int(rank), "unknowns": int(solved.size), "equations": len(rows),
            "remaining_dof": int(solved.size - rank), "max_dimension_error": float(max(errors)),
            "max_support_residual_mm": max(residual, mismatch),
            "max_geometry_residual_mm": geometry["max_geometry_residual_mm"]}
