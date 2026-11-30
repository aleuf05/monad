import * as THREE from "./vendor/three.module.min.js";

// A swept surface follows the graph edge exactly at both ends. Spatial
// deformation is shared by skin, armor, eyes and fins at touching points.
const TAU = Math.PI * 2;
const Y = new THREE.Vector3(0, 1, 0);
const Z = new THREE.Vector3(0, 0, 1);
const V = values => new THREE.Vector3(...values);

export function swept(edge, parts, detail, palette, mineral) {
  const from = parts[edge.a], to = parts[edge.b];
  const start = V(from.position), end = V(to.position);
  const length = start.distanceTo(end);
  if (length < .02) return null;
  const axis = end.clone().sub(start).normalize();
  const middle = start.clone().lerp(end, .5);
  middle.y += edge.bend * Math.min(1, length / 40);
  const curve = new THREE.QuadraticBezierCurve3(start, middle, end);
  const sides = mineral ? 6 : 10;
  const longitudinal = edge.kind === "spine";
  const fromRadius = from.kind === "mantle" ? Math.min(from.radius * .36, 23)
    : from.kind === "polyp" ? from.radius * .50
    : (from.kind === "head" || from.kind === "nucleus") && !longitudinal ? from.radius * .43 : from.radius;
  const root = Math.min(fromRadius, longitudinal ? 35 : Math.max(to.radius * 1.15, length * .33));
  const tip = Math.min(to.radius, to.kind === "polyp" ? to.radius * .55 : 33);
  const elongation = longitudinal ? 1.14 : .83;
  const positions = [], normals = [], colors = [], indices = [];
  const side = new THREE.Vector3(), dorsal = new THREE.Vector3(), radial = new THREE.Vector3();
  const color = new THREE.Color();
  for (let i = 0; i <= detail; i++) {
    const t = i / detail;
    const center = curve.getPoint(t);
    const tangent = curve.getTangent(t);
    side.crossVectors(tangent, Math.abs(tangent.y) > .96 ? Z : Y).normalize();
    dorsal.crossVectors(side, tangent).normalize();
    const fullness = 1 + Math.sin(Math.PI * t) * (longitudinal ? .24 : .14);
    const radius = THREE.MathUtils.lerp(root, tip, t ** .72) * fullness;
    for (let j = 0; j < sides; j++) {
      const theta = j * TAU / sides;
      const u = Math.cos(theta), v = Math.sin(theta);
      radial.copy(side).multiplyScalar(u * elongation).addScaledVector(dorsal, v * .83);
      positions.push(center.x + radial.x * radius, center.y + radial.y * radius, center.z + radial.z * radius);
      radial.normalize();
      normals.push(radial.x, radial.y, radial.z);
      color.copy(palette.belly).lerp(palette.skin, THREE.MathUtils.clamp(radial.y + .26, 0, 1));
      color.multiplyScalar(.76 + .22 * (1 - t) + .10 * Math.sin(t * 16 + theta * 2));
      colors.push(color.r, color.g, color.b);
      if (i < detail) {
        const a = i * sides + j, b = i * sides + (j + 1) % sides;
        indices.push(a, a + sides, b, b, a + sides, b + sides);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setIndex(indices);
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  return {geometry, axis, curve};
}

export function finSheet(curve, span, sign, palette) {
  const points = [], colors = [], indices = [];
  const p = new THREE.Vector3(), across = new THREE.Vector3();
  const color = new THREE.Color();
  const rows = 8;
  for (let i = 0; i <= rows; i++) {
    const t = i / rows;
    const taper = Math.sin(Math.PI * t) ** .72;
    const center = curve.getPoint(t);
    across.crossVectors(curve.getTangent(t), Y).normalize();
    for (let j = 0; j < 3; j++) {
      const u = j / 2;
      p.copy(center).addScaledVector(across, sign * span * taper * u);
      p.y += taper * span * .46 * u + Math.sin(t * 17) * span * .07 * u;
      points.push(p.x, p.y, p.z);
      color.copy(palette.skin).lerp(palette.accent, u * .78).multiplyScalar(.62 + .26 * (i % 2));
      colors.push(color.r,color.g,color.b);
    }
    for (let j = 0; i < rows && j < 2; j++) {
      const a = i * 3 + j;
      indices.push(a,a+1,a+3,a+1,a+4,a+3);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setIndex(indices);
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  geometry.computeVertexNormals();
  return geometry;
}

export function bindMotion(material, motion, phenotype, scale) {
  const {phase, radial, swimmer, recursive} = phenotype;
  const frequency = swimmer ? .016 : recursive ? .012 : .021;
  material.onBeforeCompile = shader => {
    shader.uniforms.creatureTime = motion.time;
    shader.uniforms.poseBlend = motion.blend;
    shader.uniforms.creaturePhase = {value: phase};
    shader.uniforms.creatureScale = {value: scale};
    shader.uniforms.wave = {value: [frequency, radial ? .8 : 1.65, swimmer ? .75 : .28]};
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>
        uniform float creatureTime, poseBlend, creaturePhase, creatureScale;
        uniform vec3 wave;
        attribute vec3 previousPosition;`)
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        transformed = mix(previousPosition, position, poseBlend);
        vec3 p = transformed;
        float phase = creatureTime * wave.y + creaturePhase;
        float amount = creatureScale * clamp(length(p.xz) / (creatureScale * 9.0), 0.18, 1.6);
        float trail = p.x * wave.x + p.z * (0.012 + wave.z * 0.012);
        transformed.y += (sin(phase - trail) - sin(creaturePhase - trail)) * amount;
        transformed.z += (sin(phase * 0.86 - p.x * wave.x) - sin(creaturePhase * 0.86 - p.x * wave.x)) * amount * wave.z;`);
  };
}
