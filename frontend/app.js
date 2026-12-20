"use strict";
const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(.65, 0, .12, 1)";
const OUT = "cubic-bezier(.16, 1, .3, 1)";
const TABS = ["ask", "acts", "history"];
const HEADLINES = { ask: "What does the law say?", acts: "Read the Acts", history: "Your questions" };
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
function setHeadline(text, direction) {
  const h = $("headline");
  h.querySelectorAll(".leaving").forEach((n) => n.remove());
  const old = h.firstElementChild;
  const next = el("span", {}, text);
  h.append(next);
  if (!old) return;
  old.classList.add("leaving");
  old.setAttribute("aria-hidden", "true");
  animate(old, [{ transform: "none" }, { transform: `translateY(${-110 * direction}%)` }], { duration: 560, easing: EASE })
    .finished.then(() => old.remove(), () => {});
  animate(next, [{ transform: `translateY(${110 * direction}%)` }, { transform: "none" }], { duration: 560, easing: EASE });
}
function setCompact() {
  $("stage").classList.toggle("compact", tab !== "ask" || !$("result").hidden);
}
function showTab(name, { focus = false, push = true } = {}) {
  if (!TABS.includes(name)) name = "ask";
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
  if (name === "history") drawHistory();
  if (name === "acts") openLibrary();
  if (name === "ask") fitQuestion();
  setHeadline(HEADLINES[name], direction);
  setCompact();
  moveFolder();
  if (focus) $("tab-" + name).focus();
  if (push) history.pushState(null, "", "#" + name);
  if (!before) return;

  const leaving = $("panel-" + before);
  const entering = $("panel-" + name);
  leaving.classList.add("leaving");
  const to = entering.offsetHeight;
  const slide = Math.min(innerWidth * 0.09, 110) * direction;
  const out = animate(leaving,
    [{ opacity: 1, transform: "none" }, { opacity: 0, transform: `translateX(${-slide}px)` }],
    { duration: 300, easing: "ease-in" });
  const mine = running = [out,
    animate(entering, [{ opacity: 0, transform: `translateX(${slide}px)` }, { opacity: 1, transform: "none" }],
      { duration: 600, delay: 160, easing: OUT }),
    animate(box, [{ minHeight: Math.max(from, to) + "px" }, { minHeight: to + "px" }], { duration: 620, easing: EASE })];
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
addEventListener("popstate", () => {
  const name = location.hash.slice(1);
  if (!name || TABS.includes(name)) showTab(name || "ask", { push: false });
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
const online = new Map();      // what Indian Kanoon returned, by source ID
const remember = (sources) => Object.entries(sources || {}).forEach(([id, s]) => online.set(id, s));
function sectionName(id) {
  if (id.startsWith("IK_")) return (online.get(id)?.section_title || "Indian Kanoon document").replace(/ on \d{1,2} \w+,? \d{4}$/, "");
  const [act, part = ""] = id.split("_");
  const m = /^S0*(\d+)([A-Z]*)$/.exec(part);
  return `${SHORT[act] || act}, ` + (m ? `section ${m[1]}${m[2]}` : `schedule ${part.replace("SCH", "")}`);
}

/* ----------------------------------------------------------------- ask */
let request = null;

function fitQuestion() {
  const q = $("question");
  q.style.height = "auto";
  if (q.offsetParent) q.style.height = q.scrollHeight + q.offsetHeight - q.clientHeight + "px";
}
function setBusy(busy) {
  $("submit").textContent = busy ? "Stop" : "Ask";
  $("submit").classList.toggle("stop", busy);
}
function step(text) {
  $("steps").querySelectorAll(".now").forEach((n) => { n.className = "done"; });
  const li = el("li", { class: "now" }, text);
  $("steps").append(li);
  $("announce").textContent = text;
  animate(li, RISE, { duration: 420, easing: OUT });
}
const ID = "(?:[A-Z]+\\d{4}_(?:S\\d{3}[A-Z]*|SCH\\d)|IK_\\d+)";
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
      const short = name.length > 34 ? name.slice(0, 33).trimEnd() + "…" : name;
      node.append(el("button", { type: "button", class: "cite", title: name, "aria-label": name, onclick: () => openSource(id, true) }, short));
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
function drawSources(ids, cited) {
  $("evidence").hidden = !ids.length;
  const fromKanoon = ids.some((id) => online.has(id));
  if (fromKanoon) $("powered").src = "https://api.indiankanoon.org/static/pics/ikanoon6_powered_transparent.png";
  $("powered").hidden = !fromKanoon;
  $("evidence-list").replaceChildren(...ids.map((id, i) => {
    const title = el("small", {}, "Loading…");
    const body = el("div");
    const button = el("button", {
      type: "button", "aria-expanded": "false", "aria-controls": "fold-" + id, onclick: () => openSource(id),
    }, el("span", {}, el("strong", {}, sectionName(id)), title), el("i", { "aria-hidden": "true" }));
    const row = el("div", { class: "source", id: "source-" + id },
      el("h3", {}, button), el("div", { class: "fold", id: "fold-" + id }, body));
    getSection(id).then((r) => {
      title.replaceChildren(r.url ? [r.court, r.date, r.note].filter(Boolean).join(". ")
        : r.section_title + (r.status === "omitted" ? " (no longer in force)" : ""));
      if (cited.has(id)) title.append(el("span", { class: "cited" }, " Cited"));
      const law = lawText(r);
      law.tabIndex = 0;
      law.setAttribute("role", "region");
      law.setAttribute("aria-label", "Text of " + sectionName(id));
      if (r.url) law.prepend(el("p", {}, el("a", { class: "text-link", href: r.url, target: "_blank", rel: "noopener noreferrer" }, "Read on Indian Kanoon")));
      body.replaceChildren(law);
    }, () => { title.textContent = "Couldn't load this section. Check that the server is running."; });
    animate(row, RISE, { duration: 520, delay: i * 60, easing: OUT });
    return row;
  }));
}
function openSource(id, reveal = false) {
  const fold = $("fold-" + id);
  if (!fold && id.startsWith("IK_")) return;
  if (!fold) { showTab("acts"); openLibrary(id); return; }
  const open = reveal || !fold.classList.contains("open");
  const row = $("source-" + id);
  const button = row.querySelector("button");
  fold.classList.toggle("open", open);
  button.setAttribute("aria-expanded", open);
  if (reveal) {
    row.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "nearest" });
    button.focus({ preventScroll: true });
    row.animate([{ backgroundColor: "#e8eeff" }, { backgroundColor: "#fff" }], { duration: 1400, easing: "ease-out" });
  }
}
const VERDICTS = {
  verified: ["Every claim passed the check", "verdict"],
  not_found: ["Not found", "verdict no"],
  withheld: ["Answer withheld", "verdict no"],
};
const MESSAGES = {
  not_found: "None of the sections JudyAI found answer this. It covers the IT Act, the Consumer Protection Act and the Competition Act. If your question is about one of them, name the Act or a section number.",
  withheld: "JudyAI wrote three drafts, but none passed its check against the law, so it isn't showing one. Read the sections listed here, or ask a narrower question.",
};
const verdictOf = (entry) => VERDICTS[entry.status] || VERDICTS.withheld;

function drawAnswer(entry) {
  const [label, style] = verdictOf(entry);
  remember(entry.sources);
  const message = entry.status === "not_found" && entry.online
    ? "None of the laws or rulings JudyAI found answer this. Try naming the Act, the section or the legal term." : MESSAGES[entry.status];
  const box = el("div", {}, el("p", { class: style }, label), prose(message || entry.text),
    entry.notice ? el("p", { class: "notice" }, entry.notice) : null);
  $("answer").replaceChildren(box);
  $("announce").textContent = label;
  const cited = new Set(entry.status === "verified" ? entry.text.match(IDS) : []);
  drawSources([...entry.ids].sort((a, b) => cited.has(b) - cited.has(a)), cited);
  animate(box, RISE, { duration: 640, easing: OUT });
}
function drawProblem(text) {
  if (!$("question").value) { $("question").value = $("asked").textContent; fitQuestion(); }
  $("steps").replaceChildren();
  $("evidence").hidden = true;
  $("announce").textContent = text;
  $("answer").replaceChildren(el("div", {}, el("p", { class: "verdict no" }, "No answer"), prose(text)));
}
function openResult(question) {
  $("starters").hidden = true;
  $("result").hidden = false;
  $("asked").textContent = question;
  $("steps").replaceChildren();
  $("answer").replaceChildren();
  $("evidence-list").replaceChildren();
  $("evidence").hidden = true;
  $("field-error").textContent = "";
  $("question").value = "";
  $("question").placeholder = "Ask another question";
  fitQuestion();
  setCompact();
}
async function ask(question) {
  request?.abort();
  const mine = request = new AbortController();
  openResult(question);
  setBusy(true);
  step("Searching the Acts");
  const wide = $("online").checked && !$("online").disabled;
  let final = null;
  const handle = (event) => {
    if (event.type === "sections") { remember(event.sources); drawSources(event.ids, new Set()); }
    else if (event.type === "online") step("Searching Indian Kanoon for laws and rulings");
    else if (event.type === "drafting") step(event.attempt === 1 ? "Writing an answer" : `Draft ${event.attempt - 1} didn't pass. Rewriting it`);
    else if (event.type === "checking") step("Checking every claim against the law");
    else final = event;
  };
  try {
    const res = await fetch("/api/ask", {
      method: "POST", signal: mine.signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qn: question, online: wide }),
    });
    if (!res.ok) throw new Error(res.status);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let rest = ""; ;) {
      const { value, done } = await reader.read();
      if (done || mine !== request) break;
      const lines = (rest + value).split("\n");
      rest = lines.pop();
      lines.filter(Boolean).forEach((line) => handle(JSON.parse(line)));
    }
    if (mine !== request) return;
    if (!final || final.type === "error") {
      drawProblem("The question couldn't be completed. Check your internet connection and Groq key, then ask again. The server window shows the details.");
      return;
    }
    $("steps").replaceChildren();
    const entry = { question, status: final.status, text: final.text, ids: final.ids,
      sources: final.sources, notice: final.notice, online: wide, at: Date.now() };
    drawAnswer(entry);
    saveHistory([entry, ...loadHistory()].slice(0, 50));
    if (tab === "history") drawHistory();
  } catch (error) {
    if (mine !== request) return;
    drawProblem(error.name === "AbortError" ? "You stopped this question. Ask it again whenever you're ready."
      : "Can't reach JudyAI. Check that the server is running, then ask again.");
  } finally {
    if (mine === request) { request = null; setBusy(false); }
    if (wide) loadOnline();
  }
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
  $("online-note").textContent = !s.ready ? "Add your Indian Kanoon key to .env, then reload"
    : s.left > 0 ? `Usually ₹2 to ₹2.50, never more than ₹3. ${rupees(s.left)} left of JudyAI's ${rupees(s.limit)} limit`
      : "Spending limit reached. Raise INDIANKANOON_LIMIT in .env to continue";
}
$("online").addEventListener("change", () => {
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
  if (!button) return;
  ask(button.textContent);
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

/* ------------------------------------------------------------- history */
const KEY = "judyai-history";
function loadHistory() {
  try {
    const list = JSON.parse(localStorage.getItem(KEY));
    return Array.isArray(list) ? list : [];
  } catch { return []; }
}
function saveHistory(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* storage is off or full */ }
}
function reopen(entry) {
  request?.abort();
  request = null;
  setBusy(false);
  openResult(entry.question);
  drawAnswer(entry);
  showTab("ask");
}
function drawHistory() {
  const list = loadHistory();
  if (!list.length) {
    $("history").replaceChildren(el("div", { class: "blank" }, el("h2", {}, "No questions yet"),
      el("p", {}, "Answers you get are saved here, in this browser only."),
      el("button", { class: "primary", type: "button", onclick: () => { showTab("ask"); $("question").focus(); } }, "Ask a question")));
    return;
  }
  const clear = el("button", { class: "text-link", type: "button", onclick: () => {
    if (clear.dataset.sure) { saveHistory([]); drawHistory(); return; }
    clear.dataset.sure = "1";
    clear.textContent = `Delete all ${list.length}? Select again to confirm`;
    setTimeout(() => { delete clear.dataset.sure; clear.textContent = "Clear history"; }, 5000);
  } }, "Clear history");
  const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  $("history").replaceChildren(
    el("div", { class: "history-head" }, el("p", {}, "Saved in this browser only"), clear),
    el("div", {}, ...list.map((entry) => {
      const row = el("div", { class: "entry", style: "overflow: clip" },
        el("button", { class: "open", type: "button", onclick: () => reopen(entry) },
          el("strong", {}, entry.question), el("small", {}, `${verdictOf(entry)[0]}, ${when.format(entry.at)}`)),
        el("button", { class: "text-link", type: "button", "aria-label": `Delete "${entry.question}"`, onclick: async () => {
          saveHistory(loadHistory().filter((e) => e.at !== entry.at));
          await animate(row, [{ opacity: 1, height: row.offsetHeight + "px" }, { opacity: 0, height: "0px" }],
            { duration: 320, easing: EASE }).finished;
          drawHistory();
        } }, "Delete"));
      return row;
    })));
}

/* --------------------------------------------------------------- start */
showTab(location.hash.slice(1) || "ask", { push: false });
fitQuestion();
loadActs().catch(() => {});
loadOnline();
// The tabs and the sheet are one shape, so they rise together
for (const part of [document.querySelector(".tabs"), $("sheet")]) {
  animate(part, [{ transform: "translateY(90px)" }, { transform: "none" }], { duration: 900, easing: OUT })
    .finished.then((a) => a.cancel());
}
requestAnimationFrame(() => requestAnimationFrame(() => $("folder").classList.add("ready")));
