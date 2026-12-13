"""Validate and generate the published SW-001 assets."""
import argparse
from collections import Counter
import json
from math import degrees, tau
from pathlib import Path
import tempfile
from xml.etree import ElementTree as ET

import ezdxf
from ezdxf import units
from ezdxf.sections.classes import REQ_R2004
import numpy as np

from drawing import annotation_values, format_dimension, render
from model import Arc, construct, read_spec
from verify import TOL, reconstruct, topology

PUBLIC = Path(__file__).resolve().parents[2] / "web" / "sketchwright"


def export_dxf(spec, features, path):
    previous = ezdxf.options.write_fixed_meta_data_for_testing
    ezdxf.options.write_fixed_meta_data_for_testing = True
    try:
        doc = ezdxf.new("R2013", units=units.MM)
        # ezdxf discovers the last two classes via a set. Register them
        # in the historical SW-001 order before exporting across processes.
        for name in (*REQ_R2004, "LAYOUT", "ACDBPLACEHOLDER"):
            doc.classes.add_class(name)
        for profile, items in spec["profiles"].items():
            layer = profile.upper()
            doc.layers.new(layer)
            for name in items:
                edge = features[name]
                attr = {"layer": layer}
                if not isinstance(edge, Arc):
                    doc.modelspace().add_line(edge.start, edge.end, dxfattribs=attr)
                elif abs(edge.sweep - tau) < 1e-12:
                    doc.modelspace().add_circle(edge.center, edge.radius, dxfattribs=attr)
                else:
                    first, last = edge.angle, edge.angle + edge.sweep
                    if edge.sweep < 0:
                        first, last = last, first
                    doc.modelspace().add_arc(edge.center, edge.radius, degrees(first) % 360,
                                             degrees(last) % 360, dxfattribs=attr)
        doc.saveas(path)
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous


def check_dxf(spec, features, path):
    doc = ezdxf.readfile(path)
    assert doc.units == units.MM and not doc.audit().has_errors
    entities = list(doc.modelspace())
    names = sum(spec["profiles"].values(), [])
    assert len(entities) == len(names)
    errors = []
    for entity, name in zip(entities, names):
        edge = features[name]
        layer = next(key for key, items in spec["profiles"].items() if name in items)
        assert entity.dxf.layer == layer.upper()
        if not isinstance(edge, Arc):
            assert entity.dxftype() == "LINE"
            errors.extend([edge.start - tuple(entity.dxf.start)[:2], edge.end - tuple(entity.dxf.end)[:2]])
        else:
            assert entity.dxftype() == ("CIRCLE" if abs(edge.sweep - tau) < 1e-12 else "ARC")
            errors.extend([edge.center - tuple(entity.dxf.center)[:2], [edge.radius - entity.dxf.radius]])
            if entity.dxftype() == "ARC":
                dxf_sweep = (entity.dxf.end_angle - entity.dxf.start_angle) % 360
                assert abs(dxf_sweep - abs(degrees(edge.sweep))) < TOL
                actual_start, actual_end = tuple(entity.start_point)[:2], tuple(entity.end_point)[:2]
                if edge.sweep < 0:
                    actual_start, actual_end = actual_end, actual_start
                errors.extend([edge.start - actual_start, edge.end - actual_end])
    residual = float(max(np.linalg.norm(error) for error in errors))
    assert residual < TOL
    return {"entities": dict(Counter(entity.dxftype() for entity in entities)), "max_round_trip_mm": residual}


def build(target):
    spec = read_spec()
    points, features = construct(spec)
    validation = topology(spec, features)
    constraints = reconstruct(spec, points, features)
    svg = render(spec, points, features)
    root = ET.fromstring(svg)
    drawn = {}
    for node in root.iter():
        if key := node.get("data-dimension"):
            drawn[key] = "".join(node.itertext())
    count = len(spec["annotations"])
    assert count == len(drawn)
    assert set(spec["driving"]) | set(spec["reference"]) == set(drawn)
    annotation_errors = []
    for annotation, value in zip(spec["annotations"], annotation_values(spec, points, features)):
        key = annotation["parameter"]
        reference = key in spec["reference"]
        if not reference:
            annotation_errors.append(abs(value - spec["driving"][key]))
        expected = value if reference else spec["driving"][key]
        assert drawn[key] == format_dimension(annotation, expected, reference)
    assert max(annotation_errors) < TOL

    target.mkdir(parents=True, exist_ok=True)
    dxf = target / "SW-001-reference.dxf"
    export_dxf(spec, features, dxf)
    roundtrip = check_dxf(spec, features, dxf)
    with tempfile.TemporaryDirectory() as temp:
        duplicate = Path(temp) / dxf.name
        repeated_points, repeated_features = construct(read_spec())
        export_dxf(spec, repeated_features, duplicate)
        assert duplicate.read_bytes() == dxf.read_bytes()
        assert render(spec, repeated_points, repeated_features) == svg
    (target / "SW-001.svg").write_text(svg)
    (target / "exercise.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    result = {"geometry": validation, "constraints": constraints, "dimensions": count,
              "max_driving_dimension_residual_mm": max(annotation_errors), "dxf": roundtrip,
              "deterministic_svg_and_dxf": True}
    (target / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PUBLIC)
    print(json.dumps(build(parser.parse_args().output), indent=2))
