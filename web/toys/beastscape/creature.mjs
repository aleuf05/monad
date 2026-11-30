import * as THREE from "./vendor/three.module.min.js";
import {OrbitControls} from "./vendor/OrbitControls.js";
import {mergeGeometries} from "./vendor/BufferGeometryUtils.js";
import {interpret} from "./anatomy.mjs";

const canvas = document.querySelector("#creatureCanvas");
const viewport = document.querySelector("#creatureViewport");
const description = document.querySelector("#creatureDescription");
const motion = document.querySelector("#creatureMotion");
const view = document.querySelector("#creatureView");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
motion.checked = !reduceMotion.matches;

const palettes = [
  [0xc9694e, 0xf6cd91, 0x58f9da], [0x729492, 0xc7f0d3, 0xffcb79],
  [0x996848, 0xf8c983, 0x97dafe], [0x8c729d, 0xe1b5cf, 0x81ffdf],
  [0x597691, 0xb1d8e6, 0xffcf96], [0x6c8567, 0xdcdd9f, 0xffac61]
];
let renderer, controls, scene, camera, creature, activeGraph;
let frame = 0, rebuild = 0, visible = false, pulseMaterial;
const sphere = new THREE.SphereGeometry(1, 16, 12);
const largeSphere = new THREE.SphereGeometry(1, 28, 20);
const up = new THREE.Vector3(0, 1, 0);

function makeTissue(connection, parts, steps) {
  const start = new THREE.Vector3(...parts[connection.a].position);
  const end = new THREE.Vector3(...parts[connection.b].position);
  const span = start.distanceTo(end);
  const axis = end.clone().sub(start).normalize();
  if (span < .01) return null;
  const mid = start.clone().lerp(end, .5);
  mid.y += connection.bend;
  const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
  const geometry = new THREE.TubeGeometry(curve, steps, 1, 8, false);
  const position = geometry.attributes.position;
  const tip = parts[connection.b].radius;
  const base = Math.min(parts[connection.a].radius, Math.max(tip * 1.34, Math.min(16, span * .32)));
  const vertex = new THREE.Vector3();
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const center = curve.getPointAt(t);
    const radius = THREE.MathUtils.lerp(base, tip, t ** .78) * (1 + .17 * Math.sin(Math.PI * t));
    for (let j = 0; j <= 8; j++) {
      const index = i * 9 + j;
      vertex.fromBufferAttribute(position, index).sub(center).multiplyScalar(radius).add(center);
      position.setXYZ(index, vertex.x, vertex.y, vertex.z);
    }
  }
  geometry.computeVertexNormals();
  const normals = geometry.attributes.normal;
  const seam = new THREE.Vector3();
  for (let i = 0; i <= steps; i++) {
    const start = i * 9, end = start + 8;
    seam.fromBufferAttribute(normals, start).add(vertex.fromBufferAttribute(normals, end)).normalize();
    normals.setXYZ(start, seam.x, seam.y, seam.z);
    normals.setXYZ(end, seam.x, seam.y, seam.z);
  }
  return {geometry, axis};
}

function ellipsoid(group, material, point, radii) {
  const mesh = new THREE.Mesh(radii[0] > 24 ? largeSphere : sphere, material);
  mesh.position.copy(point);
  mesh.scale.set(...radii);
  group.add(mesh);
  return mesh;
}

function disposeCreature() {
  if (!creature) return;
  const materials = new Set();
  creature.traverse(mesh => {
    if (!mesh.isMesh) return;
    if (mesh.geometry !== sphere && mesh.geometry !== largeSphere) mesh.geometry.dispose();
    if (mesh.isInstancedMesh) mesh.dispose();
    materials.add(mesh.material);
  });
  for (const material of materials) material.dispose();
  scene.remove(creature);
}

function createCreature(graph) {
  const anatomy = interpret(graph);
  const [base, highlight, light] = palettes[graph.type];
  const skin = new THREE.MeshPhysicalMaterial({color: base, roughness: .43, clearcoat: .34});
  const shell = new THREE.MeshPhysicalMaterial({color: highlight, roughness: .39, clearcoat: .48});
  const pupil = new THREE.MeshStandardMaterial({color: 0x081819, roughness: .17});
  pulseMaterial = new THREE.MeshStandardMaterial({color: light, emissive: light, emissiveIntensity: .55});
  const model = new THREE.Group();
  const group = new THREE.Group();
  model.add(group);
  const directions = new Map();
  const tubes = [];
  const steps = anatomy.connections.length > 250 ? 4 : 8;
  for (const connection of anatomy.connections) {
    const tissue = makeTissue(connection, anatomy.parts, steps);
    if (!tissue) continue;
    tubes.push(tissue.geometry);
    directions.set(connection.b, tissue.axis);
  }
  if (tubes.length) {
    group.add(new THREE.Mesh(mergeGeometries(tubes), skin));
    for (const tube of tubes) tube.dispose();
  }
  anatomy.parts.forEach((part, i) => {
    const origin = new THREE.Vector3(...part.position);
    const r = part.radius;
    const axis = directions.get(i) || up;
    if (part.kind === "mantle") {
      ellipsoid(group, skin, origin, [r * 1.21, r * .79, r]);
      ellipsoid(group, shell, origin.clone().addScaledVector(up, r * .38), [r * .95, r * .55, r * .83]);
      for (let j = 0; j < 9; j++) {
        const angle = j * Math.PI * 2 / 9;
        const point = origin.clone().add(new THREE.Vector3(Math.cos(angle) * r * .81, r * .63, Math.sin(angle) * r * .71));
        ellipsoid(group, pulseMaterial, point, [r * .077, r * .048, r * .077]);
      }
      const eyeCenter = origin.clone().add(new THREE.Vector3(0, r * .24, r * .78));
      for (const side of [-1, 1]) {
        const eye = eyeCenter.clone().add(new THREE.Vector3(side * r * .43, 0, 0));
        ellipsoid(group, skin, eye, [r * .32, r * .29, r * .26]);
        eye.z += r * .16;
        ellipsoid(group, pulseMaterial, eye, [r * .23, r * .21, r * .16]);
        eye.z += r * .13;
        ellipsoid(group, pupil, eye, [r * .068, r * .16, r * .054]);
      }
    } else if (part.kind === "sensor" || part.kind === "crest") {
      ellipsoid(group, shell, origin, [r * .86, r * 1.52, r * .86]).quaternion.setFromUnitVectors(up, axis);
      ellipsoid(group, pulseMaterial, origin.clone().addScaledVector(axis, r * .95), [r * .5, r * .5, r * .5]);
    } else {
      ellipsoid(group, skin, origin, [r, r * (part.kind === "body" ? 1.42 : 1.03), r]).quaternion.setFromUnitVectors(up, axis);
    }
  });
  for (const geometry of [sphere, largeSphere]) {
    for (const material of [skin, shell, pupil, pulseMaterial]) {
      const parts = group.children.filter(mesh => mesh.geometry === geometry && mesh.material === material);
      if (!parts.length) continue;
      const batch = new THREE.InstancedMesh(geometry, material, parts.length);
      parts.forEach((mesh, index) => {
        mesh.updateMatrix();
        batch.setMatrixAt(index, mesh.matrix);
      });
      group.remove(...parts);
      group.add(batch);
    }
  }
  const bounds = new THREE.Box3().setFromObject(group);
  group.position.copy(bounds.getCenter(new THREE.Vector3()).negate());
  const size = bounds.getSize(new THREE.Vector3()).length();
  model.userData.radius = size / 2;
  return model;
}

function paint(time = 0) {
  if (!creature) return;
  const t = motion.checked ? time / 1000 : 0;
  creature.scale.set(1 + .019 * Math.sin(t * 2), 1 + .055 * Math.sin(t * 2), 1 + .019 * Math.sin(t * 2));
  creature.rotation.z = .036 * Math.sin(t * 1.1);
  pulseMaterial.emissiveIntensity = .6 + .22 * Math.sin(t * 2);
  renderer.render(scene, camera);
}

function tick(time) {
  frame = 0;
  if (!visible || document.hidden || view.value !== "creature") return;
  paint(time);
  if (motion.checked) frame = requestAnimationFrame(tick);
}

function requestPaint() {
  if (!frame && renderer) frame = requestAnimationFrame(tick);
}

function resize() {
  if (!renderer || !viewport.clientWidth || !viewport.clientHeight) return;
  camera.aspect = viewport.clientWidth / viewport.clientHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(viewport.clientWidth, viewport.clientHeight, false);
  requestPaint();
}

function show(graph) {
  const first = !creature;
  disposeCreature();
  creature = createCreature(graph);
  scene.add(creature);
  const radius = creature.userData.radius;
  const ratio = radius / (activeGraph?.radius || radius);
  if (first) camera.position.set(radius * .64, radius * 1.12, radius * 2.33);
  else camera.position.multiplyScalar(ratio);
  controls.minDistance = radius * .53;
  controls.maxDistance = radius * 6;
  controls.update();
  activeGraph = {id: graph.id, radius};
  canvas.dataset.specimen = graph.id;
  description.textContent = "Drag to orbit · scroll or pinch to zoom";
  requestPaint();
}

function useFallback() {
  view.querySelector('[value="creature"]').disabled = true;
  view.value = "fallback";
  viewport.hidden = true;
  document.querySelector("#fallbackView").hidden = false;
  document.querySelector("#structureView").hidden = true;
  motion.parentElement.hidden = true;
  description.textContent = "3D unavailable on this device. Showing the 2D interpretation.";
}

function init() {
  try {
    if (!canvas.getContext("webgl2")) return useFallback();
    renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true});
  } catch {
    return useFallback();
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.09;
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(33, 1, .5, 12000);
  controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.addEventListener("change", requestPaint);
  scene.add(new THREE.HemisphereLight(0xffe6c5, 0x40576d, 2));
  for (const [color, strength, xyz] of [[0xffe1b4, 3.3, [-2, 4, 3]], [0x6de1ff, 3.7, [2, 1, -3]]]) {
    const light = new THREE.DirectionalLight(color, strength);
    light.position.set(...xyz);
    scene.add(light);
  }
  canvas.addEventListener("webglcontextlost", event => {
    event.preventDefault();
    useFallback();
  });
  new ResizeObserver(resize).observe(viewport);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    requestPaint();
  }).observe(viewport);
  document.addEventListener("visibilitychange", requestPaint);
  motion.addEventListener("change", requestPaint);
  view.addEventListener("change", () => {
    if (view.value !== "creature") return;
    queueCreature();
    resize();
  });
  window.addEventListener("beastscape:specimen", queueCreature);
  queueCreature();
}

function queueCreature() {
  if (view.value !== "creature" || rebuild) return;
  rebuild = requestAnimationFrame(() => {
    rebuild = 0;
    const graph = window.currentGraph;
    if (graph && graph !== queueCreature.lastGraph) {
      queueCreature.lastGraph = graph;
      show(graph);
    }
  });
}

init();
