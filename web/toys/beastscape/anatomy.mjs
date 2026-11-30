// Versioned interpretation of a specimen graph. All indices refer back to
// structural nodes and edges. The vertical lift is interpretive, in graph units.
export const anatomyVersion = "monad.beastscapeAnatomy.v1";

export function interpret(graph) {
  const degree = graph.nodes.map(() => 0);
  const depth = graph.nodes.map(() => 0);
  for (const edge of graph.edges) {
    degree[edge.a]++;
    degree[edge.b]++;
    depth[edge.b] = Math.max(depth[edge.b], edge.level);
  }
  const phase = graph.v.reduce((sum, value, i) => sum + value * (i + 1), 0);
  const radial = graph.type === 0;
  const parts = graph.nodes.map((node, i) => {
    const terminal = degree[i] === 1;
    const kind = node.role === "core" ? "mantle"
      : terminal && node.role === "organ" ? (radial ? "sensor" : "crest")
      : terminal ? "tendril" : node.role === "segment" ? "body" : "joint";
    const reach = Math.hypot(node.x, node.y);
    const lift = radial
      ? 38 * Math.exp(-reach / 140) + (Math.sin(reach / 37 + phase) * 14 - 24) * Math.min(1, reach / 95)
      : 19 * Math.sin(node.x / 63 + node.y / 91 + phase) - depth[i] * 3;
    const radius = kind === "mantle" ? node.radius * 1.38
      : kind === "body" ? node.radius * 1.32
      : kind === "tendril" ? 1.4
      : kind === "sensor" || kind === "crest" ? node.radius * .69
      : Math.max(3, (radial ? 16 : 13) - depth[i] * 2.15 + degree[i]);
    return { kind, position: [node.x, lift, node.y], radius, degree: degree[i] };
  });
  return {
    schema: anatomyVersion,
    specimen: graph.id,
    parts,
    connections: graph.edges.map(({a, b, membrane}, index) => ({
      a, b, membrane, kind: parts[b].kind === "tendril" ? "tendril" : "tissue",
      bend: Math.sin(phase + index * 2.399) * (membrane ? 8 : 14)
    }))
  };
}
