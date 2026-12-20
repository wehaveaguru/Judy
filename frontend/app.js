"use strict";
const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(.65, 0, .12, 1)";
const OUT = "cubic-bezier(.16, 1, .3, 1)";
const TABS = ["home", "ask", "acts"];
const SHORT = { ITA2000: "IT Act", CPA2019: "Consumer Act", COMP2002: "Competition Act" };

/* Builds elements with text only, so nothing in an answer is read as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
function animate(node, frames, options) {
  const still = calm.matches ? { duration: 1, delay: 0 } : {};
  return node.animate(frames, { fill: "both", ...options, ...still });
}
const RISE = [{ opacity: 0, transform: "translateY(16px)" }, { opacity: 1, transform: "none" }];

async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(res.status);
  return res.json();
}

/* ---------------------------------------------------------------- tabs */
let tab = null;
let running = [];

function moveFolder() {
  const button = $("tab-" + tab);
  $("folder").style.width = button.offsetWidth + "px";
  $("folder").style.transform = `translateX(${button.offsetLeft}px)`;
}
function showTab(name, { focus = false, push = true } = {}) {
  if (!TABS.includes(name)) name = "home";
  if (name === tab) return;
  const before = tab;
  const direction = TABS.indexOf(name) > TABS.indexOf(before) ? 1 : -1;
  const box = $("panels");
  const from = box.offsetHeight;

  // A quick second click interrupts the move in progress and starts from there
  running.forEach((a) => a.cancel());
  running = [];
  for (const t of TABS) {
    $("panel-" + t).classList.remove("leaving");
    $("panel-" + t).inert = t !== name;
    $("panel-" + t).hidden = t !== name && t !== before;
    $("tab-" + t).setAttribute("aria-selected", t === name);
    $("tab-" + t).tabIndex = t === name ? 0 : -1;
  }
  tab = name;
  document.body.dataset.tab = name;      // the black area folds away outside Home
  $("hero").inert = name !== "home";
  if (name === "acts") openLibrary();
  if (name === "ask") fitQuestion();
  moveFolder();
  if (focus) $("tab-" + name).focus();
  if (push) history.pushState(null, "", "#" + name);
  if (!before) return;
  scrollTo({ top: 0, behavior: "instant" });

  const leaving = $("panel-" + before);
  const entering = $("panel-" + name);
  leaving.classList.add("leaving");
  const to = entering.offsetHeight;
  const slide = Math.min(innerWidth * 0.09, 110) * direction;
  const out = animate(leaving,
    [{ opacity: 1, transform: "none" }, { opacity: 0, transform: `translateX(${-slide}px)` }],
    { duration: 300, easing: "ease-in" });
  const tall = (height) => Math.min(height, innerHeight) + "px";
  const mine = running = [out,
    animate(entering, [{ opacity: 0, transform: `translateX(${slide}px)` }, { opacity: 1, transform: "none" }],
      { duration: 600, delay: 160, easing: OUT }),
    animate(box, [{ minHeight: tall(Math.max(from, to)) }, { minHeight: tall(to) }], { duration: 620, easing: EASE })];
  out.finished.then(() => { leaving.hidden = true; leaving.classList.remove("leaving"); }, () => {});
  Promise.all(mine.map((a) => a.finished)).then(() => mine.forEach((a) => a.cancel()), () => {});
}
TABS.forEach((name, i) => {
  $("tab-" + name).addEventListener("click", () => showTab(name));
  $("tab-" + name).addEventListener("keydown", (e) => {
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    showTab(TABS[(to + TABS.length) % TABS.length], { focus: true });
  });
});
document.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => {
  showTab(b.dataset.go);
  $("question").focus({ preventScroll: true });
}));
addEventListener("popstate", () => {
  const name = location.hash.slice(1);
  if (!name || TABS.includes(name)) showTab(name || "home", { push: false });
});
addEventListener("resize", () => {
  $("folder").classList.remove("ready");
  moveFolder();
  fitQuestion();
  requestAnimationFrame(() => $("folder").classList.add("ready"));
});

/* ------------------------------------------------------------ law text */
const cache = new Map();
function getSection(id) {
  if (!cache.has(id)) {
    const pending = getJSON("/api/sections/" + encodeURIComponent(id));
    pending.catch(() => cache.delete(id));
    cache.set(id, pending);
  }
  return cache.get(id);
}
const words = (s) => s.toLowerCase().replace(/\d{1,2}\[/g, "").replace(/[^a-z0-9]+/g, " ").trim();

function lawText(record) {
  let text = record.text;
  // The title is shown above the text, so drop the printed heading if it matches
  const dash = text.search(/[—–]/);
  if (dash > 0 && dash < 400) {
    const printed = text.slice(0, dash).replace(/^[\s\S]*?\.\s*/, "");
    if (words(printed) === words(record.section_title)) text = text.slice(dash + 1);
  }
  // Undo the PDF's line wrapping. A new paragraph starts only at a blank line
  // or a marker such as (1), (a), Provided or Explanation.
  const starts = /^\s*(?:\d{1,2}\[)?(?:\((?:\d{1,2}[A-Z]?|[a-z]{1,4}|[A-Z])\)|Provided|Explanation|Illustration)/;
  const paras = [];
  let open = false;
  for (const line of text.split("\n")) {
    if (!line.trim()) { open = false; continue; }
    if (starts.test(line)) open = false;
    if (open) paras[paras.length - 1] += " " + line.trim();
    else paras.push(line.trim());
    open = true;
  }
  const box = el("div", { class: "law" });
  for (const para of paras) {
    const mark = para.replace(/^\d{1,2}\[/, "");
    const level = /^\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii|[A-Z])\)/.test(mark) ? "l2"
      : /^\([a-z]{1,3}\)/.test(mark) ? "l1" : "";
    const p = el("p", level ? { class: level } : {});
    // Amendment markers, as in "3[words]" or "date1", become superscripts
    para.replace(/\s+/g, " ").split(/((?<![\d(])\d{1,2}(?=\[|\*{3})|(?<=[a-z]{2})\d(?=[\s,;.]))/).forEach((part, i) =>
      p.append(i % 2 ? el("sup", {}, part) : part));
    box.append(p);
  }
  return box;
}
const online = new Map();      // documents and Indian Kanoon results, by source ID
const remember = (sources) => Object.entries(sources || {}).forEach(([id, s]) => online.set(id, s));
function sectionName(id) {
  if (id.startsWith("DOC_")) {
    const d = online.get(id);
    return d ? `${d.section_title}, ${d.place.split(" of ")[0].toLowerCase()}` : "Your document";
  }
  if (id.startsWith("IK_")) return (online.get(id)?.section_title || "Indian Kanoon document").replace(/ on \d{1,2} \w+,? \d{4}$/, "");
  const [act, part = ""] = id.split("_");
  const m = /^S0*(\d+)([A-Z]*)$/.exec(part);
  return `${SHORT[act] || act}, ` + (m ? `section ${m[1]}${m[2]}` : `schedule ${part.replace("SCH", "")}`);
}

/* --------------------------------------------------------------- prose */
const ID = "(?:[A-Z]+\\d{4}_(?:S\\d{3}[A-Z]*|SCH\\d)|IK_\\d+|DOC_[0-9A-F]{8}_P\\d{3})";
const IDS = new RegExp(ID, "g");
const CITES = new RegExp(`[\\[(【]?${ID}(?:\\s*(?:,|;|and)?\\s*[\\[【]?${ID})*[\\])】]?`, "g");

function inline(node, text) {
  const plain = (s) => s.split(/(\*\*.+?\*\*|\*[^*\s][^*]*\*)/).forEach((part, i) =>
    node.append(i % 2 ? el(part.startsWith("**") ? "strong" : "em", {}, part.replace(/^\*+|\*+$/g, "")) : part));
  let at = 0;
  for (const m of text.matchAll(CITES)) {
    plain(text.slice(at, m.index));
    m[0].match(IDS).forEach((id, i) => {
      if (i) node.append(" ");
      const name = sectionName(id);
      const tail = id.startsWith("DOC_") ? name.slice(name.lastIndexOf(", ")) : "";
      const short = name.length > 34 ? name.slice(0, 33 - tail.length).trimEnd() + "…" + tail : name;
      node.append(el("button", { type: "button", class: "cite", title: name, "aria-label": name, onclick: (e) => openSource(id, e.currentTarget) }, short));
    });
    at = m.index + m[0].length;
  }
  plain(text.slice(at));
}
function prose(text) {
  const box = el("div", { class: "prose" });
  let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim().replace(/^#+\s*/, "");
    if (!line) { list = null; continue; }
    const item = /^(?:[-*•]|\d+[.)])\s+(.*)/.exec(line);
    if (item && !list) box.append(list = el("ul"));
    if (!item) list = null;
    const node = el(item ? "li" : "p");
    inline(node, item ? item[1] : line);
    (list || box).append(node);
  }
  return box;
}
/* --------------------------------------------------------------- chats */
const KEY = "judyai-chats";
const MAX_FILES = 5;
let request = null;          // the question being answered, if any
let chat = newChat();

function newChat() {
  return { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), title: "", at: Date.now(), documents: [], turns: [] };
}
function stored(key) {
  try {
    const list = JSON.parse(localStorage.getItem(key));
    return Array.isArray(list) ? list : [];
  } catch { return []; }
}
function store(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* storage is off or full */ }
}
function forget(documents) {
  documents.forEach((d) => d.id && fetch("/api/documents/" + d.id, { method: "DELETE" }).catch(() => {}));
}
function saveChat(c) {
  if (c.deleted) return;
  c.at = Date.now();
  if (!c.title) c.title = c.turns[0]?.question || c.documents[0]?.name || "New chat";
  const keep = { ...c, documents: c.documents.filter((d) => d.id), turns: c.turns.filter((t) => t.status) };
  const list = [keep, ...stored(KEY).filter((x) => x.id !== c.id)];
  list.slice(50).forEach((old) => forget(old.documents));
  store(list.slice(0, 50));
  drawChats();
}
function drawChats() {
  $("chat-list").replaceChildren(...stored(KEY).map((c) => {
    const remove = el("button", { type: "button", class: "remove", "aria-label": `Delete chat: ${c.title}`, onclick: () => {
      if (!remove.dataset.sure) {
        remove.dataset.sure = "1";
        remove.textContent = "Confirm";
        remove.setAttribute("aria-label", `Confirm deleting chat: ${c.title}`);
        setTimeout(() => { delete remove.dataset.sure; remove.textContent = "Delete"; }, 4000);
        return;
      }
      forget(c.documents);
      store(stored(KEY).filter((x) => x.id !== c.id));
      if (c.id !== chat.id) { drawChats(); return; }
      chat.deleted = true;
      openChat(newChat());
    } }, "Delete");
    return el("div", { class: "chat-row" },
      el("button", { type: "button", class: "open", title: c.title, "aria-current": c.id === chat.id, onclick: () => openChat(c) }, c.title), remove);
  }));
}
function openChat(next) {
  request?.abort();
  closeSource();
  chat = next;
  $("thread").replaceChildren(...chat.turns.map((t) => drawTurn(t).node));
  $("field-error").textContent = "";
  $("empty").hidden = chat.turns.length > 0;
  toggleChats(false);
  drawFiles();
  drawChats();
  $("question").focus({ preventScroll: true });
}
function toggleChats(open) {
  $("chat").classList.toggle("listing", open);
  $("show-chats").setAttribute("aria-expanded", open);
}
$("new-chat").addEventListener("click", () => openChat(newChat()));
$("show-chats").addEventListener("click", () => toggleChats(!$("chat").classList.contains("listing")));
document.addEventListener("click", (e) => {
  if (!e.target.closest("#chats, #show-chats")) toggleChats(false);
});

/* ----------------------------------------------------------- documents */
function aboutFile(d) {
  if (d.error) return d.error;
  if (!d.id) return d.state;
  const unit = d.unit.toLowerCase() + (d.pages === 1 ? "" : "s");
  return `${d.pages} ${unit}` + (d.unclear ? ", hard to read, so check it" : d.scanned ? ", read from a scan" : "");
}
// A document waits in the composer, then belongs to the first question sent after it was ready
function sentWith(turn) {
  const before = chat.turns[chat.turns.indexOf(turn) - 1]?.at ?? -1;
  return chat.documents.filter((d) => d.id && (d.ready || 0) > before && (d.ready || 0) <= turn.at);
}
function waiting(d) {
  return !d.id || !chat.turns.some((t) => t.at >= (d.ready || 0));
}
function fileItem(d) {
  const item = el("li", { class: d.error ? "bad" : d.id ? "" : "busy" },
    el("span", {}, el("strong", { title: d.name }, d.name), el("small", {}, aboutFile(d))),
    el("button", { type: "button", "aria-label": `Remove ${d.name}`, onclick: () => { item.remove(); removeFile(d); } }, "Remove"));
  return item;
}
function drawFiles() {
  $("files").replaceChildren(...chat.documents.filter(waiting).map(fileItem));
  const ready = chat.documents.filter((d) => d.id && waiting(d));
  $("suggest").hidden = !ready.length;
  $("suggest").replaceChildren(
    el("button", { type: "button", onclick: () => ask(`Analyse ${ready.map((d) => d.name).join(", ")}`, true) }, ready.length > 1 ? "Analyse them" : "Analyse it"),
    el("button", { type: "button", onclick: () => ask("What dates and deadlines does my document set?") }, "Find dates and deadlines"),
    el("button", { type: "button", onclick: () => ask("How can the agreement in my document be ended?") }, "How can it end?"));
}
function removeFile(d) {
  d.reading?.abort();
  forget([d]);
  chat.documents = chat.documents.filter((x) => x !== d);
  if (chat.turns.length || chat.documents.length) saveChat(chat);
  drawFiles();
}
async function* lines(res) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let rest = ""; ;) {
    const { value, done } = await reader.read();
    if (done) return;
    const parts = (rest + value).split("\n");
    rest = parts.pop();
    for (const line of parts) if (line) yield JSON.parse(line);
  }
}
async function addFiles(files) {
  const into = chat;
  into.documents = into.documents.filter((d) => !d.error);
  const room = Math.max(0, MAX_FILES - into.documents.length);
  $("field-error").textContent = files.length > room ? `A chat can hold ${MAX_FILES} documents. Remove one to add another.` : "";
  const added = [...files].slice(0, room).map((file) => ({ file, name: file.name, state: "Waiting", reading: new AbortController() }));
  into.documents.push(...added);
  const show = () => { if (chat === into) drawFiles(); };
  show();
  for (const d of added) {
    const gone = () => d.reading.signal.aborted;
    if (gone()) continue;
    d.state = "Reading";
    show();
    try {
      if (d.file.size > 25 * 1024 * 1024) throw new Error("This file is larger than 25 MB.");
      const body = new FormData();
      body.append("file", d.file);
      const res = await fetch("/api/documents", { method: "POST", body, signal: d.reading.signal });
      if (!res.ok) throw new Error("This file couldn't be added.");
      for await (const event of lines(res)) {
        if (event.type === "reading") d.state = `Reading page ${event.done} of ${event.of}`;
        else if (event.type === "indexing") d.state = "Almost ready";
        else if (event.type === "error") throw new Error(event.message);
        else {
          const { type, ...info } = event;
          if (gone()) forget([info]); else Object.assign(d, info, { ready: Date.now() });
        }
        show();
      }
      if (!d.id && !gone()) throw new Error("This file couldn't be read.");
    } catch (error) {
      d.error = error instanceof TypeError ? "Can't reach JudyAI. Check that the server is running." : error.message;
    }
    delete d.file;
    if (d.id) {
      delete d.state;
      delete d.reading;
      saveChat(into);
      $("announce").textContent = `${d.name} is ready`;
    }
    show();
  }
}
$("attach").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", () => { addFiles([...$("file").files]); $("file").value = ""; });
let drags = 0;
const hasFiles = (e) => e.dataTransfer?.types.includes("Files");
addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("dragenter", (e) => { if (hasFiles(e) && tab === "ask") { drags += 1; $("drop").classList.add("on"); } });
addEventListener("dragleave", (e) => { if (hasFiles(e) && --drags <= 0) { drags = 0; $("drop").classList.remove("on"); } });
addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();      // otherwise the browser would leave JudyAI to open the file
  drags = 0;
  $("drop").classList.remove("on");
  if (tab === "ask") addFiles([...e.dataTransfer.files]);
});

/* ------------------------------------------------------------- answers */
const VERDICTS = {
  verified: ["Every claim passed the check", "verdict"],
  not_found: ["Not found", "verdict no"],
  withheld: ["Answer withheld", "verdict no"],
  stopped: ["Stopped", "verdict no"],
  failed: ["No answer", "verdict no"],
};
function messageFor(t) {
  if (t.status === "verified" || t.status === "failed") return t.text;
  if (t.status === "stopped") return "You stopped this question.";
  if (t.status === "withheld") return "JudyAI wrote three drafts, but none passed its check against the sources, so it isn't showing one. Read the sources below, or ask a narrower question.";
  if (t.documents) return "Neither the parts of your document that JudyAI looked at nor the laws it found answer this. Try using the words your document uses.";
  return t.online ? "None of the laws or rulings JudyAI found answer this. Try naming the Act, the section or the legal term."
    : "The three built-in Acts don't seem to answer this. Turn on other laws and rulings to search more widely, or name the Act or section you mean.";
}
function drawTurn(t) {
  const reply = el("div", { class: "reply" });
  const files = sentWith(t);
  const node = el("article", { class: "turn" },
    files.length ? el("ul", { class: "files", "aria-label": "Documents sent" }, ...files.map(fileItem)) : null,
    el("p", { class: "said" }, t.question), reply);
  if (t.status) drawAnswer(reply, t);
  return { node, reply };
}
function drawAnswer(reply, t) {
  remember(t.sources);
  const [label, style] = VERDICTS[t.status] || VERDICTS.withheld;
  const box = el("div", {}, t.understood ? el("p", { class: "fine" }, "Understood as: " + t.understood) : null,
    el("p", { class: style }, label), prose(messageFor(t)),
    t.notice ? el("p", { class: "notice" }, t.notice) : null);
  const ids = t.ids || [];
  const actions = el("div", { class: "actions" });
  if (ids.some((id) => id.startsWith("IK_"))) {
    box.append(el("img", { class: "powered", alt: "Powered by Indian Kanoon",
      src: "https://api.indiankanoon.org/static/pics/ikanoon6_powered_transparent.png" }));
  }
  box.append(actions);
  if (ids.length) {
    const cited = new Set(t.status === "verified" ? t.text.match(IDS) : []);
    const fold = el("div", { class: "fold" }, el("div", {}, el("ul", { class: "source-list" },
      ...[...ids].sort((a, b) => cited.has(b) - cited.has(a)).map((id) => el("li", {},
        el("button", { type: "button", onclick: (e) => openSource(id, e.currentTarget) }, sectionName(id)),
        cited.has(id) ? el("span", {}, "Cited") : null)))));
    const toggle = el("button", { type: "button", class: "text-link", "aria-expanded": "false", onclick: () => {
      toggle.setAttribute("aria-expanded", fold.classList.toggle("open"));
    } }, `${ids.length} ${ids.length === 1 ? "source" : "sources"} searched`);
    actions.append(toggle);
    box.append(fold);
  }
  if (t.status === "verified") {
    const copy = el("button", { type: "button", class: "text-link", onclick: async () => {
      const text = t.text.replace(CITES, (m) => "[" + m.match(IDS).map(sectionName).join("; ") + "]").replace(/\*\*/g, "");
      try { await navigator.clipboard.writeText(text); copy.textContent = "Copied"; } catch { copy.textContent = "Couldn't copy"; }
      setTimeout(() => { copy.textContent = "Copy answer"; }, 2000);
    } }, "Copy answer");
    actions.append(copy);
  }
  if (t.status === "stopped" || t.status === "failed") {
    actions.append(el("button", { type: "button", class: "text-link", onclick: () => ask(t.question, t.analyse) }, "Ask again"));
  }
  reply.replaceChildren(box);
  return box;
}

/* -------------------------------------------------------- source panel */
let opener = null;
async function openSource(id, from) {
  opener = from || opener;
  $("chat").classList.add("reading");
  $("source").inert = false;
  $("source-title").textContent = sectionName(id);
  const body = $("source-body");
  body.dataset.id = id;
  let page;
  try {
    const r = await getSection(id);
    const where = r.kind ? [r.place, r.court, r.date].filter(Boolean).join(", ") : `${r.act_name}, ${r.label.replace("Section", "section")}`;
    page = el("div", {}, r.kind ? null : el("p", { class: "source-name" }, r.section_title),
      el("p", { class: "where" }, where),
      r.note ? el("p", { class: "notice" }, r.note) : null,
      r.status === "omitted" ? el("p", { class: "verdict no" }, "No longer in force") : null,
      r.url ? el("a", { class: "text-link", href: r.url, target: "_blank", rel: "noopener noreferrer" }, "Read on Indian Kanoon") : null,
      r.kind ? null : el("button", { type: "button", class: "text-link", onclick: () => { showTab("acts"); openLibrary(id); } }, "Open in Acts"),
      lawText(r));
  } catch (error) {
    page = el("p", { class: "empty" }, error.message === "404" ? "This source is no longer stored here."
      : "Couldn't load this source. Check that the server is running.");
  }
  if (body.dataset.id !== id) return;
  body.replaceChildren(page);
  $("source").scrollTop = 0;
  animate(page, RISE, { duration: 460, easing: OUT });
  $("source-title").focus({ preventScroll: true });
}
function closeSource() {
  if (!$("chat").classList.contains("reading")) return;
  $("chat").classList.remove("reading");
  $("source").inert = true;
  if (opener?.isConnected) opener.focus({ preventScroll: true });
}
$("close-source").addEventListener("click", closeSource);
addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || tab !== "ask") return;
  if ($("chat").classList.contains("listing")) toggleChats(false); else closeSource();
});

/* ----------------------------------------------------------------- ask */
function fitQuestion() {
  const q = $("question");
  q.style.height = "auto";
  if (q.offsetParent) q.style.height = Math.min(q.scrollHeight, 220) + "px";
}
function setBusy(busy) {
  $("submit").textContent = busy ? "Stop" : "Ask";
  $("submit").classList.toggle("stop", busy);
}
async function ask(question, analyse = false) {
  if (request) return;
  if (chat.documents.some((d) => !d.id && !d.error)) {
    $("field-error").textContent = "Your document is still being read. Ask once it's ready.";
    return;
  }
  const into = chat;
  into.documents = into.documents.filter((d) => !d.error);
  const mine = request = new AbortController();
  // Follow-ups use every document in the chat; an analysis covers only the ones just attached
  const all = into.documents.filter((d) => d.id);
  const attached = all.filter(waiting);
  const documents = (analyse && attached.length ? attached : all).map((d) => d.id);
  const wide = !analyse && $("online").checked && !$("online").disabled;
  // Follow-up questions are understood from the last few answers
  const past = analyse ? [] : into.turns.filter((t) => t.status === "verified").slice(-3).map((t) => ({
    question: (t.understood || t.question).slice(0, 1000), answer: t.text.replace(CITES, "").slice(0, 1500) }));
  const turn = { question, analyse, online: wide, documents: documents.length, at: Date.now() };
  into.turns.push(turn);
  const { node, reply } = drawTurn(turn);
  const steps = el("ol", { class: "steps" });
  const step = (text) => {
    steps.querySelectorAll(".now").forEach((n) => { n.className = "done"; });
    const li = el("li", { class: "now" }, text);
    steps.append(li);
    $("announce").textContent = text;
    animate(li, RISE, { duration: 420, easing: OUT });
  };
  reply.append(steps);
  $("empty").hidden = true;
  $("field-error").textContent = "";
  $("question").value = "";
  fitQuestion();
  $("thread").append(node);
  drawFiles();
  setBusy(true);
  step(documents.length || past.length ? "Reading your question" : "Searching the Acts");
  animate(node, RISE, { duration: 480, easing: OUT }).finished.then((a) => a.cancel(), () => {});
  node.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "start" });
  let final = null;
  try {
    const res = await fetch("/api/ask", {
      method: "POST", signal: mine.signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ qn: question.slice(0, 1000), online: wide, documents, history: past, analyse }),
    });
    if (res.status === 410) throw new Error("A document in this chat is no longer stored here. Remove it, then ask again.");
    if (!res.ok) throw new Error("JudyAI couldn't accept this question. Reload the page, then ask again.");
    for await (const event of lines(res)) {
      if (event.type === "understood") turn.understood = event.text;
      else if (event.type === "documents") step("Looking through your documents");
      else if (event.type === "online") step("Searching Indian Kanoon for laws and rulings");
      else if (event.type === "sections") remember(event.sources);
      else if (event.type === "drafting") step(event.attempt === 1 ? "Writing an answer" : `Draft ${event.attempt - 1} didn't pass. Rewriting it`);
      else if (event.type === "checking") step("Checking every claim against the sources");
      else final = event;
    }
    if (final?.reason === "limit") throw new Error("Groq's free limit has been reached for both of JudyAI's models. Try again in about half an hour.");
    if (!final || final.type === "error") throw new Error("The question couldn't be completed. Check your internet connection and Groq key, then ask again. The server window shows the details.");
    const { type, ...answer } = final;
    Object.assign(turn, answer);
  } catch (error) {
    if (error.name === "AbortError") turn.status = "stopped";
    else Object.assign(turn, { status: "failed", text: error instanceof TypeError ? "Can't reach JudyAI. Check that the server is running, then ask again." : error.message });
  }
  request = null;
  setBusy(false);
  animate(drawAnswer(reply, turn), RISE, { duration: 620, easing: OUT });
  $("announce").textContent = VERDICTS[turn.status][0];
  saveChat(into);
  if (wide) loadOnline();
}
async function loadOnline() {
  let s;
  try { s = await getJSON("/api/online"); } catch { return; }
  const rupees = (n) => "₹" + n.toFixed(2).replace(/\.00$/, "");
  const usable = s.ready && s.left > 0;
  $("online").disabled = !usable;
  let saved = null;
  try { saved = localStorage.getItem("judyai-online"); } catch { /* storage is off */ }
  $("online").checked = usable && saved !== "off";
  $("online-note").textContent = !s.ready ? "To search other laws and rulings, add your Indian Kanoon key to .env, then reload."
    : s.left > 0 ? `Other laws and rulings usually cost ₹2 to ₹2.50 a question, never more than ₹3. ${rupees(s.left)} left of JudyAI's ${rupees(s.limit)} limit.`
      : "Indian Kanoon spending limit reached. Raise INDIANKANOON_LIMIT in .env to continue.";
  showCost();
}
// The cost matters only while the switch is on; a reason it can't be used always does
function showCost() {
  $("online-note").hidden = !$("online").checked && !$("online").disabled;
}
$("online").addEventListener("change", () => {
  showCost();
  try { localStorage.setItem("judyai-online", $("online").checked ? "on" : "off"); } catch { /* storage is off */ }
});
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  if (request) { request.abort(); return; }
  const question = $("question").value.trim();
  if (!question) {
    $("field-error").textContent = "Type a question first.";
    $("question").focus();
    return;
  }
  ask(question);
});
$("question").addEventListener("input", () => { $("field-error").textContent = ""; fitQuestion(); });
$("question").addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
  e.preventDefault();
  if (!request) $("composer").requestSubmit();
});
$("starters").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button) ask(button.textContent);
});

/* ---------------------------------------------------------------- acts */
let acts = null;
let act = null;
let current = null;

function drawSections() {
  if (!act) return;
  const find = $("filter").value.trim().toLowerCase().replace(/^(?:section\s+|s\.\s*)/, "");
  const list = $("section-list");
  list.replaceChildren();
  let chapter = null;
  for (const s of act.sections) {
    const schedule = s.id.includes("_SCH");
    const number = s.label.replace("Section ", "");
    if (find && !number.toLowerCase().startsWith(find) && !s.title.toLowerCase().includes(find)) continue;
    const group = s.chapter || (schedule ? "Schedules" : "");
    if (group && group !== chapter) {
      list.append(el("h3", {}, group.charAt(0) + group.slice(1).toLowerCase().replace("india", "India")));
      chapter = group;
    }
    list.append(el("button", {
      type: "button", class: s.status, "data-id": s.id, "aria-current": s.id === current, onclick: () => readSection(s.id),
    }, el("b", {}, schedule ? "" : number), el("span", {}, s.title + (s.status === "omitted" ? " (omitted)" : ""))));
  }
  if (!list.children.length) {
    list.append(el("p", { class: "empty" }, "No section matches. Try a number such as 66C, or one word from the title."));
  }
}
async function readSection(id, reveal = false) {
  const first = !current;
  current = id;
  const list = $("section-list");
  list.querySelectorAll("button").forEach((b) => b.setAttribute("aria-current", b.dataset.id === id));
  if (reveal) {
    const row = list.querySelector(`[data-id="${id}"]`);
    if (row) list.scrollTop += row.getBoundingClientRect().top - list.getBoundingClientRect().top - 80;
  }
  let page;
  try {
    const r = await getSection(id);
    page = el("div", {}, el("h2", {}, r.section_title),
      el("p", { class: "where" }, `${r.act_name}, ${r.label.replace("Section", "section")}. Text as on ${r.as_on}.`),
      r.status === "omitted" ? el("p", { class: "verdict no" }, "No longer in force") : null, lawText(r));
    if (r.amendment_notes.length) {
      page.append(el("div", { class: "notes" }, el("h3", {}, "Amendment notes"), el("ul", {},
        ...r.amendment_notes.map((n) => el("li", {}, el("b", {}, n.split(" ")[0]), el("span", {}, n.slice(n.indexOf(" ") + 1)))))));
    }
  } catch {
    page = el("p", { class: "empty" }, "Couldn't load this section. Check that the server is running, then choose it again.");
  }
  if (current !== id) return;
  const reader = $("reader");
  const old = reader.firstElementChild;
  if (old) await animate(old, [{ opacity: 1 }, { opacity: 0 }], { duration: 140, easing: "ease-in" }).finished.catch(() => {});
  if (current !== id) return;
  reader.replaceChildren(page);
  animate(page, RISE, { duration: 520, easing: OUT });
  if (innerWidth <= 860 && !first) reader.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth" });
}
function chooseAct(next) {
  act = next;
  $("act-switch").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.act === act.id));
  drawSections();
}
async function loadActs() {
  if (acts) return;
  const found = await getJSON("/api/acts");
  if (acts) return;
  acts = found;
  const count = acts.reduce((n, a) => n + a.sections.filter((s) => !s.id.includes("_SCH") && s.status === "in_force").length, 0);
  $("coverage").textContent = `${acts.length} Indian Acts, ${count} sections in force`;
  $("act-switch").replaceChildren(...acts.map((a) => el("button", {
    type: "button", "data-act": a.id, "aria-pressed": "false",
    onclick: () => {
      if (a === act) return;
      $("filter").value = "";
      chooseAct(a);
      $("section-list").scrollTop = 0;
      readSection(a.sections[0].id, true);
    },
  }, a.name)));
}
async function openLibrary(id) {
  try { await loadActs(); } catch {
    $("section-list").replaceChildren(el("p", { class: "empty" }, "Couldn't load the Acts. Check that the server is running, then reload."));
    return;
  }
  if (!id && current) return;
  const target = id || acts[0].sections[0].id;
  $("filter").value = "";
  chooseAct(acts.find((a) => a.sections.some((s) => s.id === target)) || acts[0]);
  readSection(target, true);
}
$("filter").addEventListener("input", drawSections);

/* --------------------------------------------------------------- start */
// Questions saved by the earlier version become chats
const earlier = stored("judyai-history");
if (earlier.length) {
  store([...stored(KEY), ...earlier.map((t, i) => ({ id: "old" + t.at + i, title: t.question, at: t.at, documents: [], turns: [t] }))].slice(0, 50));
  try { localStorage.removeItem("judyai-history"); } catch { /* storage is off */ }
}
showTab(location.hash.slice(1) || "home", { push: false });
drawChats();
drawFiles();
loadActs().catch(() => {});
loadOnline();

// Home: the citation points to the words it came from
function showExample() {
  $("example-law").querySelectorAll("mark").forEach((m, i) => animate(m,
    [{ backgroundSize: "0% 100%" }, { backgroundSize: "100% 100%" }], { duration: 700, delay: i * 420, easing: EASE }));
}
$("example-cite").addEventListener("click", showExample);
new IntersectionObserver((seen, watcher) => {
  if (!seen.some((s) => s.isIntersecting)) return;
  watcher.disconnect();
  showExample();
}, { threshold: 0.6 }).observe($("example-law"));

// The tabs and the sheet are one shape, so they rise together
for (const part of [document.querySelector(".tabs"), $("sheet")]) {
  animate(part, [{ transform: "translateY(90px)" }, { transform: "none" }], { duration: 900, easing: OUT })
    .finished.then((a) => a.cancel());
}
requestAnimationFrame(() => requestAnimationFrame(() => {
  document.body.classList.add("ready");
  $("folder").classList.add("ready");
}));
