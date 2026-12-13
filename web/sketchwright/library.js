const library = document.querySelector("#library");
const status = document.querySelector("#library-status");
try {
  const response = await fetch("library-data/catalog.json");
  if (!response.ok) throw new Error();
  const entries = await response.json();
  for (const exercise of entries) {
    if (!/^SW-\d{3,}$/.test(exercise.id)) continue;
    const link = document.createElement("a");
    link.className = "exercise-card";
    link.href = "exercise.html?id=" + exercise.id;
    for (const [tag, css, content] of [
      ["span", "meta", exercise.id + " · " + exercise.difficulty],
      ["h2", "", exercise.title],
      ["p", "", exercise.intent],
      ["span", "open", "Open exercise →"]
    ]) {
      const node = document.createElement(tag);
      node.className = css;
      node.textContent = content;
      link.append(node);
    }
    library.prepend(link);
  }
} catch {
  status.textContent = "The Foundry catalog is temporarily unavailable. SW-001 remains available below.";
}
