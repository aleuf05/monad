"""Technical drawing primitives and a deterministic lane-based SVG layout."""
from html import escape
from math import atan2, cos, pi, sin
from textwrap import wrap

import numpy as np

from model import extrema
from foundry.dimensioning import make_plan, measurement, relationship_text, verify_printed

STYLE = """
.part{fill:#fcfdfd;stroke:#182c38;stroke-width:2.2;stroke-linejoin:round}
.feature-view .part{fill:none;stroke:#677b83;stroke-width:1.4}
.extension,.dimension,.leader,.center,.construction{fill:none;stroke:#406d84;stroke-width:1}
.extension{stroke:#688895;stroke-width:.8}
.dimension{marker-start:url(#arrow);marker-end:url(#arrow)}
.leader{marker-end:url(#arrow)}
.center{stroke-dasharray:8 3 2 3;stroke-width:.85}
.construction{stroke-dasharray:5 4;opacity:.65}
text{font-family:system-ui,sans-serif;fill:#243d48}
.value,.datum{fill:#245870;font-size:14px;font-weight:640;paint-order:stroke fill;stroke:white;stroke-width:3.6;stroke-linejoin:round}
.datum{font-size:11px}
.view-title{font-size:15px;font-weight:650;letter-spacing:.045em}.note{font-size:13px}
.heading{font-size:23px;font-weight:675}.sheet-id{font-size:12px;letter-spacing:.065em}
"""
DEFS = """<defs><marker id="arrow" viewBox="0 0 8 6" refX="7.4" refY="3" markerWidth="8"
markerHeight="6" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
<path d="M 0 0 L 8 3 L 0 6 L 1.5 3 Z" fill="#406d84"/></marker></defs>"""


def coord(point):
    return " ".join(f"{v:.4f}" for v in point)


def seg(a, b, css):
    return f'<path class="{css}" d="M {coord(a)} L {coord(b)}"/>'


def label(point, caption, css="value", attrs=""):
    x, y = point
    return f'<text x="{x:.4f}" y="{y:.4f}" class="{css}" {attrs}>{escape(caption)}</text>'


def value_text(value, places):
    compact = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return compact if compact and compact != "-0" else "0"


def caption_for(dim, value):
    kind = dim["kind"]
    places = 2 if dim.get("reference") else (5 if kind in ("angle", "aligned") else 4)
    out = value_text(value, places)
    if kind in ("diameter", "radius"):
        prefix = "Ø" if kind == "diameter" else "R"
        count = len(dim.get("members", []))
        out = (f"{count} × " if count > 1 else "") + prefix + out
    if kind == "angle":
        out += "°"
    return f"({out})" if dim.get("reference") else out


class SheetView:
    def __init__(self, low, high):
        span = high - low
        self.scale = min(590 / max(span[0],1), 335 / max(span[1],1), 8)
        self.size = span * self.scale
        self.mid = (low + high) / 2
        self.min = -self.size / 2
        self.max = self.size / 2
        self.labels = []
        self.lines = []
        self.outline_boxes = []
        self.content = []
        self.extents = [self.min.copy(), self.max.copy()]

    def project(self, point):
        return (np.asarray(point) - self.mid) * [self.scale, -self.scale]

    def box(self, point, caption, font=14):
        x,y = point
        return (x - 3, y - font - 2, x + font * .63 * len(caption) + 4, y + 4)

    def overlap(self, box):
        return any(box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1]
                   for b in (*self.labels, *self.outline_boxes))

    def avoid_geometry(self, features):
        for edge in features.values():
            if hasattr(edge,"point"):
                samples = [self.project(edge.point(i/36)) for i in range(37)]
            else:
                a,b = self.project(edge.start),self.project(edge.end)
                count = max(1, int(np.linalg.norm(b-a)/9))
                samples = [a+(b-a)*i/count for i in range(count+1)]
            for a,b in zip(samples,samples[1:]):
                lo,hi = np.minimum(a,b)-.6,np.maximum(a,b)+.6
                self.outline_boxes.append((*lo,*hi))

    def store(self, point, caption, css="value", attrs="", font=14):
        box = self.box(point, caption, font)
        self.labels.append(box)
        self.extents.extend([np.array(box[:2]), np.array(box[2:])])
        return label(point, caption, css, attrs)

    def track(self, *pts):
        self.extents.extend(pts)

    def linear(self, a, b, caption, attrs, *, axis=None, side=None, flip=1, lane=0):
        a, b = np.array(a), np.array(b)
        if axis is not None:
            transverse = 1 - axis
            default = ("top" if (a[1] + b[1]) < 0 else "bottom") if axis == 0 else (
                "left" if (a[0] + b[0]) < 0 else "right")
            side = side or default
            sign = -1 if side in ("left", "top") else 1
            start = self.min[transverse] if sign < 0 else self.max[transverse]
            direction = np.eye(2)[transverse] * sign
        else:
            delta = (b - a) / np.linalg.norm(b - a)
            direction = np.array([-delta[1], delta[0]]) * flip
        text_width = .63 * 14 * len(caption)
        for rung in range(lane, lane + 36):
            if axis is None:
                offset = direction * (21 + 25 * rung)
                p, q = a + offset, b + offset
            else:
                p, q = a.copy(), b.copy()
                p[transverse] = q[transverse] = start + sign * (27 + 29 * rung)
            loc = (p + q) / 2 + np.array([-text_width / 2, -5])
            short = np.linalg.norm(q - p) < text_width + 21 or axis == 1
            if short:
                if axis == 1:
                    loc[0] = p[0] + (8 if sign > 0 else -text_width - 8)
                    loc[1] += 8
                else:
                    loc = max((p,q), key=lambda x:x[0]) + [9,-5]
            if self.overlap(self.box(loc, caption)):
                continue
            if axis is not None:
                span = sorted([p[axis],q[axis]])
                key = (axis, round(p[transverse], 4))
                if any(k == key and span[0] < hi+8 and span[1] > lo-8 for k,lo,hi in self.lines):
                    continue
                self.lines.append((key,*span))
            self.track(p,q)
            ex = []
            for source, dest in ((a,p),(b,q)):
                vector = dest - source
                length = np.linalg.norm(vector)
                if length > 3:
                    normal = vector / length
                    self.track(dest + normal * 5)
                    ex.append(seg(source + normal * 3, dest + normal * 5, "extension"))
            self.content.append("".join(ex) + seg(p,q,"dimension") + self.store(loc, caption, attrs=attrs))
            return
        raise ValueError("dimension lane placement exhausted")

    def angle(self, a, b, caption, attrs, lane=0, reference=None):
        delta = b-a
        direction = np.sign(delta[0])
        ray = np.asarray(reference) - a if reference is not None else np.array([direction,0])
        if np.linalg.norm(ray) < 1e-6:
            raise ValueError("angle reference ray is degenerate")
        begin = atan2(ray[1],ray[0])
        finish = atan2(delta[1],delta[0])
        diff = (finish - begin + pi) % (2*pi) - pi
        if abs(diff) < 1e-6:
            raise ValueError("degenerate angle annotation")
        straight = np.array([cos(begin),sin(begin)])
        slope = np.array([cos(finish),sin(finish)])
        middle = (begin + diff*.5)
        for i in range(lane, lane + 24):
            r = 27 + i*12
            p,q = a+r*straight,a+r*slope
            arc_label = a + (r+13)*np.array([cos(middle),sin(middle)])
            loc = arc_label + [3 if direction > 0 else -(.63*14*len(caption)+3),4]
            if self.overlap(self.box(loc,caption)):
                continue
            self.track(p,q,a+(r+5)*straight,a+(r+5)*slope)
            curve = f'<path class="dimension" d="M {coord(p)} A {r} {r} 0 0 {int(diff>0)} {coord(q)}"/>'
            self.content.append(seg(a,a+(r+5)*straight,"extension")+seg(a,a+(r+5)*slope,"extension")
                                +curve+self.store(loc,caption,attrs=attrs))
            return
        raise ValueError("angle placement exhausted")

    def mark(self, center, radius=7, css="center"):
        x,y = center
        return seg([x-radius,y],[x+radius,y],css)+seg([x,y-radius],[x,y+radius],css)

    def datum(self, p, name, preferred=None):
        w = len(name)*6.8
        heading = p / np.linalg.norm(p) if np.linalg.norm(p) > 1 else np.array([1., -1.])
        shifts = [np.asarray(preferred)] if preferred else []
        heading_angle = atan2(heading[1],heading[0])
        bearings = [heading_angle + n*pi/8 for n in (0,1,-1,2,-2,3,-3,4,-4,5,-5,6,-6,7,-7,8)]
        shifts += [s * np.array([cos(angle),sin(angle)]) + [-w/2,4]
                   for s in (13,19,26,36,49,64,82,105,133) for angle in bearings]
        for shift in shifts:
            loc = p + shift
            box = self.box(loc,name,11)
            if not self.overlap(box):
                tail = np.array([np.clip(p[0],box[0]+3,box[2]-3),loc[1]-4])
                return self.mark(p,3.8)+seg(p,tail,"extension")+self.store(loc,name,"datum",font=11)
        raise ValueError(f"could not position datum {name}")

    def radial(self, edge, caption, attrs, *, bearing=None, lane=0, rim=None):
        p = self.project(edge.center)
        angles = [edge.angle + edge.sweep * f for f in (.5,.27,.73,.12,.88)]
        if bearing is not None:
            angles.insert(0,np.deg2rad(bearing))
        candidates = []
        width = .63*14*len(caption)
        for rung in range(lane,lane+12):
            for theta in angles:
                if not edge.includes(theta):
                    continue
                direction = np.array([cos(theta), -sin(theta)])
                tip = p + direction*edge.radius*self.scale
                elbow = tip + direction*(24+rung*15)
                sign = 1 if direction[0] >= 0 else -1
                loc = elbow + [5 if sign > 0 else -width-5,-4]
                box = self.box(loc,caption)
                if self.overlap(box):
                    continue
                inside = int(self.min[0]<loc[0]<self.max[0] and self.min[1]<loc[1]<self.max[1])
                if rim and inside and rung < 3:
                    continue
                candidates.append((rung+inside*2,tip,elbow,loc,sign,box))
            if candidates and rung >= min(c[0] for c in candidates):
                break
        if not candidates:
            raise ValueError("radius leader placement exhausted")
        _,tip,elbow,loc,sign,_ = min(candidates,key=lambda c:c[0])
        stub = elbow+[sign*(width+10),0]
        self.track(tip,elbow,stub)
        self.content.append(seg(stub,elbow,"extension")+seg(elbow,tip,"leader")+self.store(loc,caption,attrs=attrs))


def relation_notes(spec, plan):
    output = [f"Set {plan.origin} as the sketch datum. Connect the P labels in numeric order and close the contour.",
              "P and W labels mark the untrimmed intersections. Retain tangent minor fillets at the indicated corners."]
    output.extend(plan.notes)
    if any(key.startswith("window_") for key in spec["profiles"]):
        output.append("For each W series, connect its untrimmed vertices in order and close the window.")
    if any(key.startswith("slot_") for key in spec["profiles"]):
        output.append("Slot endpoints are cap centers. Join the outward semicircles with their common external tangents.")
    return output


def render(spec, features, profiles, body):
    points = {name: np.asarray(p, dtype=float) for name,p in spec["construction"].items()}
    ext = extrema([features[name] for name in profiles["outer"]])
    low = np.array([item[0][axis] for axis,item in enumerate(ext)])
    high = np.array([item[1][axis] for axis,item in enumerate(ext)])
    plan = make_plan(spec,features)
    overrides = spec.get("annotation_hints",{})
    for item in plan.dimensions:
        hints = overrides.get(item["id"],{})
        item.update({key:value for key,value in hints.items() if key in ("side","flip","lane","bearing")})
        if hints.get("anchor") in item.get("members", []):
            item["a"] = hints["anchor"]
    views = []
    radius_notes = []
    for view_name, heading in (("profile","OUTER PROFILE"),("features","HOLES AND INTERIOR FEATURES")):
        dims = [d for d in plan.dimensions if d["view"]==view_name]
        if not dims:
            continue
        view = SheetView(low,high)
        view.avoid_geometry(features)
        guides, marks = [], []
        for group, loop in profiles.items():
            if group == "outer" or group.startswith("window_"):
                names = [feature.removesuffix("-side") for feature in loop if feature.endswith("-side")]
                guides.extend(seg(view.project(points[a]),view.project(points[b]),"construction")
                              for a,b in zip(names,names[1:]+names[:1]))
            if group.startswith("slot_"):
                prefix = "S" + group.split("_")[1]
                guides.append(seg(view.project(points[prefix+"A"]),view.project(points[prefix+"B"]),"center"))
        if view_name == "features":
            for name in profiles["holes"]:
                edge = features[name]
                marks.append(view.mark(view.project(edge.center),edge.radius*view.scale+5))
        if spec["id"]=="SW-002" and "H1" in points:
            marks.extend((seg([view.min[0]-13,0],[view.max[0]+13,0],"center"),
                          seg([0,view.min[1]-13],[0,view.max[1]+13],"center")))
        names = {name for dim in dims for name in (dim.get("a"),dim.get("b")) if name in points}
        if view_name=="profile":
            names.update(name for name in points if name.startswith("P"))
        else:
            names.update(name for name in points if name.startswith(("H","S","W")))
        for name in points:
            if name in names:
                p = view.project(points[name])
                # Pin locations are part of the sheet and carry the visible quadrant for reconstruction.
                marks.append(f'<circle data-datum="{escape(name)}" cx="{p[0]:.4f}" cy="{p[1]:.4f}" r="1.35" fill="#406d84"/>')
        for dim in sorted(dims,key=lambda d: {"angle":0,"aligned":1,"radius":2,"diameter":2,"horizontal":3,
                                               "vertical":3,"overall":4}[d["kind"]]):
            kind = dim["kind"]
            caption = caption_for(dim,measurement(dim,points,features,ext))
            attrs = f'data-dimension="{dim["id"]}"'
            if kind in ("radius","diameter"):
                members = dim["members"]
                # Place one leader per size. The drawing identifies every corresponding feature.
                view.radial(features[dim["a"]],caption,attrs,bearing=dim.get("bearing"),lane=dim.get("lane",0))
                tokens = [m.removesuffix("-fillet").replace("-cap-"," cap ") for m in members]
                radius_notes.append((dim["id"],caption, tokens))
            elif kind=="overall":
                axis = dim["axis"]
                a,b = (view.project(p) for p in ext[axis])
                view.linear(a,b,caption,attrs,axis=axis,side=dim.get("side") or ("bottom" if axis==0 else "left"),
                            lane=dim.get("lane",0))
            else:
                a,b = (view.project(points[dim[k]]) for k in ("a","b"))
                if kind=="angle":
                    view.angle(a,b,caption,attrs,lane=dim.get("lane",0))
                else:
                    axis = {"horizontal":0,"vertical":1}.get(kind)
                    flip = dim.get("flip")
                    if flip is None:
                        normal = np.array([a[1]-b[1], b[0]-a[0]])
                        flip = 1 if normal @ (a+b)>=0 else -1
                    view.linear(a,b,caption,attrs,axis=axis,side=dim.get("side"),flip=flip,lane=dim.get("lane",0))
        for name in points:
            if name in names:
                marks.append(view.datum(view.project(points[name]),name))
        style = 'feature-view' if view_name=="features" else 'profile-view'
        views.append((view,heading,style,view_name,body(features,profiles,view.project,view.scale),"".join(guides),
                      "".join(marks+view.content)))

    return compose(spec,plan,views,radius_notes),plan,ext


def compose(spec,plan,views,radius_notes):
    pad = 35
    top = 104
    shapes, guides, dims, headings = [], [], [], []
    width = max(900, max(np.ptp(np.asarray(v.extents),axis=0)[0] for v,*_ in views)+pad*2)
    for view, title, style, view_name, part, guide, annotations in views:
        lower, upper = np.min(view.extents,axis=0),np.max(view.extents,axis=0)
        dx = (width - (upper[0]-lower[0]))/2 - lower[0]
        dy = top + 31 - lower[1]
        transform = f'translate({dx:.4f} {dy:.4f})'
        headings.append(label([pad,top-4],title,"view-title"))
        shapes.append(f'<g class="{style}" transform="{transform}">{part}</g>')
        guides.append(f'<g transform="{transform}">{guide}</g>')
        dims.append(f'<g transform="{transform}" data-view="{view_name}">{annotations}</g>')
        top = dy + upper[1] + 57
    dims.append(label([pad,top-12],"CONSTRUCTION AND RELATIONSHIPS","view-title"))
    for note in relation_notes(spec,plan):
        for line in wrap(note,width=max(84,int((width-70)/7))):
            dims.append(label([pad,top+8],line,"note"))
            top+=19
    for ident,caption,members in radius_notes:
        message = f"{caption} applies to {', '.join(members)}."
        bits = wrap(message,width=max(84,int((width-70)/7)))
        rows = " ".join(f'<tspan x="{pad}" dy="{0 if n==0 else 19}">{escape(bit)}</tspan>'
                        for n,bit in enumerate(bits))
        dims.append(f'<text x="{pad}" y="{top+8}" class="note" data-size-note="{ident}">{rows}</text>')
        top+=19*len(bits)
    for i, rule in enumerate(plan.relations):
        if i%3==0:
            top+=19
        column=i%3
        x=pad+column*(width-2*pad)/3
        note=relationship_text(rule)
        # Each relationship remains machine-auditable and visible on the sheet.
        short=wrap(note,width=max(30,int((width-85)/3/7)))
        dims.append(f'<text x="{x}" y="{top+8}" class="note" data-relation="{i}">'
                    + " ".join(f'<tspan x="{x}" dy="{0 if n==0 else 16}">{escape(segment)}</tspan>'
                               for n,segment in enumerate(short))+'</text>')
        if column==2 or i==len(plan.relations)-1:
            top+=34
    height=top+34
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.4f} {height:.4f}" role="img" aria-labelledby="drawing-title">
<title id="drawing-title">{escape(spec["id"]+" "+spec["title"])}</title>
<style>{STYLE}</style>{DEFS}<rect width="{width}" height="{height}" fill="white"/>
{label([pad,31],spec["id"]+"  /  PLAN VIEWS  ·  MILLIMETERS  ·  ( ) REFERENCE","sheet-id")}
{label([pad,60],spec["title"],"heading")}
{"".join(headings+shapes)}
<g id="construction" visibility="hidden">{"".join(guides)}</g>
<g id="dimensions">{"".join(dims)}</g></svg>'''


def engineering_drawing(spec, features, profiles, body):
    svg, plan, ext = render(spec,features,profiles,body)
    report = verify_printed(spec,plan,features,svg,ext)
    return svg, plan.json(), report
