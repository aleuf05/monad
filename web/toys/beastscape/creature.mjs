import * as THREE from "./vendor/three.module.min.js";
import {OrbitControls} from "./vendor/OrbitControls.js";
import {mergeGeometries} from "./vendor/BufferGeometryUtils.js";
import {interpret} from "./anatomy.mjs?v=3";
import {swept, finSheet, bindMotion} from "./tissue.mjs?v=4";

const canvas = document.querySelector("#creatureCanvas");
const viewport = document.querySelector("#creatureViewport");
const description = document.querySelector("#creatureDescription");
const motion = document.querySelector("#creatureMotion");
const view = document.querySelector("#creatureView");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
motion.checked = !reduceMotion.matches;

let renderer, controls, scene, camera, creature, activeGraph;
let frame = 0, rebuild = 0, lastBuild = 0, visible = false, reveal;
const up = new THREE.Vector3(0, 1, 0);
const large = new THREE.SphereGeometry(1, 28, 18);
const small = new THREE.SphereGeometry(1, 12, 8);
const facet = new THREE.IcosahedronGeometry(1, 0);
const color = value => new THREE.Color(value);

function pigmentation(graph, phenotype) {
  const {radial, swimmer, colonial, mineral, ring, recursive} = phenotype;
  const shift = graph.f.breakage * .10 - .045;
  const hue = (radial ? .04 : swimmer ? .48 : mineral ? .57 : colonial ? .82 : ring ? .19 : recursive ? .32 : .11) + shift;
  return {
    skin: new THREE.Color().setHSL((hue + 1) % 1, mineral ? .43 : .53, .37),
    belly: new THREE.Color().setHSL((hue + 1.06) % 1, .45, .62),
    accent: new THREE.Color().setHSL((hue + (radial ? .43 : .08)) % 1, .72, .56)
  };
}

function bodyForm(source, origin, radii, axis, palette, ridges) {
  const geometry = source.clone();
  const position = geometry.attributes.position;
  const colors = [];
  const orientation = new THREE.Quaternion().setFromUnitVectors(up, axis);
  const vertex = new THREE.Vector3(), surfaceColor = new THREE.Color();
  for (let i = 0; i < position.count; i++) {
    vertex.fromBufferAttribute(position, i);
    const angle = Math.atan2(vertex.z, vertex.x);
    const stripe = Math.sin(angle * 9 + vertex.y * 3) * ridges;
    const width = (1 - vertex.y * .17 + stripe * .09);
    vertex.set(vertex.x * radii[0] * width, vertex.y * radii[1], vertex.z * radii[2] * width)
      .applyQuaternion(orientation);
    surfaceColor.copy(palette.belly).lerp(palette.skin, THREE.MathUtils.clamp(.53 + vertex.y / (radii[0] * 1.7), 0, 1));
    surfaceColor.multiplyScalar(1 + stripe * .12);
    colors.push(surfaceColor.r, surfaceColor.g, surfaceColor.b);
    vertex.add(origin);
    position.setXYZ(i, vertex.x, vertex.y, vertex.z);
  }
  geometry.computeVertexNormals();
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  // Sweeps and indivisible body shapes only need positions, normals and color.
  geometry.deleteAttribute("uv");
  return geometry;
}

function solidPalette(value) {
  return {skin:value, belly:value};
}

function disposeCreature(old) {
  if (!old) return;
  old.traverse(mesh => {
    if (!mesh.isMesh) return;
    mesh.geometry.dispose();
    mesh.material.dispose();
  });
  scene.remove(old);
}

function makeCreature(graph, previous) {
  const anatomy = interpret(graph);
  const {parts, connections, phenotype} = anatomy;
  const palette = pigmentation(graph, phenotype);
  const model = new THREE.Group();
  const group = new THREE.Group();
  model.add(group);
  const positions = parts.map(part => new THREE.Vector3(...part.position));
  const skin = [], fins = [], spots = [], eyes = [];
  const axes = new Map();
  const detail = connections.length > 210 ? 3 : connections.length > 65 ? 5 : 8;
  const insert = (bucket, source, origin, radii, axis, colors, ridges = 0) =>
    bucket.push(bodyForm(source, origin, radii, axis, colors, ridges));

  connections.forEach((edge, i) => {
    const sweep = swept(edge, parts, detail, palette, phenotype.mineral);
    if (!sweep) return;
    skin.push(sweep.geometry);
    axes.set(edge.b, sweep.axis);
    if (edge.kind === "fin" || (edge.membrane && phenotype.ring)) {
      fins.push(finSheet(sweep.curve, (12 + graph.f.membrane * 22) * (phenotype.ring ? .58 : 1),
        positions[edge.b].z < positions[edge.a].z ? -1 : 1, palette));
    } else if (edge.kind === "spine" && phenotype.swimmer) {
      fins.push(finSheet(sweep.curve, 16 + graph.f.membrane * 11, i % 2 ? -1 : 1, palette));
    }
  });

  parts.forEach((part, i) => {
    const p = positions[i], r = part.radius;
    const axis = axes.get(i) || up;
    if (part.kind === "mantle") {
      insert(skin, large, p, [r * .87, r * .8, r], up, palette, .89);
      for (let j = 0; j < 12; j++) {
        const angle = j * Math.PI / 6;
        const pore = p.clone().add(new THREE.Vector3(Math.cos(angle) * r * .66, r * (.49 + .04 * (j % 3)), Math.sin(angle) * r * .76));
        insert(spots, small, pore, [r * .046, r * .029, r * .062], up, solidPalette(palette.accent));
      }
      for (const side of [-1, 1]) {
        const eye = p.clone().add(new THREE.Vector3(side * r * .36, -r * .05, r * .88));
        const eyeAxis = new THREE.Vector3(side * .4, .08, 1).normalize();
        insert(eyes, small, eye, [r * .145, r * .083, r * .106], eyeAxis, solidPalette(color(0x13232a)));
        insert(spots, small, eye.addScaledVector(eyeAxis, r * .075), [r * .055, r * .026, r * .046], eyeAxis, solidPalette(palette.accent));
      }
    } else if (part.kind === "nucleus") {
      insert(skin, large, p, [r * 1.38, r * .64, r * 1.18], up, palette, .8);
      insert(spots, small, p.clone().addScaledVector(up,r * .57), [r * .30, r * .13, r * .30], up, solidPalette(palette.accent));
    } else if (part.kind === "head") {
      const direction = positions[part.neighbors[0]]?.clone().sub(p).normalize() || up;
      direction.negate();
      insert(skin, large, p, [r * 1.01, r * 1.51, r * .81], direction, palette, .4);
      if (!phenotype.recursive) {
        for (const side of [-1, 1]) {
          const eye = p.clone().addScaledVector(direction, r * .5).add(new THREE.Vector3(0, r * .45, side * r * .77));
          insert(eyes, small, eye, [r * .135, r * .145, r * .075], up, solidPalette(color(0x101820)));
        }
      }
    } else if (part.kind === "polyp" || part.kind === "crown" || part.kind === "scute") {
      const crystal = phenotype.mineral || part.kind === "crown";
      const siphon = !crystal && part.kind === "polyp";
      const stalk = siphon ? 1.78 : crystal ? 2.25 : 1.15;
      insert(skin, crystal ? facet : large, p, [r * .83, r * stalk, r * .77], up, palette, crystal ? 0 : 1);
      if (siphon) {
        const lip = p.clone().addScaledVector(up, r * 1.37);
        insert(skin, large, lip, [r * .61, r * .29, r * .54], up, palette, 1.25);
        const opening = lip.addScaledVector(up, r * .25);
        insert(eyes, small, opening, [r * .39, r * .045, r * .32], up, solidPalette(palette.skin.clone().multiplyScalar(.13)));
      } else {
        const tip = p.clone().addScaledVector(up, r * (crystal ? 1.42 : .99));
        insert(spots, small, tip, [r * .21, r * .14, r * .21], up, solidPalette(palette.accent));
      }
    } else if (part.degree > 1) {
      const thickness = part.kind === "body" ? 1.06 : .90;
      insert(skin, small, p, [r * thickness, r * 1.09, r * thickness * .86], axis, palette, part.kind === "body" ? .65 : 0);
    }
  });

  const structureKey = connections.map(edge => `${edge.a}:${edge.b}:${edge.kind}:${edge.membrane}`).join("|");
  const compatible = previous?.userData.structureKey === structureKey && previous.userData.family === anatomy.family;
  const deform = {time:{value:0}, blend:{value:1}};
  const roughness = phenotype.mineral ? .29 : phenotype.swimmer ? .44 : .56;
  const batches = [
    ["skin", skin, {roughness, metalness:phenotype.mineral ? .42 : .07}],
    ["membranes", fins, {roughness:.61, side:THREE.DoubleSide, transparent:true, opacity:.76, depthWrite:false, forceSinglePass:true}],
    ["sensors", spots, {roughness:.46, emissive:palette.accent, emissiveIntensity:.17}],
    ["eyes", eyes, {roughness:.24}]
  ];
  let blends = false;
  for (const [name, sources, properties] of batches) {
    if (!sources.length) continue;
    // Icosahedra are nonindexed, while the swept skin and spheres are indexed.
    // Give small facets sequential indices so all skin stays in one draw.
    for (const source of sources) {
      if (!source.index) source.setIndex(Array.from({length:source.attributes.position.count}, (_, i) => i));
    }
    const geometry = mergeGeometries(sources);
    for (const source of sources) source.dispose();
    const oldPositions = compatible && previous.getObjectByName(name)?.geometry.attributes.position;
    const position = geometry.attributes.position;
    const canBlend = oldPositions?.count === position.count;
    geometry.setAttribute("previousPosition", canBlend ? oldPositions.clone() : position);
    blends ||= canBlend;
    const material = new THREE.MeshStandardMaterial({vertexColors:true, ...properties});
    bindMotion(material, deform, phenotype, phenotype.recursive ? 6 : phenotype.swimmer ? 13 : 9);
    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = name;
    mesh.frustumCulled = false;
    group.add(mesh);
  }
  const bounds = new THREE.Box3().setFromObject(group);
  group.position.copy(bounds.getCenter(new THREE.Vector3()).negate());
  Object.assign(model.userData, {
    radius:bounds.getSize(new THREE.Vector3()).length() / 2,
    structureKey, family:anatomy.family, deform,
    blendStart:blends && !reduceMotion.matches ? performance.now() : null
  });
  return model;
}

function paint(time = 0) {
  if (!creature) return false;
  const {deform, blendStart} = creature.userData;
  deform.time.value = motion.checked ? time / 1000 : 0;
  const mix = blendStart === null ? 1 : Math.min(1, Math.max(0, (time - blendStart) / 175));
  deform.blend.value = mix * mix * (3 - 2 * mix);
  renderer.render(scene, camera);
  return mix < 1;
}

function tick(time) {
  frame = 0;
  if (!visible || document.hidden || view.value !== "creature") return;
  const blending = paint(time);
  if (motion.checked || blending) frame = requestAnimationFrame(tick);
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
  const previous = creature;
  creature = makeCreature(graph, previous);
  disposeCreature(previous);
  if (previous && !reduceMotion.matches && previous.userData.structureKey !== creature.userData.structureKey) {
    reveal?.cancel();
    reveal = canvas.animate([{opacity:.63},{opacity:1}],{duration:200,easing:"ease-out"});
  }
  scene.add(creature);
  const radius = creature.userData.radius;
  const ratio = radius / (activeGraph?.radius || radius);
  if (first) frameCreature(radius);
  else camera.position.multiplyScalar(ratio);
  controls.minDistance = radius * .53;
  controls.maxDistance = radius * 6;
  controls.update();
  activeGraph = {id: graph.id, radius};
  canvas.dataset.specimen = graph.id;
  canvas.dataset.family = creature.userData.family;
  description.textContent = `${creature.userData.family} · drag to orbit · scroll or pinch to zoom`;
  requestPaint();
}

function useFallback() {
  view.querySelector('[value="creature"]').disabled = true;
  view.value = "fallback";
  viewport.hidden = true;
  document.querySelector("#fallbackView").hidden = false;
  document.querySelector("#structureView").hidden = true;
  motion.parentElement.hidden = true;
  document.querySelector("#resetCamera").hidden = true;
  description.textContent = "3D unavailable on this device. Showing the 2D interpretation.";
}

function frameCreature(radius) {
  const fit = Math.max(1, 1.13 / (camera.aspect || 1));
  camera.position.set(radius * .64, radius * 1.23, radius * 2.64 * fit);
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
  document.querySelector("#resetCamera").addEventListener("click", () => {
    if (!activeGraph) return;
    const r = activeGraph.radius;
    frameCreature(r);
    controls.target.set(0, 0, 0);
    controls.update();
    requestPaint();
  });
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
  // The graph and URL still update on every input. Coalesce GPU rebuilds to
  // leave room for interaction during a fast drag, including dense graphs.
  rebuild = setTimeout(() => {
    rebuild = 0;
    const graph = window.currentGraph;
    if (view.value === "creature" && graph && graph !== queueCreature.lastGraph) {
      queueCreature.lastGraph = graph;
      show(graph);
      lastBuild = performance.now();
    }
  }, Math.max(0, 48 - (performance.now() - lastBuild)));
}

init();
