"""Independent reduced reconstruction and exact OpenCascade topology checks."""
from itertools import combinations
from math import atan2, cos, pi, sin, tau

import cadquery as cq
import numpy as np
from scipy.optimize import least_squares

from model import Arc, Line

TOL = 0.0001


def reconstruct(spec, points, features):
    # Eliminate constructed endpoints by using support circles and support
    # lines. The remaining unknowns are their positions, radii and normals.
    d = spec["driving"]
    names = ("A", "B", "C", "T", "P", "Q", "S", "O", "FP", "FQ", "FS", "NB", "NT", "NC")
    pairs = (("B", "T", "NB"), ("T", "C", "NT"), ("C", "A", "NC"))
    triangle = ("P", "Q", "S")
    initial = [(-2, 1), (71, -3), (32, 52), (75, 29), (20, 24), (56, 26),
               (34, 44), (37, -32), (27, 29), (46, 30), (33, 37),
               (1, .2), (.6, .8), (-.9, .3)]

    def unpack(x):
        return dict(zip(names, x[:28].reshape(-1, 2))), x[28:]

    def normal(v):
        return np.array([-v[1], v[0]]) / np.linalg.norm(v)

    def equations(x):
        p, (ra, rb, rc, rt, relief, fp, fq, fs, ha, hb, hc) = unpack(x)
        a, b, c, t, left, right, tip, o = (p[name] for name in names[:8])
        values = [
            *a, b[0] - a[0] - d["lower_span"], b[1] - a[1],
            c[0] - a[0] - d["upper_x"], c[1] - a[1] - d["upper_y"],
            t[0] - b[0], t[1] - b[1] - d["transition_y"],
            left[0] - a[0] - d["cut_left_x"], left[1] - a[1] - d["cut_base_y"],
            right[0] - a[0] - d["cut_right_x"], right[1] - left[1],
            tip[0] - a[0] - d["cut_tip_x"], tip[1] - a[1] - d["cut_tip_y"],
            ra - d["lobe_radius"], rb - ra, rc - ra, rt - ra,
            relief - d["relief_radius"], fp - d["fillet_radius"], fq - fp, fs - fp,
            2 * ha - d["hole_diameter"], hb - ha, hc - ha,
            np.linalg.norm(o - a) - relief - ra, np.linalg.norm(o - b) - relief - rb,
        ]
        for start, end, n in pairs:
            values.extend((np.linalg.norm(p[n]) - 1, (p[end] - p[start]) @ p[n]))
        for i, r in enumerate((fp, fq, fs)):
            previous, vertex, following = p[triangle[i - 1]], p[triangle[i]], p[triangle[(i + 1) % 3]]
            delta = p["F" + triangle[i]] - vertex
            values.extend((delta @ normal(vertex - previous) - r, delta @ normal(following - vertex) - r))
        return np.array(values)

    x0 = np.r_[np.ravel(initial), [11, 13, 11, 13, 34, 3, 5, 3, 4, 6, 4]]
    solutions = [least_squares(equations, start, jac="3-point", gtol=1e-13, xtol=1e-13, ftol=1e-13)
                 for start in [x0, *(x0 + np.random.default_rng(700 + i).normal(0, .08, x0.size)
                                      for i in range(11))]]
    solution = solutions[0]
    p, (ra, rb, rc, rt, relief, fp, fq, fs, ha, hb, hc) = unpack(solution.x)
    rank = int(np.linalg.matrix_rank(solution.jac))
    solve_error = max(float(max(abs(result.fun))) for result in solutions)
    spread = max(float(max(abs(result.x - solution.x))) for result in solutions)
    assert solve_error < TOL and spread < TOL
    assert rank == solution.x.size == solution.fun.size
    assert p["O"][1] < p["A"][1]
    assert all(normal(p[end] - p[start]) @ p[n] < 0 for start, end, n in pairs)
    geometry = {}
    for name, start, end, n, r in (("vertical", "B", "T", "NB", rb), ("right", "T", "C", "NT", rt),
                                    ("left", "C", "A", "NC", rc)):
        geometry[name] = (p[start] + r * p[n], p[end] + r * p[n])
    oa = p["O"] + relief * (p["A"] - p["O"]) / (ra + relief)
    ob = p["O"] + relief * (p["B"] - p["O"]) / (rb + relief)
    arcs = {
        "relief": (p["O"], relief, oa, ob),
        "lobe_A": (p["A"], ra, geometry["left"][1], oa),
        "lobe_B": (p["B"], rb, ob, geometry["vertical"][0]),
        "transition": (p["T"], rt, geometry["vertical"][1], geometry["right"][0]),
        "lobe_C": (p["C"], rc, geometry["right"][1], geometry["left"][0]),
    }
    for i, (vertex, r) in enumerate(zip(triangle, (fp, fq, fs))):
        previous, following = triangle[i - 1], triangle[(i + 1) % 3]
        center = p["F" + vertex]
        start = center - r * normal(p[vertex] - p[previous])
        end = center - r * normal(p[following] - p[vertex])
        arcs["fillet_" + vertex] = (center, r, start, end)
    for name, first, second in zip(("base", "cut_right", "cut_left"), triangle, ("Q", "S", "P")):
        geometry[name] = (arcs["fillet_" + first][3], arcs["fillet_" + second][2])

    errors = [np.linalg.norm(p[name] - points[name]) for name in points]
    for name, (start, end) in geometry.items():
        errors.extend([np.linalg.norm(features[name].start - start), np.linalg.norm(features[name].end - end)])
    for name, (center, r, start, end) in arcs.items():
        edge = features[name]
        first = atan2(*(start - center)[::-1])
        last = atan2(*(end - center)[::-1])
        sweep = ((last - first) % tau) if name != "relief" else -((first - last) % tau)
        assert abs(sweep) < pi if name == "relief" or name.startswith("fillet") else 0 < sweep < tau
        midpoint = center + r * np.array([cos(first + sweep / 2), sin(first + sweep / 2)])
        errors.extend([abs(edge.radius - r), np.linalg.norm(edge.center - center),
                       np.linalg.norm(edge.start - start), np.linalg.norm(edge.end - end),
                       np.linalg.norm(edge.point(.5) - midpoint)])
    for name, radius in zip(("A", "B", "C"), (ha, hb, hc)):
        hole = features["hole_" + name]
        errors.extend([abs(hole.radius - radius), np.linalg.norm(hole.center - p[name])])
    assert max(errors) < TOL
    return {"unknowns": int(solution.x.size), "equations": int(solution.fun.size), "jacobian_rank": rank,
            "remaining_dof": int(solution.x.size - rank), "redundant_equations": int(solution.fun.size - rank),
            "conflicts_detected": 0, "unresolved_branches": 0, "solver_starts": len(solutions),
            "max_equation_residual": solve_error, "max_geometry_residual_mm": float(max(errors))}


def topology(spec, features, tangent_pairs=None):
    def vector(point):
        return cq.Vector(float(point[0]), float(point[1]), 0)

    def kernel_edge(edge):
        if isinstance(edge, Line):
            return cq.Edge.makeLine(vector(edge.start), vector(edge.end))
        if abs(edge.sweep - tau) < 1e-12:
            return cq.Edge.makeCircle(edge.radius, vector(edge.center), cq.Vector(0, 0, 1))
        return cq.Edge.makeThreePointArc(vector(edge.start), vector(edge.point(.5)), vector(edge.end))

    def tangent(edge, at_end):
        if isinstance(edge, Line):
            delta = edge.end - edge.start
        else:
            radial = (edge.end if at_end else edge.start) - edge.center
            delta = np.sign(edge.sweep) * np.array([-radial[1], radial[0]])
        return delta / np.linalg.norm(delta)

    def clearance(first, second):
        return cq.Compound.makeCompound(first).distance(cq.Compound.makeCompound(second))

    edges = {name: kernel_edge(feature) for name, feature in features.items()}
    assert all(edge.isValid() for edge in edges.values())
    closure, tangencies, separated = [], [], []
    loops = []
    for names in (items for key, items in spec["profiles"].items() if key != "holes"):
        if not names:
            continue
        for first, last in zip(names, names[1:] + names[:1]):
            a, b = features[first], features[last]
            closure.append(np.linalg.norm(a.end - b.start))
            u, v = tangent(a, True), tangent(b, False)
            if tangent_pairs is None or (first, last) in tangent_pairs:
                tangencies.append(abs(atan2(u[0] * v[1] - u[1] * v[0], u @ v)))
            # Adjacent supports either touch tangentially or meet at a
            # polygon corner. Check the rest of the edge pairs separately.
        loop = [edges[name] for name in names]
        for i, j in combinations(range(len(loop)), 2):
            if j - i not in (1, len(loop) - 1):
                separated.append(loop[i].distance(loop[j]))
        loops.append(loop)
    loops.extend([[edges[name]] for name in spec["profiles"]["holes"]])
    wires = [cq.Wire.assembleEdges(loop) for loop in loops]
    assert all(wire.IsClosed() and wire.isValid() for wire in wires)
    faces = [cq.Face.makeFromWires(wire) for wire in wires]
    assert all(face.isValid() for face in faces)
    gaps = [clearance(a, b) for a, b in combinations(loops, 2)]
    assert min(gaps, default=float("inf")) > TOL and min(separated, default=float("inf")) > TOL
    for inner in faces[1:]:
        assert abs(faces[0].intersect(inner).Area() - inner.Area()) < TOL
    for a, b in combinations(faces[1:], 2):
        assert a.intersect(b).Area() < TOL
    face = cq.Face.makeFromWires(wires[0], wires[1:])
    assert face.isValid()
    assert abs(face.Area() - (faces[0].Area() - sum(f.Area() for f in faces[1:]))) < TOL
    d = spec["driving"]
    radius_error = max((abs(features[name].radius - d[rule[1]] / (2 if rule[0] == "circle" else 1))
                        for name, rule in spec["primitives"].items() if rule[0] != "line"), default=0)
    max_tangency = max(tangencies, default=0)
    assert max(closure) < TOL and max_tangency < TOL and radius_error < TOL
    return {"closed_wires": len(wires), "tangent_joins": len(tangencies),
            "max_closure_mm": float(max(closure)), "max_tangency_rad": max_tangency,
            "max_radius_error_mm": radius_error, "minimum_nonadjacent_edge_gap_mm": min(separated, default=None),
            "minimum_boundary_gap_mm": min(gaps, default=None), "net_area_mm2": face.Area()}
