# Sketchwright Sprint 1.1 engineering return

[SW-007 Crank Link](https://cameronlampley.com/sketchwright/exercise.html?id=SW-007) is the primary demonstration and has a direct link from the [Fleet Monad homepage](https://cameronlampley.com/). The Foundry and the exercise library remain at their existing URLs. All six published Foundry exercises were retrofitted. SW-001 also has an optional-coordinate, conventional cutout detail in its viewer. All seven authoritative DXF files are unchanged.

| Exercise | Dimensioning approach | Driving / reference labels | Reduced rank | Max error from printed values |
| --- | --- | ---: | ---: | ---: |
| [SW-007 Crank Link](https://cameronlampley.com/sketchwright/exercise.html?id=SW-007) | Outer profile and pivot-center views. Inclined length and angles, parallel/equal sides, stepped nose and grouped radii | 19 / 2 | 26/26 | 4.38 × 10⁻⁶ mm |
| [SW-002 Cross Indexer](https://cameronlampley.com/sketchwright/exercise.html?id=SW-002) | Orthogonal mounting plate with two symmetry axes, centered arm widths and center-to-center hole spans | 9 / 2 | 34/34 | 1.31 × 10⁻¹³ mm |
| [SW-004 Tapered Link](https://cameronlampley.com/sketchwright/exercise.html?id=SW-004) | Inclined outline and asymmetric slot placement, with slot end-center span, angle and radius | 28 / 2 | 26/26 | 1.30 × 10⁻⁵ mm |
| [SW-001 Asymmetric Tri-lobe Bracket](https://cameronlampley.com/sketchwright/sw-001.html) | Tangent circular arcs and a dimensioned rounded triangular cutout detail tied to datum A | 13 / 3 | 39/39 | 1.00 × 10⁻¹⁴ mm |

Every existing Foundry profile passed exact OpenCascade geometry checks during retrofit. SW-003, SW-005 and SW-006 also passed drawing reconstruction, with respective maximum geometry errors of 2.98 × 10⁻⁶, 5.70 × 10⁻⁶ and 1.42 × 10⁻¹³ mm. The usual 0.0001 mm positional and 0.0001 rad tangency tests still apply. Some inclined values carry up to five decimal places to preserve that positional tolerance after several linked stages.

## How it works

The dimension plan consumes the exact profile, untrimmed intersections and feature centers. Horizontal and vertical lane dimensions, aligned lengths, angles, arc and bore leaders, repeated feature notes, center marks, construction lines and rounded overall references come from that model. SW-007 and SW-002 have authored strategies for parallelism, equality and symmetry. Generic exercises use a feature-relative chain with aligned lengths and inclinations for non-orthogonal segments. Pivot and interior dimensions appear in a second orthographic view to keep the outline readable.

The layout searches external lanes, avoids shared spans in the same lane, checks estimated text boxes against other labels and against the geometry trace, and increases the drawing extents to fit. Extension lines are staggered by lane. Some extensions may cross other lines in dense profiles. An exercise specification can set `annotation_hints` by dimension ID, using `side`, `lane`, `flip`, `bearing`, or a different member as the `anchor` of a repeated radial callout. Layout uses sampled stroke bounds for avoidance. The authoritative profile and DXF still use exact line and circular geometry.

The verifier reads the numerical callouts, their direction from the visible datum geometry, and the published relationship and repeated-size notes from the actual SVG. It solves the resulting reduced supports, reconstructs the hole and tangent fillet geometry with the independent solver, and compares the result to the exact model. The supplementary X/Y table is outside that pipeline. Removing a driving label, relationship note, or size assignment, or changing a visible dimension, caused the test build to fail.

## Deployment and evidence

The Python worker still runs as `sketchwright.service` on GRANITE. The updated publication pipeline verifies its dimensioned drawing before publication and checks deterministic SVG and DXF generation. Rebuild existing sheets with `retrofit_dimensions.py`; it verifies all entries first and preserves their DXFs. Run `dimension_browser_test.py` for deployed viewer acceptance.

[Crank Link screenshot](https://cameronlampley.com/sketchwright/evidence/sw-007-dimensioned.png) · [Cross Indexer screenshot](https://cameronlampley.com/sketchwright/evidence/sw-002-dimensioned.png) · [Tapered Link screenshot](https://cameronlampley.com/sketchwright/evidence/sw-004-dimensioned.png) · [Tri-lobe Bracket screenshot](https://cameronlampley.com/sketchwright/evidence/sw-001-dimensioned.png)

Chromium checked label bounds, default visibility, optional coordinates, independent construction/dimension controls, SVG download and the Crank Link viewer at a 390 px viewport. The Admiral’s manual reconstruction of the new Crank Link sheet remains the practical readability gate. An accepted native Onshape rebuild of SW-001 from its previous sheet remains on record.
