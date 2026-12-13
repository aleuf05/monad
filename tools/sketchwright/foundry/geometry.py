"""Exact coordinate-driven plates, rounded polygons, bores and capsule slots."""
from collections import OrderedDict
from math import atan2, tau

import numpy as np
from scipy.optimize import least_squares

from model import Arc, Line, arc, right, unit
from verify import TOL, topology


def xy(record):
    return np.array([record["x"], record["y"]], dtype=float)


def bounded(value, minimum, maximum):
    if type(value) not in (int, float) or not minimum <= value <= maximum or round(value, 2) != value:
        raise ValueError("coordinates and radii must be finite and use at most two decimals")
    return value


def validate_candidate(candidate):
    for key, maximum in (("title", 70), ("intent", 160), ("features", 120)):
        if not isinstance(candidate[key], str) or not 2 <= len(candidate[key]) <= maximum:
            raise ValueError(f"invalid {key} length")
    if not (3 <= len(candidate["outline"]) <= 24 and len(candidate["holes"]) <= 8
            and len(candidate["slots"]) <= 4 and len(candidate["windows"]) <= 3):
        raise ValueError("feature count is outside the plate grammar")
    if not any(candidate[key] for key in ("holes", "slots", "windows")):
        raise ValueError("include at least one mechanical interior feature")
    for polygon in [candidate["outline"], *(window["vertices"] for window in candidate["windows"])]:
        if not 3 <= len(polygon) <= 24:
            raise ValueError("polygon must have 3–24 vertices")
        for vertex in polygon:
            bounded(vertex["x"], -90, 90)
            bounded(vertex["y"], -90, 90)
            bounded(vertex["r"], 0, 35)
    for hole in candidate["holes"]:
        bounded(hole["x"], -90, 90)
        bounded(hole["y"], -90, 90)
        bounded(hole["r"], 1, 30)
    for slot in candidate["slots"]:
        for key in ("ax", "ay", "bx", "by"):
            bounded(slot[key], -90, 90)
        bounded(slot["r"], 1, 18)


def polygon_support(vertices):
    points = [xy(vertex) for vertex in vertices]
    edge_vectors = [points[(i + 1) % len(points)] - point for i, point in enumerate(points)]
    lengths = [np.linalg.norm(edge) for edge in edge_vectors]
    signed_area = sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(points, points[1:] + points[:1]))
    if min(lengths) < 2 or signed_area < 8:
        raise ValueError("polygon must run counterclockwise with edges at least 2 mm long")
    return points, [edge / length for edge, length in zip(edge_vectors, lengths)]


def turn(before, after):
    return atan2(before[0] * after[1] - before[1] * after[0], before @ after)


def polygon(vertices, prefix, features, pairs):
    points, directions = polygon_support(vertices)
    entry, exit_ = [], []
    names = []
    for i, (point, vertex) in enumerate(zip(points, vertices)):
        radius = vertex["r"]
        before, after = directions[i - 1], directions[i]
        angle = turn(before, after)
        if not .09 < abs(angle) < 3.05:
            raise ValueError(f"{prefix}{i + 1} has nearly collinear sides")
        distance = radius * np.tan(abs(angle) / 2)
        start, end = point - before * distance, point + after * distance
        entry.append(start)
        exit_.append(end)
        if radius:
            name = f"{prefix}{i + 1}-fillet"
            center = start - np.sign(angle) * radius * right(before)
            features[name] = arc(center, radius, start, end, clockwise=angle < 0)
            names.append(name)
            pairs.add((f"{prefix}{(i - 1) % len(points) + 1}-side", name))
            pairs.add((name, f"{prefix}{i + 1}-side"))
        names.append(f"{prefix}{i + 1}-side")
    for i, start in enumerate(exit_):
        end = entry[(i + 1) % len(points)]
        if (end - start) @ directions[i] < .5:
            raise ValueError(f"{prefix}{i + 1} fillets consume the adjoining side")
        features[f"{prefix}{i + 1}-side"] = Line(start, end)
    return names


def slot_centers(record):
    return np.array([record["ax"], record["ay"]]), np.array([record["bx"], record["by"]])


def capsule(record, prefix, features, pairs):
    a, b = slot_centers(record)
    if np.linalg.norm(b - a) < 3:
        raise ValueError(f"{prefix} slot center separation must be at least 3 mm")
    radius = record["r"]
    offset = radius * unit(right(b - a))
    names = [f"{prefix}-{end}" for end in ("side-a", "cap-b", "side-b", "cap-a")]
    features.update(zip(names, (
        Line(a + offset, b + offset), arc(b, radius, b + offset, b - offset),
        Line(b - offset, a - offset), arc(a, radius, a - offset, a + offset),
    )))
    pairs.update(zip(names, names[1:] + names[:1]))
    return names


def construct(candidate):
    validate_candidate(candidate)
    features, pairs = {}, set()
    profiles = OrderedDict(outer=polygon(candidate["outline"], "P", features, pairs))
    for i, window in enumerate(candidate["windows"], 1):
        profiles[f"window_{i}"] = polygon(window["vertices"], f"W{i}.", features, pairs)
    for i, slot in enumerate(candidate["slots"], 1):
        profiles[f"slot_{i}"] = capsule(slot, f"S{i}", features, pairs)
    profiles["holes"] = []
    for i, hole in enumerate(candidate["holes"], 1):
        name = f"H{i}"
        features[name] = Arc(xy(hole), hole["r"], 0, tau)
        profiles["holes"].append(name)
    return features, profiles, pairs


def specification(candidate, exercise_id, difficulty, lesson, profiles, pairs):
    driving, primitives, datums = {}, {}, {}
    for prefix, vertices in [("P", candidate["outline"]), *((f"W{i}.", w["vertices"])
                                                             for i, w in enumerate(candidate["windows"], 1))]:
        for i, vertex in enumerate(vertices, 1):
            label = f"{prefix}{i}"
            datums[label] = [vertex["x"], vertex["y"]]
            primitives[f"{label}-side"] = ["line"]
            if vertex["r"]:
                driving[f"{label}.R"] = vertex["r"]
                primitives[f"{label}-fillet"] = ["arc", f"{label}.R"]
    for i, slot in enumerate(candidate["slots"], 1):
        label = f"S{i}"
        datums[label + "A"], datums[label + "B"] = [p.tolist() for p in slot_centers(slot)]
        driving[label + ".R"] = slot["r"]
        for suffix, kind in (("side-a", "line"), ("side-b", "line"), ("cap-a", "arc"), ("cap-b", "arc")):
            primitives[f"{label}-{suffix}"] = [kind] if kind == "line" else [kind, label + ".R"]
    for i, hole in enumerate(candidate["holes"], 1):
        label = f"H{i}"
        datums[label] = [hole["x"], hole["y"]]
        driving[label + ".D"] = 2 * hole["r"]
        primitives[label] = ["circle", label + ".D"]
    for label, (x, y) in datums.items():
        driving[label + ".X"], driving[label + ".Y"] = x, y
    return {
        "id": exercise_id, "title": candidate["title"], "units": "mm", "difficulty": difficulty,
        "intent": candidate["intent"], "features": candidate["features"], "lesson": lesson["focus"],
        "skills": lesson["skills"], "candidate_geometry": candidate,
        "construction": datums, "driving": driving, "reference": {}, "primitives": primitives,
        "profiles": profiles, "tangent_joins": sorted(pairs), "material_departures": [],
        "relationships": {
            "polygon": "Join untrimmed vertices in table order, then close each polygon.",
            "fillet": "Round the indicated corner with an arc tangent to both adjoining sides.",
            "slot": "End arcs share the listed radius and are centered at A and B. Use the two external common tangents.",
            "hole": "Each bore center and diameter are driven by the table."
        },
        "branches": {
            "fillet": "Retain the minor arc nearest the original vertex. The fillet center is inside convex corners and outside the material at re-entrant corners.",
            "slot": "Retain the semicircle facing away from the opposite end center."
        },
        "instructions": [
            ["Lay out the datums", "Use the displayed origin as (0, 0). Apply the X and Y ordinates in millimeters. A zero ordinate locates the point on its axis."],
            ["Build the profiles", "Join P vertices in numeric order and close the outer profile. Join and close each W group separately. Retain sharp corners where the radius column is blank."],
            ["Round the corners", "Apply the listed fillet radius between adjacent lines. Keep the tangent minor arc nearest the original corner. The original side extensions locate the corner after trimming."],
            ["Add holes and slots", "Use each H coordinate and diameter. For each S slot, locate the two centers, draw equal end circles, use their common external tangents, and keep the outward semicircles. Omit any feature type absent from the table."],
            ["Practice focus", lesson["focus"]],
        ],
    }


def geometry_checks(spec, features, pairs):
    return topology(spec, features, pairs)


def reconstruction(spec, features):
    """Solve directly from the drawing ordinates and signed tangent offsets.

    Free variables are datum coordinates, driving radii/diameters and the
    coordinates of each rounded polygon's fillet center. Contact projections
    and capsule end geometry are eliminated with the published branch rules.
    """
    dims = spec["driving"]
    names = list(dims)
    positions = {name: i for i, name in enumerate(names)}
    targets = np.array(list(dims.values()), dtype=float)
    polygons = [(key, loop) for key, loop in spec["profiles"].items()
                if key == "outer" or key.startswith("window_")]

    def point(values, name):
        return np.array([values[positions[name + ".X"]], values[positions[name + ".Y"]]])

    corners = []
    for _, loop in polygons:
        labels = [edge.removesuffix("-side") for edge in loop if edge.endswith("-side")]
        for i, label in enumerate(labels):
            if label + ".R" in dims:
                before, after = labels[i - 1], labels[(i + 1) % len(labels)]
                u = point(targets, label) - point(targets, before)
                v = point(targets, after) - point(targets, label)
                corners.append((before, label, after, np.sign(turn(u, v))))

    def center_residual(values, center, before, label, after, sign):
        v = point(values, label)
        u, w = unit(v - point(values, before)), unit(point(values, after) - v)
        r = values[positions[label + ".R"]]
        return [right(direction) @ (center - v) + sign * r for direction in (u, w)]

    def equations(values):
        result = list(values[:len(names)] - targets)
        for center, (before, label, after, sign) in zip(values[len(names):].reshape(-1, 2), corners):
            result.extend(center_residual(values, center, before, label, after, sign))
        return np.array(result)

    initial = np.r_[targets, np.ravel([point(targets, label) for _, label, _, _ in corners])]
    rng = np.random.default_rng(739)
    solution = None
    residual = 0.
    for _ in range(3):
        solved = least_squares(equations, initial + rng.uniform(-.05, .05, initial.size),
                               jac="2-point", gtol=1e-12, xtol=1e-12, ftol=1e-12)
        residual = max(residual, float(np.max(np.abs(solved.fun))))
        if solution is not None and np.max(np.abs(solution.x - solved.x)) >= TOL:
            raise ValueError("independent starts disagreed")
        solution = solved
    rank = int(np.linalg.matrix_rank(solution.jac))
    if residual >= TOL or rank != initial.size:
        raise ValueError("independent reduced system did not reconstruct at full rank")

    values = solution.x
    errors = []
    expected = {}
    ends = {}
    for center, (before, label, after, sign) in zip(values[len(names):].reshape(-1, 2), corners):
        vertex = point(values, label)
        u = unit(vertex - point(values, before))
        w = unit(point(values, after) - vertex)
        start = vertex + u * (u @ (center - vertex))
        end = vertex + w * (w @ (center - vertex))
        radius = values[positions[label + ".R"]]
        expected[label + "-fillet"] = (start, end, center, radius, turn(u, w))
        ends[label] = (start, end)
    for _, loop in polygons:
        labels = [edge.removesuffix("-side") for edge in loop if edge.endswith("-side")]
        for a, b in zip(labels, labels[1:] + labels[:1]):
            start = ends[a][1] if a in ends else point(values, a)
            end = ends[b][0] if b in ends else point(values, b)
            expected[a + "-side"] = (start, end)
    for label in spec["construction"]:
        if label.startswith("H"):
            edge = features[label]
            errors.extend((np.linalg.norm(edge.center - point(values, label)),
                           abs(edge.radius - values[positions[label + ".D"]] / 2)))
        if label.startswith("S") and label.endswith("A"):
            name = label[:-1]
            a, b = point(values, label), point(values, name + "B")
            r = values[positions[name + ".R"]]
            normal = np.array([b[1] - a[1], a[0] - b[0]]) * r / np.linalg.norm(b - a)
            expected[name + "-side-a"] = (a + normal, b + normal)
            expected[name + "-cap-b"] = (b + normal, b - normal, b, r, np.pi)
            expected[name + "-side-b"] = (b - normal, a - normal)
            expected[name + "-cap-a"] = (a - normal, a + normal, a, r, np.pi)
    for label, (start, end, *circle) in expected.items():
        edge = features[label]
        errors.extend((np.linalg.norm(edge.start - start), np.linalg.norm(edge.end - end)))
        if circle:
            center, radius, sweep = circle
            errors.extend((np.linalg.norm(edge.center - center), abs(edge.radius - radius)))
            if abs(edge.sweep - sweep) >= TOL:
                raise ValueError(f"{label} reconstructed a different sweep branch")
    maximum = float(max(errors, default=0))
    if maximum >= TOL:
        raise ValueError("independent geometry disagrees with the projected shape")
    return {"method": "Independent coordinate and signed-offset reconstruction", "remaining_dof": 0,
            "unknowns": int(initial.size), "equations": len(solution.fun), "jacobian_rank": rank,
            "redundant_equations": 0, "conflicts_detected": 0, "unresolved_branches": 0,
            "solver_starts": 3, "max_equation_residual_mm": residual, "max_geometry_residual_mm": maximum}
