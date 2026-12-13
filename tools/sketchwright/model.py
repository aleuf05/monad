"""Closed-form construction of the SW-001 parametric topology."""
from dataclasses import dataclass
from math import atan2, cos, pi, sin, sqrt, tau
import json
from pathlib import Path

import numpy as np


def read_spec():
    return json.loads(Path(__file__).with_name("exercise.json").read_text())


def unit(vector):
    return vector / np.linalg.norm(vector)


def right(vector):
    return np.array([vector[1], -vector[0]])


def direction(angle):
    return np.array([cos(angle), sin(angle)])


def bearing(vector):
    return atan2(vector[1], vector[0])


@dataclass
class Line:
    start: np.ndarray
    end: np.ndarray


@dataclass
class Arc:
    center: np.ndarray
    radius: float
    angle: float
    sweep: float

    @property
    def start(self):
        return self.point(0)

    @property
    def end(self):
        return self.point(1)

    def point(self, fraction):
        return self.center + self.radius * direction(self.angle + fraction * self.sweep)

    def includes(self, angle):
        if self.sweep > 0:
            return (angle - self.angle) % tau <= self.sweep + 1e-12
        return (self.angle - angle) % tau <= -self.sweep + 1e-12


def arc(center, radius, start, end, clockwise=False):
    first = bearing(start - center)
    last = bearing(end - center)
    sweep = -((first - last) % tau) if clockwise else (last - first) % tau
    return Arc(center, radius, first, sweep)


def construct(spec):
    params = spec["driving"]
    points = {
        name: np.array([params.get(value, value) for value in pair], dtype=float)
        for name, pair in spec["construction"].items()
    }
    features = {}
    radii = {
        name: params[definition[1]] / (2 if definition[0] == "circle" else 1)
        for name, definition in spec["primitives"].items()
        if definition[0] != "line"
    }

    lobe_radius = radii["lobe_A"]
    for name, (source, target) in spec["relationships"]["common_tangents"].items():
        offset = lobe_radius * unit(right(points[target] - points[source]))
        features[name] = Line(points[source] + offset, points[target] + offset)

    a, b = (points[name] for name in spec["relationships"]["external_tangency"]["relief"])
    relief_radius = radii["relief"]
    half_span = np.linalg.norm(b - a) / 2
    center = (a + b) / 2 + unit(right(b - a)) * sqrt((relief_radius + lobe_radius)**2 - half_span**2)
    points["O"] = center
    contact_a = center + relief_radius * unit(a - center)
    contact_b = center + relief_radius * unit(b - center)
    features["relief"] = arc(center, relief_radius, contact_a, contact_b, clockwise=True)
    for name, datum, start, end in (
        ("lobe_B", "B", contact_b, features["vertical"].start),
        ("transition", "T", features["vertical"].end, features["right"].start),
        ("lobe_C", "C", features["right"].end, features["left"].start),
        ("lobe_A", "A", features["left"].end, contact_a),
    ):
        features[name] = arc(points[datum], radii[name], start, end)

    triangle = spec["relationships"]["fillet_triangle"]
    for index, name in enumerate(triangle):
        vertex = points[name]
        previous = unit(points[triangle[index - 1]] - vertex)
        following = unit(points[triangle[(index + 1) % 3]] - vertex)
        radius = radii["fillet_" + name]
        center = vertex + unit(previous + following) * radius / sqrt((1 - previous @ following) / 2)
        start = vertex + previous * ((center - vertex) @ previous)
        end = vertex + following * ((center - vertex) @ following)
        features["fillet_" + name] = arc(center, radius, start, end)

    for name, first, last in zip(("base", "cut_right", "cut_left"), triangle, triangle[1:] + triangle[:1]):
        features[name] = Line(features["fillet_" + first].end, features["fillet_" + last].start)

    for name, datum in spec["relationships"]["concentric"].items():
        features[name] = Arc(points[datum], radii[name], 0, tau)
    return points, features


def extrema(edges):
    points = []
    for edge in edges:
        points.extend((edge.start, edge.end))
        if isinstance(edge, Arc):
            for angle in (0, pi / 2, pi, 3 * pi / 2):
                if edge.includes(angle):
                    points.append(edge.center + edge.radius * direction(angle))
    return [(min(points, key=lambda p: p[axis]), max(points, key=lambda p: p[axis])) for axis in range(2)]
