// The interpretation references graph indices and leaves the specimen untouched.
export const anatomyVersion = "monad.beastscapeAnatomy.v2";

export function interpret(graph) {
  const n = graph.nodes.length;
  const neighbors = graph.nodes.map(() => []);
  const depth = new Uint16Array(n);
  const branchHeight = new Float32Array(n);
  const outgoing = graph.nodes.map(() => []);
  for (const edge of graph.edges) outgoing[edge.a].push(edge.b);
  for (const {a, b, level} of graph.edges) {
    neighbors[a].push(b);
    neighbors[b].push(a);
    depth[b] = Math.max(depth[b], level);
  }
  const mantleCount = graph.nodes.filter(node => node.role === "core").length;
  const spineCount = graph.nodes.filter(node => node.role === "segment").length;
  const {f} = graph;
  const radial = neighbors[0].length >= 4 && spineCount === 0 && mantleCount === 1;
  const colonial = mantleCount > 2;
  const ring = graph.edges.length >= n && spineCount >= n - 1;
  const recursive = n > 55 && spineCount < n / 5 && !radial;
  if (recursive) {
    for (const {a,b} of graph.edges) {
      const siblings = outgoing[a];
      const spread = siblings.indexOf(b) - (siblings.length - 1) / 2;
      branchHeight[b] = branchHeight[a] + spread * (46 + 33 * Math.sin(depth[b] * .82 + a * .36));
    }
  }
  const swimmer = spineCount >= 3 && n < 2.7 * spineCount && !ring;
  const fins = !ring && spineCount > 2 && (swimmer || f.membrane > .56);
  const mineral = f.fusion > .55 && (colonial || ring || (recursive && f.membrane < .46));
  const family = ring ? "Annular drifter" : colonial ? (mineral ? "Mineral colony" : "Siphon colony")
    : recursive ? "Branching hydra" : radial ? "Mantled radial"
    : swimmer ? "Ribbon swimmer" : fins ? "Fin crawler" : "Articulated crawler";
  const phase = graph.v.reduce((sum, value, i) => sum + value * (i + 1), 0);
  const origin = graph.nodes[0];
  const minX = Math.min(...graph.nodes.map(node => node.x));
  const maxX = Math.max(...graph.nodes.map(node => node.x));
  const span = Math.max(1, maxX - minX);
  const parts = graph.nodes.map((node, i) => {
    const degree = neighbors[i].length;
    const reach = Math.hypot(node.x - origin.x, node.y - origin.y);
    const axial = (node.x - minX) / span;
    const ridge = Math.sin(axial * Math.PI);
    const terminal = degree === 1;
    const kind = node.role === "core" ? (colonial ? "polyp" : radial ? "mantle" : ring ? "nucleus" : "head")
      : node.role === "segment" ? (ring && i % 3 === 0 ? "scute" : "body")
      : terminal ? (recursive && node.role === "organ" && i % 13 === 0 ? "crown"
        : fins ? "fin" : radial && depth[i] > 4 ? "filament" : "claw") : "joint";
    let lift = Math.sin(node.x / 69 + node.y / 110 + phase) * (8 + 17 * f.curl);
    if (radial) lift += 62 * Math.exp(-reach / 103) - 19 * Math.min(1, reach / 110);
    if (spineCount && !ring) lift += kind === "fin" ? -14 : node.role === "segment" || i === 0 ? 33 * ridge + 9 : -depth[i] * 14;
    if (recursive) lift += branchHeight[i] + 48 * Math.sin(node.x / 81 + depth[i] * 1.35);
    if (colonial) lift += 25 * Math.cos(i * 1.7 + phase);
    const radius = kind === "mantle" ? node.radius * 1.58 : kind === "head" ? node.radius * (swimmer ? .73 : .83)
      : kind === "nucleus" ? node.radius * .62 : kind === "polyp" ? node.radius * (.9 + f.fusion * .32)
      : kind === "body" || kind === "scute" ? node.radius * (ring ? .68 : .51 + ridge * (swimmer ? 1.23 : .97))
      : kind === "crown" ? 11 : terminal ? (kind === "fin" ? 3 : 1.15)
      : Math.max(recursive ? 1.55 : 3, (radial ? 17 : 13) - depth[i] * (recursive ? 2.55 : 2.1) + degree);
    return {kind, position: [node.x, lift, node.y], radius, degree, depth: depth[i], neighbors: neighbors[i], axial};
  });
  const connections = graph.edges.map(({a, b, membrane, level}, index) => {
    const from = parts[a], to = parts[b];
    const axial = graph.nodes[b].role === "segment" && (graph.nodes[a].role === "segment" || a === 0);
    const fin = to.kind === "fin" || (fins && level > 0 && (membrane || f.membrane > .69));
    return {a, b, membrane, kind: fin ? "fin" : axial ? "spine" : to.kind,
      bend: Math.sin(phase + index * 2.399) * (4 + 19 * Math.abs(f.curl))};
  });
  return {schema: anatomyVersion, specimen: graph.id, family, parts, connections,
    phenotype: {phase, radial, colonial, recursive, swimmer, ring, mineral, curl: f.curl, membrane: f.membrane}};
}
