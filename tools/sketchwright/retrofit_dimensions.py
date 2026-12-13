"""Reproject published exercises without exporting or modifying their DXFs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from foundry.geometry import construct, geometry_checks
from foundry.legacy_sheet import render_bracket
from foundry.presentation import dump, prepare_drawing


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retrofit(library, evidence, apply):
    changes = []
    for exercise in sorted(library.glob("SW-*")):
        def read(filename):
            return json.loads((exercise / filename).read_text())

        spec, report = read("exercise.json"), read("verification.json")
        geometry_source = json.dumps(spec["candidate_geometry"], sort_keys=True)
        dxf_hash = digest(exercise / "reference.dxf")
        features, profiles, pairs = construct(spec["candidate_geometry"])
        geometry_checks(spec, features, pairs)
        svg, drawing_report = prepare_drawing(spec, features, profiles)
        assert geometry_source == json.dumps(spec["candidate_geometry"], sort_keys=True)
        report["published_drawing"] = drawing_report
        report["dimensions"] = drawing_report["driving_callouts"]
        changes.append((exercise, svg, spec, report, dxf_hash))

    for exercise, svg, spec, report, dxf_hash in changes:
        if apply:
            with tempfile.TemporaryDirectory(dir=library.parent) as temp:
                staged = Path(temp)
                dump(staged / "exercise.json", spec)
                dump(staged / "verification.json", report)
                (staged / "drawing.svg").write_text(svg)
                for file in staged.iterdir():
                    os.replace(file, exercise / file.name)
        assert digest(exercise / "reference.dxf") == dxf_hash
        print(json.dumps({"exercise":exercise.name,"dxf_sha256":dxf_hash,**report["published_drawing"]}))

    if evidence:
        svg, report = render_bracket()
        (evidence / "SW-001-engineering.svg").write_text(svg)
        dump(evidence / "SW-001-engineering.json",report)
        print(json.dumps({"exercise":"SW-001",**report}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library",type=Path)
    parser.add_argument("--apply",action="store_true",help="Replace the published drawings and drawing metadata.")
    parser.add_argument("--legacy-web",type=Path,help="Write the SW-001 drawing variant and its report.")
    args = parser.parse_args()
    retrofit(args.library,args.legacy_web,args.apply)
