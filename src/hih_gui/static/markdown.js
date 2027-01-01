// Small Markdown subset for ADRs. Builds DOM nodes, never HTML strings, so file content cannot inject anything.
const INLINE = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;

function inline(parent, text) {
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    parent.append(text.slice(last, m.index));
    const el = document.createElement(m[1] ? "code" : m[2] ? "strong" : "a");
    el.textContent = m[1] ?? m[2] ?? m[3];
    if (m[4]) { el.href = m[4]; el.rel = "noreferrer"; el.target = "_blank"; }
    parent.append(el);
    last = m.index + m[0].length;
  }
  parent.append(text.slice(last));
  return parent;
}

export function markdown(source) {
  const root = document.createElement("div");
  root.className = "md";
  const add = (tag, text) => { const el = document.createElement(tag); if (text !== undefined) inline(el, text); root.append(el); return el; };
  const lines = source.split(/\r?\n/);
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if (line.startsWith("```")) {
      const code = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) code.push(lines[i]);
      i++;
      add("pre").textContent = code.join("\n");
    } else if ((m = /^(#{1,6})\s+(.*)$/.exec(line))) {
      add(m[1].length === 1 ? "h2" : "h3", m[2]); i++;
    } else if ((m = /^\s*([-*]|\d+\.)\s+/.exec(line))) {
      const list = add(/\d/.test(m[1]) ? "ol" : "ul");
      while (i < lines.length && lines[i].trim()) {
        const item = /^\s*(?:[-*]|\d+\.)\s+(.*)$/.exec(lines[i]);
        if (item) list.append(inline(document.createElement("li"), item[1]));
        else inline(list.lastChild, " " + lines[i].trim());
        i++;
      }
    } else if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
      add("pre").textContent = rows.join("\n");
    } else {
      const text = [];
      while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\||\s*([-*]|\d+\.)\s)/.test(lines[i])) text.push(lines[i++]);
      if (!text.length) text.push(lines[i++]);
      add("p", text.join(" "));
    }
  }
  return root;
}
