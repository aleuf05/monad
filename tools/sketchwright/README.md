# Sketchwright Sprint Zero

See the [Sprint One Foundry return packet](FOUNDRY.md) for the current production deployment and worker instructions.

**Engineering return packet for the Admiral and Old Captain**

Sketchwright is live on GRANITE at [cameronlampley.com/sketchwright](https://cameronlampley.com/sketchwright/). Open **Sketchwright** from the [Fleet Monad homepage](https://cameronlampley.com/). The viewer opens on SW-001, an intermediate asymmetric tri-lobe bracket with a 100 × 80 mm envelope. Use the dimension and construction toggles, zoom controls, and reconstruction notes. The answer panel reveals the DXF download.

[Exercise specification](https://cameronlampley.com/sketchwright/exercise.json) · [Dimensioned SVG](https://cameronlampley.com/sketchwright/SW-001.svg) · [Verification results](https://cameronlampley.com/sketchwright/verification.json) · [Chromium screenshot](https://cameronlampley.com/sketchwright/browser-screenshot.png)

## Repository and launch

The source is in `/home/cgl/dev/monad/tools/sketchwright` in the [Monad repository](https://github.com/aleuf05/monad). Caddy serves `/home/cgl/dev/monad/web/sketchwright` directly on GRANITE. The viewer needs only a browser and the existing static site.

```sh
cd /home/cgl/dev/monad/tools/sketchwright
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python build.py
.venv/bin/python browser_test.py --screenshot ../../web/sketchwright/browser-screenshot.png
```

`build.py --output /absolute/path` writes the generated assets to an alternate filesystem directory for inspection. The default writes to the permanent Caddy web root. The source JSON contains 13 driving values in millimeters and 3 derived references. It defines primitives, datum coordinates, relationships, branch rules, profiles, annotations, and exercise metadata.

## Architecture and dependency reconnaissance

| Candidate | GRANITE result and decision |
| --- | --- |
| CadQuery / OpenCascade | CadQuery 2.8.0 installed from wheels in a Python 3.12 virtual environment on Ubuntu 24.04.5 x86-64. Its OpenCascade bindings validated exact circular edges, wires, faces, clearances, and face intersections. The install pulls a sizable OpenCascade/VTK dependency set. Build and verification only. [CadQuery documentation](https://cadquery.readthedocs.io/en/stable/importexport.html) |
| ezdxf | 1.4.5 installed from a wheel. Native DXF LINE, ARC and CIRCLE exports keep exact support geometry and use millimeter units. SVG holds the annotations, while the answer DXF contains solution geometry on OUTER, CUTOUT, and HOLES layers. Fixed ezdxf metadata gives byte-for-byte reproducibility. [ezdxf ARC documentation](https://ezdxf.mozman.at/docs/dxfentities/arc.html) |
| FreeCAD Sketcher | FreeCAD and its CLI were absent from PATH, and the configured APT cache reported no `freecad` candidate. A comparable native Sketcher check would require installing a FreeCAD distribution or running it elsewhere. SciPy provided independent reconstruction for Sprint Zero. [FreeCAD Sketcher workbench](https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Sketcher_Workbench.md) |
| NumPy / SciPy | NumPy arrived as a dependency. SciPy 1.18.1 installed from a wheel and solves the published dimensional and geometric equations. No compiler or system package installation was needed. |
| SVG | Generated with Python from the same line and arc model as the DXF. Caddy serves it directly. No graphics library is needed in the browser. |
| Flask / FastAPI | Flask 3.1.3 and FastAPI 0.168.0 imported in the reconnaissance environment. GRANITE also has distribution FastAPI 0.101.0. Static SVG, JSON, HTML and JavaScript cover Sprint Zero, so neither framework is in the build or runtime stack. |
| Playwright | 1.66.0 installed for browser acceptance tests. Its matching Chromium build required a separate download. |

`model.py` constructs the closed-form geometry. `drawing.py` projects that geometry into SVG and emits driving labels and derived references. `verify.py` checks topology with OpenCascade and reconstructs the support geometry from separately written equations using SciPy. `build.py` audits the drawing text, exports and re-reads the reference DXF, and compares repeated generations.

## Measured acceptance results

| Check | Observed result |
| --- | --- |
| Outer boundary, rounded cutout and three holes | 5 valid closed OpenCascade wires. Maximum endpoint closure residual **1.78 × 10⁻¹⁵ mm** |
| Unintended intersections and containment | Cutout and holes wholly inside the outer face, disjoint interior faces. Minimum boundary separation **7.00 mm**. Minimum nonadjacent edge separation **6.57 mm** |
| Hole size and concentricity | Three **Ø10 mm** holes at A (0, 0), B (76, 0), and C (30, 56), verified against the independent reconstruction |
| Arc radii and tangency | Maximum radius error **0 mm**. All **14** joints tangent within **8.33 × 10⁻¹⁶ rad** |
| Drawing dimensions | **16** unique values, including three references, verified in the emitted SVG. Maximum driving mismatch **0 mm**. The repeated PQ ordinate displays in both rows |
| DXF round trip | **8 ARC, 6 LINE, 3 CIRCLE**. Maximum coordinate/radius residual **3.55 × 10⁻¹⁵ mm** |
| Repeated build | SVG and DXF byte-identical from the same input |
| Browser | Chromium **160.0.8195.19** passed live homepage navigation, rendering and label bounds, dimension/construction toggles, zoom/pan/reset, status, answer reveal and both downloads. Desktop **1600 × 1180** and mobile **390 × 844** |

Positional tests use **0.0001 mm** and the tangency test uses **0.0001 rad**.

## Independent reconstruction

SciPy solved a reduced system of **39 variables and 39 equations**, full rank **39**, with **0 remaining degrees of freedom**, **0 redundant equations**, and **0 observed conflicts**. All **12** perturbed starts converged to the selected solution. Maximum equation residual was **4.44 × 10⁻¹⁵** in the native equation units. The largest reconstructed point or radius deviation from the closed-form geometry was **1.00 × 10⁻¹⁴ mm**.

The variable system covers the datums, lobe and hole radii, relief center, three selected tangent normals, and three fillet centers. Hole centers are eliminated by concentricity. Line contacts and trimmed arc endpoints are derived from the uniquely located geometric supports and checked against the authoritative shape. The relief equations have two reflected centers and the specification selects the one below AB. Each equal-radius pair has two common external tangents and the specification selects the right-hand one in traversal order. The signed internal triangle offsets intersect uniquely at each corner. The prescribed arc directions resolve the complementary trims. These checks leave **0 unresolved branches** for SW-001.

The reported rank and redundancy apply to these reduced equations. The Admiral's manual reconstruction and native Onshape fully constrained status remain the practical acceptance gate. No FreeCAD or Onshape solver was exercised. The displayed DXF is concealed in the interface and lives at a public static URL. The exercise and independent equation set are specific to this topology, and dimension placement is authored in the source.

## Recommended next sprint

Run an observed Onshape reconstruction before authoring SW-002. Record how the parent construction, fillets and trims behave in the native solver and capture the resulting fully constrained sketch. Use that run to refine the reconstruction instructions and confirm a reusable verification workflow for a second topology.
