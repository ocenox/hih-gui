import { ICONS } from "/icons.js";
import { markdown } from "/markdown.js";

// -- helpers --------------------------------------------------------------------

const app = document.getElementById("app");
const live = document.getElementById("live");
let state = null;
let editing = false; // an open form is never replaced by the background refresh
let shown = 0;

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list" && !k.startsWith("aria")) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

function icon(name) {
  const box = document.createElement("template");
  box.innerHTML = `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${ICONS[name]}</svg>`;
  return box.content.firstChild;
}

function toast(text) {
  live.textContent = text;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (live.textContent = ""), 6000);
}

async function api(path, data) {
  const init = data ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {};
  let res;
  try {
    res = await fetch(`/api/${path}`, init);
  } catch {
    throw new Error("No connection. Is `hih gui` still running?");
  }
  const out = await res.json().catch(() => ({ error: `Error ${res.status}` }));
  if (res.status === 401) { login(); }
  if (!res.ok) throw Object.assign(new Error(out.error), { status: res.status });
  return out;
}

const STATUS = {
  proposed: ["warn", "status-warning", "proposed"],
  accepted: ["ok", "status-ok", "accepted"],
  superseded: ["none", "status-unknown", "superseded"],
  deprecated: ["none", "status-unknown", "deprecated"],
  draft: ["info", "edit", "draft"],
  in_review: ["warn", "status-warning", "in review"],
  verified: ["info", "status-running", "approved, in implementation"],
  implemented: ["warn", "status-warning", "implemented, awaiting acceptance"],
  confirmed: ["ok", "status-ok", "confirmed"],
  falsified: ["bad", "status-error", "falsified"],
  blocked: ["bad", "status-blocked", "waiting for an answer"],
};
const TASK_ICON = { adr: "file-text", check: "status-info", question: "question", message: "message", verify: "check", accept: "check" };

function badge(status) {
  const [cls, name, text] = STATUS[status] ?? ["none", "status-unknown", status];
  return h("span", { className: `badge ${cls}` }, icon(name), text);
}
const statusText = (s) => STATUS[s]?.[2] ?? s;
const button = (text, onclick, cls = "", props = {}) => h("button", { type: "button", className: `btn ${cls}`, onclick, ...props }, text);
const link = (p, id) => `#/p/${p}/${id.includes("ADR-") ? "adr" : "hih"}/${id}`;
const many = () => state.projects.length > 1;

function form(fields, label, submit, cancel) {
  const error = h("p", { className: "alert err", role: "alert", hidden: true });
  const send = h("button", { type: "submit", className: "btn primary" }, label);
  const el = h("form", {
    className: "stack",
    onsubmit: async (e) => {
      e.preventDefault();
      send.disabled = true;
      error.hidden = true;
      try {
        await submit();
      } catch (err) {
        error.textContent = err.message;
        error.hidden = false;
      }
      send.disabled = false;
    },
  }, fields, error, h("div", { className: "row" }, send, cancel && button("Cancel", cancel)));
  return el;
}

/** Replaces `box` by a form and marks the page as being edited. */
function edit(box, build) {
  const done = () => { editing = false; el.replaceWith(box); box.querySelector("button")?.focus(); };
  const el = h("section", { className: "card stack" }, build(done));
  editing = true;
  box.replaceWith(el);
  el.querySelector("textarea, input, select")?.focus();
}

// -- pages ----------------------------------------------------------------------

async function login(problem) {
  state = null;
  editing = false;
  let info;
  try { info = await api("session"); } catch (e) { app.replaceChildren(h("p", { className: "alert err login" }, e.message)); return; }
  const brand = h("div", { className: "brand" }, h("span", { className: "mark" }, h("img", { src: "/logo.webp", alt: "OCENOX" })), h("span", {}, "HIH"));
  if (!info.has_password) {
    app.replaceChildren(h("main", { className: "card login stack" }, brand, h("h1", {}, "Open the link"),
      problem && h("p", { className: "alert err", role: "alert" }, problem),
      h("p", {}, "Open the link that ", h("code", {}, "hih gui"), " printed at start. It signs you in. Every restart creates a new one.")));
    return;
  }
  const input = h("input", { type: "password", required: true, autocomplete: "current-password" });
  app.replaceChildren(h("main", { className: "card login stack" }, brand, h("h1", {}, "Sign in"),
    form([h("label", {}, "Password", input)], "Sign in", async () => { await api("login", { password: input.value }); await refresh(true); }),
    h("p", { className: "muted" }, "Forgotten or no longer wanted? Run ", h("code", {}, "hih gui --set-password"), " in the terminal.")));
  input.focus();
}

/** Exchanges the token of the printed link for a session and removes it from the address bar. `&to=/p/0/adr/ADR-0015` opens that page of the interface. */
async function start() {
  const [, token, to = "/"] = /^#token=([\w-]+)(?:&to=(\/[\w/-]*))?$/.exec(location.hash) ?? [];
  let problem;
  if (token) {
    current = `#${to}`;
    history.replaceState(null, "", current);
    try { await api("login", { token }); } catch (e) { problem = e.message; }
  }
  // an old link does not end a session that is still valid
  const info = await api("session").catch(() => null);
  if (info?.signed_in) await refresh(true); else await login(info?.has_password ? null : problem);
}

function shell(active, ...content) {
  const tasks = state.projects.reduce((n, p) => n + p.tasks.length, 0);
  const nav = (key, name, text, count) => h("li", {}, h("a", { href: `#/${key}`, "aria-current": active === key ? "page" : null }, icon(name), text,
    count > 0 && h("span", { className: "count" }, String(count))));
  document.title = `${tasks ? `(${tasks}) ` : ""}HIH`;
  const main = h("main", { id: "main", tabIndex: -1 }, content);
  app.replaceChildren(
    h("a", { className: "skip", href: "#main", onclick: (e) => { e.preventDefault(); main.focus(); } }, "Skip to content"),
    h("div", { className: "layout" },
      h("nav", { className: "sidebar", "aria-label": "Main menu" },
        h("div", { className: "brand" }, h("img", { src: "/logo.webp", alt: "" }), h("span", {}, "OCENOX ", h("span", {}, "HIH"))),
        h("ul", { className: "nav" }, nav("", "inbox", "My tasks", tasks), nav("hihs", "workflow", "HIHs"), nav("adrs", "file-text", "ADRs"),
          state.projects.map((p) => h("li", {}, h("a", { href: `/docs/${p.index}`, target: "_blank" }, icon("notebook"),
            many() ? `Specification ${p.name}` : "Specification", h("span", { className: "sr" }, " (new tab)")))))),
      h("div", { className: "content" },
        h("header", { className: "topbar" },
          h("b", {}, state.projects.map((p) => p.name).join(", ")),
          h("div", { className: "row" }, h("span", { className: "muted" }, state.user),
            button([icon("refresh"), "Refresh"], () => refresh(true), "sm"),
            button([icon("sign-out"), "Sign out"], async () => { await api("logout", {}); login(); }, "sm"))),
        main)));
}

function projectNotes(p) {
  return [
    p.error && h("p", { className: "alert err" }, `${p.name} cannot be read: ${p.error}`),
    p.changes.length > 0 && h("details", { className: "alert" },
      h("summary", {}, `${many() ? `${p.name}: ` : ""}${p.changes.length} ${p.changes.length === 1 ? "file" : "files"} not committed yet`),
      h("ul", {}, p.changes.map((c) => h("li", { className: "mono" }, c)))),
  ];
}

function tasksPage() {
  const cards = state.projects.map((p) => {
    const adrs = p.tasks.filter((t) => t.kind === "adr");
    const picked = new Set();
    const accept = button("Accept selected", async () => {
      accept.disabled = true;
      let done = 0;
      try {
        for (const id of picked) {
          const adr = await api(`adr/${p.index}/${id}`);
          await api("do/adr_status", { project: p.index, id, rev: adr.rev, status: "accepted" });
          done++;
        }
        toast(`${done} ${done === 1 ? "ADR" : "ADRs"} accepted`);
      } catch (e) { toast(`${done} accepted, then an error: ${e.message}`); }
      editing = false;
      refresh(true);
    }, "primary sm", { disabled: true });
    const row = (t) => h("li", { className: "task" },
      t.kind === "adr" ? h("input", { type: "checkbox", className: "pick", "aria-label": `Select ${t.id}`, onchange: (e) => {
        if (e.target.checked) picked.add(t.id); else picked.delete(t.id);
        editing = picked.size > 0;
        accept.disabled = !picked.size;
        accept.textContent = picked.size ? `Accept ${picked.size}` : "Accept selected";
      } }) : icon(TASK_ICON[t.kind]),
      h("div", {},
        h("p", { className: "kind" }, t.label, t.needed_by?.length ? ` · needed by ${t.needed_by.join(", ")}` : ""),
        h("p", { className: "title" }, h("a", { href: link(p.index, t.id) }, `${t.id} ${t.title}`)),
        t.text && h("p", { className: "pre" }, t.kind === "verify" ? `Not possible yet. ${t.text}` : t.text)),
      h("a", { className: "btn sm", href: link(p.index, t.id), "aria-label": `${["adr", "check"].includes(t.kind) ? "View" : "Decide"}: ${t.id}` }, ["adr", "check"].includes(t.kind) ? "View" : "Decide"));
    return [
      projectNotes(p),
      h("section", { className: "card stack" },
        h("div", { className: "row between" }, h("h2", {}, many() ? p.name : "Waiting for you", h("span", { className: "muted" }, ` (${p.tasks.length})`)), adrs.length > 0 && accept),
        p.tasks.length ? h("ul", { className: "list" }, p.tasks.map(row)) : !p.error && h("p", { className: "muted" }, "Nothing open. No decision is waiting for you.")),
    ];
  });
  shell("", h("h1", {}, "My tasks"), cards);
}

function listPage(kind) {
  const isAdr = kind === "adrs";
  shell(kind, h("h1", {}, isAdr ? "Architecture decisions" : "HIHs"), state.projects.map((p) => [
    projectNotes(p),
    h("section", { className: "card stack" }, many() && h("h2", {}, p.name),
      p[kind].length ? h("ul", { className: "list" }, p[kind].map((x) => h("li", { className: "row between" },
        h("a", { className: "title", href: link(p.index, x.id) }, `${x.id} ${x.title}`),
        h("span", { className: "row" }, x.blocked && badge("blocked"), badge(x.status)))))
        : h("p", { className: "muted" }, isAdr ? "No ADRs yet." : "No HIHs yet.")),
  ]));
}

function back(kind) {
  return h("a", { className: "row", href: `#/${kind}` }, icon("chevron-left"), kind === "adrs" ? "All ADRs" : "All HIHs");
}

/** Sends an action and shows the new state of the item. */
async function act(name, p, item, data, message, show) {
  const next = await api(`do/${name}`, { project: p, id: item.id ?? item.front.id, rev: item.rev, ...data });
  state = await api("state");
  editing = false;
  show(p, next);
  toast(message); // last: the page is ready for the next step
}

function adrPage(p, adr) {
  const { front } = adr;
  const successor = h("select", {}, adr.others.map((id) => h("option", { value: id }, id)));
  const successorField = h("label", { hidden: true }, "Superseded by", successor);
  const select = h("select", { onchange: () => { successorField.hidden = select.value !== "superseded"; editing = select.value !== front.status; } },
    adr.statuses.filter((s) => s !== "superseded" || adr.others.length).map((s) => h("option", { value: s, selected: s === front.status }, statusText(s))));
  const { revision } = adr;
  const latest = revision ?? { title: front.title, body: adr.body };
  const text = h("section", { className: "card stack" },
    h("div", { className: "row between" }, h("span", { className: "muted mono" }, adr.file),
      button([icon("edit"), "Edit"], () => edit(text, (cancel) => {
        const title = h("input", { value: latest.title, required: true });
        const body = h("textarea", { className: "tall code", value: latest.body, required: true });
        return form([h("label", {}, "Title", title), h("label", {}, "Text (Markdown)", body)], "Save",
          () => act("adr_text", p, adr, { title: title.value, body: body.value },
            front.status === "accepted" ? "Saved as a revision. The accepted version stays in force." : "Saved", adrPage), cancel);
      }), "sm")),
    markdown(adr.body));
  shell("adrs", back("adrs"),
    h("div", { className: "row between" }, h("h1", {}, `${front.id} ${front.title}`), badge(front.status)),
    revision && h("section", { className: "card stack" },
      h("h2", {}, `Revision: ${revision.title}`),
      h("p", { className: "muted" }, "The accepted version below stays in force until you accept this one."),
      markdown(revision.body),
      h("div", { className: "row" },
        button("Accept revision", () => act("adr_status", p, adr, { status: "accepted" }, `${front.id}: revision accepted`, adrPage).catch((e) => toast(e.message)), "primary"),
        button("Reject revision", () => act("adr_reject", p, adr, {}, `${front.id}: revision rejected`, adrPage).catch((e) => toast(e.message))))),
    h("section", { className: "card" }, form([
      h("div", { className: "row" }, h("label", {}, "Status", select), successorField),
    ], "Change status", async () => {
      if (select.value === front.status) throw new Error("The status is already set to this.");
      await act("adr_status", p, adr, { status: select.value, superseded_by: select.value === "superseded" ? successor.value : null }, `${front.id}: ${statusText(select.value)}`, adrPage);
    })),
    text,
    h("section", { className: "card stack" }, h("h2", {}, "Details"), h("dl", { className: "kv" },
      h("dt", {}, "Date"), h("dd", {}, front.date),
      front.scope && [h("dt", {}, "Scope"), h("dd", {}, front.scope.join(", "))],
      front.supersedes && [h("dt", {}, "Supersedes"), h("dd", {}, front.supersedes.join(", "))],
      front.superseded_by && [h("dt", {}, "Superseded by"), h("dd", {}, h("a", { href: link(p, front.superseded_by) }, front.superseded_by))],
      front.origin && [h("dt", {}, "Origin"), h("dd", {}, front.origin)],
      h("dt", {}, "Applied in"), h("dd", {}, adr.used_by.length ? adr.used_by.map((x) => h("div", {}, h("a", { href: link(p, x.id) }, `${x.id} ${x.title}`), ` (${statusText(x.status)})`)) : "no HIH yet"))));
}

const PATTERNS = { ubiquitous: "always", event_driven: "event", state_driven: "state", unwanted_behaviour: "unwanted behavior", optional_feature: "optional", complex: "combined" };

function sectionBody(p, hih, s) {
  const list = (rows) => h("ul", { className: "list" }, rows.map((r) => h("li", {}, r)));
  const v = s.value;
  if (v === null || v === undefined || (Array.isArray(v) && !v.length)) return h("p", { className: "muted" }, "Empty");
  switch (s.key) {
    case "requirement":
      return h("dl", { className: "kv" }, h("dt", {}, "What"), h("dd", { className: "pre" }, v.what), h("dt", {}, "Why"), h("dd", { className: "pre" }, v.why));
    case "acceptance_criteria":
      return list(v.map((x) => [h("p", { className: "kind" }, `${x.id} · ${PATTERNS[x.pattern] ?? x.pattern}`), h("p", { className: "pre" }, x.text)]));
    case "falsification_criteria":
      return list(v.map((x) => [h("p", { className: "kind" }, x.id), h("p", { className: "pre" }, x.text)]));
    case "applied_decisions":
      return list(v.map((x) => [h("p", { className: "row" }, h("a", { href: link(p, x.adr) }, x.adr), badge(hih.adr_status[x.adr] ?? "missing")), h("p", { className: "pre" }, x.reason)]));
    case "implementation":
      return h("div", { className: "stack" }, v.approach && h("p", { className: "pre" }, v.approach),
        v.interfaces?.length > 0 && [h("h3", {}, "Interfaces"), h("ul", {}, v.interfaces.map((x) => h("li", {}, x)))],
        v.boundaries?.length > 0 && [h("h3", {}, "Boundaries"), h("ul", {}, v.boundaries.map((x) => h("li", {}, x)))]);
    case "assumptions":
      return h("ul", {}, v.map((x) => h("li", {}, x)));
    case "open_questions":
      return list(v.map((q) => question(p, hih, q)));
    case "title":
    case "base_commit":
      return h("p", {}, String(v));
    default:
      return h("pre", {}, s.yaml);
  }
}

function question(p, hih, q) {
  const parts = [h("p", { className: "kind" }, `${q.id} · ${q.resolved ? "answered" : "open"}`), h("p", { className: "pre" }, q.text)];
  if (q.answer) parts.push(h("p", { className: "alert pre" }, q.answer));
  if (!q.resolved && hih.editable) {
    const answer = h("textarea", { value: q.answer ?? "", required: true, oninput: () => (editing = true) });
    parts.push(form([h("label", {}, `Your answer to ${q.id}`, answer)], "Answer",
      () => act("hih_question", p, hih, { question: q.id, answer: answer.value }, `${q.id} answered`, hihPage)));
  }
  return h("div", { className: "stack" }, parts);
}

const MESSAGES = { question: "Question", deviation: "Deviation", answer: "Answer", hih_revision: "Revision", implementation_report: "Implementation report", verification_result: "Decision", comment: "Comment" };
const OUTCOMES = { approved: "approved", rejected: "rejected", confirmed: "accepted", falsified: "falsified", rework: "rework" };

function message(p, hih, m) {
  const parts = [
    h("p", { className: "kind" }, `${m.id} · ${MESSAGES[m.type] ?? m.type}${m.in_reply_to ? ` to ${m.in_reply_to}` : ""} · ${m.author.name} · ${new Date(m.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}`),
    m.body && h("p", { className: "pre" }, m.body),
    m.proposal && h("p", { className: "pre" }, h("b", {}, "Proposal: "), m.proposal),
    m.verification && h("p", { className: "pre" }, h("b", {}, OUTCOMES[m.verification.outcome] ?? m.verification.outcome), m.verification.reason && `: ${m.verification.reason}`),
    m.revision && h("p", { className: "pre" }, `${m.revision.reason ?? ""} (${(m.revision.changed_sections ?? []).join(", ")})`),
    m.report && h("p", {}, `Commits: ${(m.report.commits ?? []).join(", ") || "none"}. Lint: ${m.report.lint?.errors ?? "?"} errors, ${m.report.lint?.warnings ?? "?"} warnings.`),
    m.report?.open_points?.length > 0 && h("ul", {}, m.report.open_points.map((x) => h("li", {}, x))),
  ];
  if (m.waiting) {
    const body = h("textarea", { required: true, oninput: () => (editing = true) });
    parts.push(
      m.type === "deviation" && h("p", { className: "alert attn" }, "An answer rejects the deviation. If it should apply, the HIH has to be revised: ", h("code", {}, `/hih-require ${hih.id}`)),
      form([h("label", {}, m.type === "deviation" ? "Reject with a reason" : "Your answer", body)], "Answer",
        () => act("hih_message", p, hih, { in_reply_to: m.id, body: body.value }, "Answer saved", hihPage)));
  }
  return h("li", { className: "stack" }, parts);
}

function statusForm(p, hih) {
  if (!hih.options.length) return h("p", { className: "muted" }, "There is no status you can change here right now.");
  const reason = h("textarea", { oninput: () => (editing = true) });
  const reasonLabel = h("span", {});
  const reasonField = h("label", {}, reasonLabel, reason);
  const note = h("p", { className: "alert attn" });
  const select = h("select", { onchange: () => { editing = select.value !== ""; sync(); } }, h("option", { value: "" }, `${statusText(hih.status)} (now)`),
    hih.options.map((o) => h("option", { value: o.name }, o.blockers.length ? `${o.label} (not possible yet)` : o.label)));
  const chosen = () => hih.options.find((o) => o.name === select.value);
  const el = form([h("label", {}, "Status", select), note, reasonField], "Change status", async () => {
    const o = chosen();
    if (!o) throw new Error("Choose a new status first.");
    await act("hih_status", p, hih, { transition: o.name, reason: reason.value }, `${hih.id}: ${statusText(o.to)}`, hihPage);
  });
  const sync = () => {
    const o = chosen();
    note.hidden = !o?.blockers.length;
    note.textContent = o?.blockers.join(". ") ?? "";
    reasonField.hidden = !o?.takes_reason;
    reasonLabel.textContent = o?.needs_reason ? "Reason" : "Reason (optional)";
    reason.required = Boolean(o?.needs_reason && !o.blockers.length);
    el.querySelector("[type=submit]").disabled = !o || o.blockers.length > 0;
  };
  sync();
  return el;
}

function hihPage(p, hih) {
  const section = (s) => {
    const card = h("section", { className: "card stack" },
      h("div", { className: "row between" }, h("h2", {}, s.label), hih.editable && button([icon("edit"), "Edit"], () => edit(card, (cancel) => {
        const plain = s.key === "title";
        const input = h(plain ? "input" : "textarea", { className: plain ? "" : "code", value: plain ? s.value : s.yaml });
        return form([h("label", {}, plain ? s.label : `${s.label} (YAML)`, input)], "Save",
          () => act("hih_section", p, hih, { key: s.key, yaml: input.value }, `${s.label} saved`, hihPage), cancel);
      }), "sm", { "aria-label": `Edit ${s.label}` })),
      sectionBody(p, hih, s));
    return card;
  };
  const comment = h("textarea", { required: true, oninput: () => (editing = true) });
  const waiting = hih.thread.some((m) => m.waiting);
  const thread = h("section", { className: "card stack" }, h("h2", {}, "Messages"),
    hih.thread.length ? h("ul", { className: "list" }, hih.thread.map((m) => message(p, hih, m))) : h("p", { className: "muted" }, "No messages yet."),
    h("details", {}, h("summary", {}, "Write a comment"), form([h("label", {}, "Comment", comment)], "Save",
      () => act("hih_message", p, hih, { body: comment.value }, "Comment saved", hihPage))));
  const open = (s) => s.key === "open_questions" && (s.value ?? []).some((q) => !q.resolved);
  const sections = [...hih.sections.filter(open), ...hih.sections.filter((s) => !open(s))];
  shell("hihs", back("hihs"),
    h("div", { className: "row between" }, h("h1", {}, `${hih.id} ${hih.title}`), h("span", { className: "row" }, hih.blocked && badge("blocked"), badge(hih.status), h("span", { className: "muted" }, `Version ${hih.version}`))),
    h("section", { className: "card stack" }, h("p", { className: "muted" }, hih.status_text), statusForm(p, hih)),
    !hih.editable && h("p", { className: "alert row" }, icon("lock"), "This HIH is frozen. Its content changes only through a revision."),
    waiting && thread,
    sections.map(section),
    !waiting && thread,
    h("section", { className: "card stack" }, h("h2", {}, "History"), h("ul", { className: "list" }, hih.log.map((l) => h("li", {},
      h("p", { className: "kind" }, `${new Date(l.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })} · ${l.actor.name}`),
      h("p", {}, l.transition === "create" ? "created" : `${statusText(l.from)} → ${statusText(l.to)}`), l.note && h("p", { className: "muted pre" }, l.note))))));
}

// -- routing and refresh ----------------------------------------------------------

async function render() {
  const turn = ++shown;
  const [, p, kind, id] = /^#\/p\/(\d+)\/(hih|adr)\/([\w-]+)$/.exec(location.hash) ?? [];
  if (!kind) {
    const name = location.hash.slice(2);
    if (name === "hihs" || name === "adrs") listPage(name); else tasksPage();
    return;
  }
  try {
    const item = await api(`${kind}/${p}/${id}`);
    if (turn === shown && state) (kind === "adr" ? adrPage : hihPage)(Number(p), item);
  } catch (e) {
    if (turn === shown && state) shell(`${kind}s`, back(`${kind}s`), h("p", { className: "alert err" }, e.message));
  }
}

async function refresh(force = false) {
  if (editing && !force) return;
  if (editing && !confirm("Your input is not saved yet. Reload anyway?")) return;
  try {
    const next = await api("state");
    const changed = JSON.stringify(next) !== JSON.stringify(state);
    if (editing && !force) return;
    state = next;
    editing = false;
    if (changed || force) await render();
  } catch (e) {
    if (e.status !== 401) toast(e.message);
  }
}

let current = location.hash;
addEventListener("hashchange", async () => {
  if (location.hash.startsWith("#token=")) { await start(); return; }
  if (location.hash === current) return;
  if (editing && !confirm("Your input is not saved yet. Leave this page anyway?")) { history.replaceState(null, "", current || "#/"); return; }
  current = location.hash;
  editing = false;
  if (!state) return;
  await render();
  document.getElementById("main")?.focus();
  scrollTo(0, 0);
});
addEventListener("beforeunload", (e) => { if (editing) e.preventDefault(); });
addEventListener("focus", () => state && refresh());
setInterval(() => state && !document.hidden && refresh(), 15000);
start();
