"""Conventional triangular-window detail for the exact Sprint Zero bracket."""
from copy import deepcopy
from xml.etree import ElementTree as ET

import numpy as np

from drawing import render
from foundry.dimension_svg import STYLE, SheetView, label, seg
from model import construct, read_spec
from verify import TOL, reconstruct


def render_bracket():
    spec = read_spec()
    points, features = construct(spec)
    original = render(spec, points, features)
    root = ET.fromstring(original)
    ns = "{http://www.w3.org/2000/svg}"
    group = root.find(f"{ns}g[@id='dimensions']")
    removed = set()
    for child in list(group):
        key = child.get("data-dimension")
        css = child.get("class")
        if key in {"cut_left_x","cut_right_x","cut_base_y","cut_tip_x","cut_tip_y"} or css in {"table","table-title","table-head"}:
            removed.add(child)
        if css == "datum" and child.text in ("P","Q","S") and float(child.get("x",0)) == 784:
            removed.add(child)
    for child in removed:
        group.remove(child)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    main = ET.tostring(root, encoding="unicode")
    detail = SheetView(np.array([-9., -5.]), np.array([60., 54.]))
    point = {name: detail.project(points[name]) for name in ("A","P","Q","S")}
    callouts = [
        ("base-offset", "A","P",0,"top"),
        ("base-height", "A","P",1,"left"),
        ("base-width", "P","Q",0,"bottom"),
        ("apex-offset", "P","S",0,"top"),
        ("apex-height", "P","S",1,"right"),
    ]
    for key,a,b,axis,side in callouts:
        value = abs(points[b][axis]-points[a][axis])
        detail.linear(point[a],point[b],f"{value:g}",f'data-detail="{key}"',axis=axis,side=side)
    marks = [detail.datum(p,name) for name,p in point.items()]
    from foundry.presentation import body
    profile = body(features,{"outer":spec["profiles"]["cutout"],"holes":[]},detail.project,detail.scale)
    supports = "".join(seg(point[a],point[b],"construction") for a,b in (("P","Q"),("Q","S"),("S","P")))
    lo, hi = np.min(detail.extents,axis=0), np.max(detail.extents,axis=0)
    dx, dy = 550-(lo[0]+hi[0])/2, 960-lo[1]
    height = dy+hi[1]+59
    main = main.replace('viewBox="0 0 1100 880"',f'viewBox="0 0 1100 {height:.4f}"')
    main = main.replace('<rect width="1100" height="880"',f'<rect width="1100" height="{height:.4f}"')
    # The detail shares the original marker and dimension/construction toggles.
    # Its geometry is outside the dimension group and remains in the plain view.
    main = main.replace('</style>',STYLE.replace('.part{','.bracket-detail .part{')+'</style>',1)
    main = main.replace('<g id="construction" visibility="hidden">',f'<g class="bracket-detail" transform="translate({dx} {dy})">{profile}</g>'
                        f'<g id="construction" visibility="hidden"><g transform="translate({dx} {dy})">{supports}</g>',1)
    header = (label([63,908],"DETAIL A  /  ROUNDED TRIANGULAR CUTOUT","view-title")
              +label([63,929],"A is the same origin as the plan view. P–Q is horizontal. Apply the 3 × R4 callout from the plan.","note"))
    main = main.replace('<g id="dimensions">',f'<g id="dimensions">{header}<g transform="translate({dx} {dy})">'
                        +''.join(marks+detail.content)+'</g>',1)
    main = main.replace("P/Q/S: interior minor fillets", "P/Q/S: see Detail A")
    sheet = ET.fromstring(main)
    shown = {n.get("data-detail"):float(n.text) for n in sheet.iter() if n.get("data-detail")}
    if set(shown) != {d[0] for d in callouts}:
        raise ValueError("window detail lost a printed dimension")
    driving_labels = {n.get("data-dimension"): n.text for n in sheet.iter()
                      if n.get("data-dimension") and n.tag == ns + "text"}
    for parent in sheet.iter():
        if parent.tag == ns+"g" and (key := parent.get("data-dimension")) in spec["driving"]:
            driving_labels[key] = next(n.text for n in parent if n.tag==ns+"text")
    printed = deepcopy(spec)
    for key,text in driving_labels.items():
        if key in spec["driving"]:
            printed["driving"][key] = float(text.split(" × ")[-1].strip("R⌀Ø"))
    printed["driving"].update(cut_left_x=shown["base-offset"],cut_base_y=shown["base-height"],
                              cut_right_x=shown["base-offset"]+shown["base-width"],
                              cut_tip_x=shown["base-offset"]+shown["apex-offset"],
                              cut_tip_y=shown["base-height"]+shown["apex-height"])
    detail_keys = {"cut_left_x","cut_base_y","cut_right_x","cut_tip_x","cut_tip_y"}
    if (set(driving_labels) & set(spec["driving"])) | detail_keys != set(spec["driving"]):
        raise ValueError("the bracket drawing does not cover all driving dimensions")
    error = max(abs(spec["driving"][n]-v) for n,v in printed["driving"].items())
    if error >= TOL:
        raise ValueError("revamped bracket's printed dimensions disagree with its source")
    result = reconstruct(printed,points,features)
    return main,{"method":"Printed plan and cutout detail dimensions with visible tangent and trim rules",
                 "rank":result["jacobian_rank"],"unknowns":result["unknowns"],"remaining_dof":result["remaining_dof"],
                 "driving_callouts":len(spec["driving"]),"reference_callouts":len(spec["reference"]),
                 "max_dimension_error":error,"max_geometry_residual_mm":result["max_geometry_residual_mm"]}
