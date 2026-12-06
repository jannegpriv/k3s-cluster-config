// Headless test of index.html: runs the page script in Node with a stubbed DOM and made-up notes.
// Usage: node tests/page_test.js        (exit code 1 on failure)
"use strict";
const fs = require("fs"), path = require("path");
const html = fs.readFileSync(path.join(__dirname, "..", "index.html"), "utf8");
const js = html.match(/<script>\n"use strict";([\s\S]*)<\/script>/)[1];

// Made-up notes: deterministic, no content from any real memory.
function notes(count, plain) {
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const folders = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota"];
  const words = ["router", "backup", "sensor", "tariff", "cluster", "camera", "invoice", "garden", "pump", "<b>tag</b>"];
  const out = [];
  for (let i = 0; i < count; i++) {
    const title = "Note " + i + " " + "about a rather long subject name ".repeat(i % 3);
    out.push({
      path: "projects/" + folders[i % folders.length] + "/n" + i + ".md", title: title.trim(),
      type: ["note", "guide", "config", "decision"][i % 4], tags: i % 5 ? ["verifierat"] : ["forslag", "las-forst"],
      permalink: "", bytes: 1000 + i * 37, words: 100 + i * 53, lines: 20, sections: 3,
      obs: i % 3 ? { verifierat: 4, todo: i % 2 } : { forslag: 2 }, links: [], rels: 0,
      updated: "2026-" + String(9 + (i % 4)).padStart(2, "0") + "-" + String(1 + (i % 27)).padStart(2, "0"), verified_at: "",
      text: Array.from({ length: 60 }, () => words[Math.floor(rnd() * words.length)]).join(" "),
    });
  }
  // The fields that extract.py derives; `plain` leaves them out, as in data from an older extractor.
  if (!plain) out.forEach((n, i) => { n.state = i % 3 ? "active" : "dormant"; n.unref = i % 7 === 0; n.first = n.updated; });
  // Likeness: notes with the same i % 6 are alike, across the folders (i % 9). Every tenth note has no likeness data.
  if (!plain) out.forEach((n, i) => { n.sim = i % 10 === 0 ? [] : [6, 12, 18, -6].map(d => i + d).filter(j => j >= 0 && j < count && j % 10).map((j, k) => [j, .9 - k * .1]); });
  out.forEach((n, i) => { for (let k = 0; k < 3; k++) if (rnd() < 0.6) n.links.push(out[Math.floor(rnd() * count)].title); });
  return { generated: "2026-01-01 00:00", notes: out };
}

function load(W, H, count, plain) {
  let texts = [];
  const ctx = new Proxy({}, { get: (t, k) => k === "measureText" ? (s => ({ width: s.length * 6.2 })) : k === "fillText" ? ((s, x, y) => texts.push([s, x, y])) : k === "createRadialGradient" || k === "createLinearGradient" ? () => ({ addColorStop() {} }) : (typeof k === "string" ? () => {} : undefined), set: () => true });
  const mk = () => { const o = { offsetHeight: 130, style: {}, children: [], classList: { toggle() {} }, appendChild(x) { this.children.push(x); }, querySelectorAll: () => [], getContext: () => ctx, addEventListener() {} }; let h = "", t = ""; Object.defineProperty(o, "innerHTML", { get: () => h, set: v => { h = v; o.children = []; } }); Object.defineProperty(o, "textContent", { get: () => t, set: v => t = v }); return o; };
  const els = {}, g = { innerWidth: W, innerHeight: H, devicePixelRatio: 2, addEventListener() {}, setInterval() {}, __DATA__: notes(count, plain) };
  g.document = { getElementById: id => els[id] || (els[id] = mk()), createElement: mk };
  let cb = null, fr = 0; g.requestAnimationFrame = f => { cb = f; };
  g.window = g;
  const api = new Function(...Object.keys(g), js + ";return {get N(){return N},get groups(){return groups},get off(){return off},get gpos(){return gpos},get zoom(){return zoom},SPLITS,regroup,vis,select,HELP,showHelp,hideHelp,get helpPin(){return helpPin},lit,set hover(v){hover=v},set split(v){splitKey=v},get g(){return window}}")(...Object.values(g));
  return { api, els, g, run(k, each) { for (let i = 0; i < k && cb; i++) { texts = []; const f = cb; cb = null; f(fr++ * 16); if (each) each(texts); } } };
}

let fails = 0;
const ok = (c, m) => { console.log((c ? "ok   " : "FAIL ") + m); if (!c) fails++; };

// 1. Everything stays inside the free area, at several window sizes.
for (const [W, H] of [[1999, 1140], [1400, 900], [820, 1180], [430, 932], [390, 760]]) {
  const p = load(W, H, 120), wide = W > 900, lo = wide ? 314 : 0, bottom = wide ? H : H - 130;
  let outN = 0, outL = 0, over = 0, bad = 0, labels = 0;
  const check = texts => {
    p.api.N.forEach(n => { if (!isFinite(n.sx + n.sy)) bad++; });
    const boxes = texts.map(([s, x, y]) => { const w = s.length * 6.2 + 10; return [x - w / 2, y - 11, x + w / 2, y + 6]; });
    boxes.forEach(b => { labels++; if (b[0] < lo - 6 || b[2] > W + 6) outL++; });
    for (let i = 1; i < boxes.length; i++) for (let j = 0; j < i; j++) { const a = boxes[i], b = boxes[j]; if (a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1]) over++; }
  };
  p.run(900, check);
  p.api.N.forEach(n => { const R = n.r * n.k; if (n.sx - R < (wide ? 330 : 0) || n.sx + R > W || n.sy - R < 0 || n.sy + R > bottom) outN++; });
  ok(!bad && !outN && !outL && !over && labels > 0, `${W}x${H}: nodes outside ${outN}, labels outside ${outL} of ${labels}, label overlaps ${over}, non-finite ${bad}`);
}

// 2. Groups: the 15 largest values and one group for the rest; show all and hide all.
{
  const p = load(1400, 900, 120), X = p.api; p.run(10);
  ok(X.groups.length === 9, "split by area gives 9 groups: " + X.groups.length);
  X.SPLITS.T = n => n.title; X.split = "T"; X.regroup();
  ok(X.groups.length === 16 && X.groups[15] === "Övriga", "120 distinct values give 15 groups and one for the rest, last");
  ok(X.N.filter(n => n.g === "Övriga").length === 105, "the rest holds 105 notes");
  const a = X.gpos[X.groups[0]], R = Math.hypot(a.x, a.y / .8, a.z);
  ok(Math.abs(R - 36 * Math.sqrt(120)) < 1, "anchor radius grows with the square root of the node count: " + R.toFixed(0));
  X.split = "Område"; X.regroup();
  p.els.alloff.onclick(); ok(X.N.every(n => !X.vis(n)), "hide all hides every node"); p.run(30);
  ok(X.N.every(n => isFinite(n.sx + n.sy)), "no non-finite positions with everything hidden");
  X.off.delete(X.groups[1]); ok(X.N.filter(X.vis).length === X.N.filter(n => n.g === X.groups[1]).length, "one group picked out");
  p.els.allon.onclick(); ok(X.N.every(X.vis), "show all shows every node");
}

// 3. Zoom with buttons and keys.
{
  const p = load(1400, 900, 60), X = p.api; p.run(10);
  const key = (k, tag) => p.g.onkeydown({ key: k, code: "", target: { id: "", tagName: tag || "BODY" }, preventDefault() {} });
  key("+"); p.run(80); ok(Math.abs(X.zoom - 1.4) < .01, "+ zooms in to " + X.zoom.toFixed(2));
  key("-"); key("-"); p.run(80); ok(Math.abs(X.zoom - 1 / 1.4) < .01, "two - zoom out to " + X.zoom.toFixed(2));
  key("0"); p.run(80); ok(X.zoom === 1, "0 resets the zoom");
  for (let i = 0; i < 30; i++) p.els.zin.onclick(); p.run(120); ok(X.zoom === 4, "zoom in stops at 4");
  for (let i = 0; i < 30; i++) p.els.zout.onclick(); p.run(120); ok(Math.abs(X.zoom - .35) < 1e-9, "zoom out stops at 0.35");
  key("+", "SELECT"); p.run(60); ok(Math.abs(X.zoom - .35) < 1e-9, "+ inside a selector does not zoom");
}

// 4. Search: every term must match, text is escaped, the note panel shows snippets.
{
  const p = load(1400, 900, 120), X = p.api; p.run(10);
  const q = v => { p.els.q.oninput({ target: { value: v } }); p.run(3); return X.N.filter(n => n.hit).length; };
  const one = q("router"), two = q("router garden"), none = q("xyzzy-not-there");
  ok(one > 0 && two > 0 && two <= one && none === 0, `search: one term ${one}, two terms ${two}, no match ${none}`);
  q("<b>tag</b>"); const h = p.els.res.children.map(c => c.innerHTML).join("");
  ok(!/<b>tag/.test(h.replace(/<mark>|<\/mark>/g, "")) && /&lt;b&gt;/.test(h), "note text is escaped in the hit list");
  X.select(X.N.find(n => n.hit)); p.run(3);
  ok(/<mark>/.test(p.els.info.innerHTML) && !/<b>tag/.test(p.els.info.innerHTML.replace(/<mark>|<\/mark>/g, "")), "note panel shows escaped snippets");
  // Hits come by note type first (a heading per type, in alphabetical order) and by number of matches second.
  q("router"); const list = p.els.res.children.filter(c => c.className === "ty" || c.className === "hit");
  const heads = list.filter(c => c.className === "ty").map(c => c.textContent);
  ok(heads.length > 1 && heads.join() === [...new Set(heads)].sort().join(), "hits are grouped by note type: " + heads.join(", "));
  let last = Infinity, falling = true;
  for (const c of list) { if (c.className === "ty") { last = Infinity; continue; } const k = +c.innerHTML.match(/<em>(\d+)<\/em>/)[1]; if (k > last) falling = false; last = k; }
  ok(falling && list[0].className === "ty", "inside a type the hits come by number of matches");
  // The pulsing ring marks notes changed within three days of the newest change.
  const newest = X.N.map(n => n.updated).sort().pop(), cut = new Date(new Date(newest) - 3 * 864e5).toISOString().slice(0, 10);
  const ring = X.N.filter(n => n.fresh);
  ok(ring.length > 0 && ring.length < X.N.length && X.N.every(n => n.fresh === (n.updated >= cut)), "ring on notes changed within 3 days: " + ring.length);
  q(""); ok(p.els.res.innerHTML === "", "empty search clears the list");
}
// 5. State filter: one state at a time, hidden notes leave the physics, the group bars follow.
{
  const p = load(1400, 900, 120), X = p.api; p.run(10);
  const rows = () => p.els.states.children, shown = () => X.N.filter(X.vis);
  ok(rows().length === 3 && /80 · 67 %/.test(rows()[0].innerHTML) && /40 · 33 %/.test(rows()[1].innerHTML) && /18 · 15 %/.test(rows()[2].innerHTML), "three rows with count and share");
  rows()[1].onclick();
  ok(shown().length === 40 && shown().every(n => n.state === "dormant"), "a click shows only that state: " + shown().length);
  const hidden = X.N.filter(n => !X.vis(n)), before = hidden.map(n => n.x + n.y + n.z), moved = shown().map(n => n.x);
  p.run(200);
  ok(hidden.every((n, i) => n.x + n.y + n.z === before[i]), "hidden notes do not move");
  ok(shown().some((n, i) => n.x !== moved[i]) && X.N.every(n => isFinite(n.x + n.sx)), "visible notes keep moving, all positions finite");
  const sum = p.els.bars.children.map(c => +c.innerHTML.match(/<em>([\d\s\u00a0]+) ·/)[1].replace(/\D/g, "")).reduce((a, b) => a + b, 0);
  ok(sum === 40, "group bars count the filtered notes: " + sum);
  rows()[2].onclick(); ok(shown().length === 18 && shown().every(n => n.unref), "another row replaces the first: " + shown().length);
  rows()[2].onclick(); ok(shown().length === 120, "a second click clears the filter");
  rows()[0].onclick(); const gone = X.N.find(n => n.state === "dormant"); X.select(gone);
  ok(shown().length === 120, "selecting a hidden note clears the filter");
  const old = load(1400, 900, 30, true); old.run(5);
  ok(old.els.statebox.style.display === "none" && old.api.N.every(old.api.vis), "data without states: section hidden, everything shown");
}
// 6. Period filter: counted back from the newest date in the data, by latest change or by first date.
{
  const p = load(1400, 900, 120), X = p.api; p.run(10);
  // Made-up dates: latest change 2026-09-01 .. 2026-12-27, so the newest is 2026-12-27. First date: 40 days earlier for every third note.
  X.N.forEach((n, i) => { n.first = i % 3 ? n.updated : new Date(new Date(n.updated) - 40 * 864e5).toISOString().slice(0, 10); });
  const set = (id, v) => { p.els[id].value = v; p.els[id].onchange(); }, shown = () => X.N.filter(X.vis);
  const newest = X.N.map(n => n.updated).sort().pop(), back = d => new Date(new Date(newest) - d * 864e5).toISOString().slice(0, 10);
  ok(newest === "2026-12-27" && p.els.pmode.disabled === true, "newest date found, mode selector off for all time");
  set("period", "Senaste dygnet"); ok(shown().length > 0 && shown().every(n => n.updated === newest), "latest day: only the newest date, " + shown().length + " notes");
  set("period", "Senaste 7 dagarna"); const seven = shown().length;
  ok(seven > 0 && shown().every(n => n.updated > back(7)) && X.N.filter(n => n.updated > back(7)).length === seven, "7 days by latest change: " + seven);
  ok(/räknat bakåt från 2026-12-27/.test(p.els.pinfo.textContent) && p.els.pmode.disabled === false, "the page says where the period counts from");
  const rows = p.els.states.children, total = +rows[0].innerHTML.match(/<em>(\d+) ·/)[1] + +rows[1].innerHTML.match(/<em>(\d+) ·/)[1];
  ok(total === seven, "state counts follow the period: " + total);
  set("pmode", "Ny i perioden"); const fresh = shown().length;
  ok(fresh > 0 && fresh < seven && shown().every(n => n.first > back(7)), "7 days by first date gives fewer: " + fresh);
  rows[0].onclick(); ok(shown().every(n => n.state === "active" && n.first > back(7)), "state and period combine");
  p.els.states.children[0].onclick();
  delete X.N[1].first; set("period", "Senaste 90 dagarna"); ok(!X.vis(X.N[1]), "a note without a date is hidden while a period is chosen");
  X.select(X.N[1]); ok(shown().length === 120 && p.els.period.value === "Hela tiden", "selecting a hidden note clears the period");
  p.run(60); ok(X.N.every(n => isFinite(n.x + n.sx)), "positions stay finite");
}
// 7. Help boxes: every "?" has a text, a box pins and closes, the texts hold no script.
{
  const p = load(1400, 900, 30), X = p.api; p.run(5);
  const keys = [...html.matchAll(/class="hq" data-h="([a-z]+)"/g)].map(m => m[1]);
  ok(keys.length === 8 && keys.every(k => X.HELP[k] && X.HELP[k][0] && X.HELP[k][1].length > 40), "each of the " + keys.length + " help buttons has a text");
  ok(Object.keys(X.HELP).every(k => keys.includes(k)), "no help text without a button");
  ok(Object.values(X.HELP).every(t => !/<script|on\w+=|javascript:/i.test(t[1])), "help texts hold no script");
  X.showHelp("state", null, false); ok(p.els.help.style.display === "block" && X.helpPin === null && /Orefererad/.test(p.els.help.innerHTML), "pointing shows the box without pinning");
  X.showHelp("period", null, true); ok(X.helpPin === "period" && /nyaste ändringen/.test(p.els.help.innerHTML), "a click pins it and replaces the text");
  p.g.onkeydown({ key: "Escape", code: "", target: { id: "", tagName: "BODY" }, preventDefault() {} });
  ok(p.els.help.style.display === "none" && X.helpPin === null, "Escape closes it");
  X.showHelp("size", null, true); p.els.hx.onclick(); ok(p.els.help.style.display === "none", "the close button closes it");
  X.showHelp("no-such-key", null, true); ok(p.els.help.style.display === "none", "an unknown key shows nothing");
}
// 8. Layout by meaning: alike notes gather whatever their links and group; the note panel lists them.
{
  const p = load(1400, 900, 120), X = p.api; p.run(400);
  const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z), mean = a => a.reduce((x, y) => x + y, 0) / a.length;
  const alike = () => mean(X.N.flatMap(n => n.sim.map(([b]) => dist(n, b)))), any = () => mean(X.N.flatMap((n, i) => X.N.slice(0, i).map(b => dist(n, b))));
  const before = alike() / any();
  p.els.layout.value = "Efter innehåll"; p.els.layout.onchange(); p.run(900);
  const after = alike() / any();
  ok(before > .6 && after < .35, `alike notes are close only in the layout by meaning: ${before.toFixed(2)} of the mean distance before, ${after.toFixed(2)} after`);
  ok(X.N.every(n => isFinite(n.x + n.sx)), "positions stay finite");
  const a = X.N[7], b = a.sim[0][0], other = X.N.find(n => n !== a && !a.nb.has(n) && !a.simset.has(n));
  X.hover = a; ok(X.lit(b) && !X.lit(other), "pointing at a note lights up its most alike notes");
  p.els.layout.value = "Efter länkar"; p.els.layout.onchange();
  ok(a.nb.has(b) || !X.lit(b), "in the layout by links only linked notes light up"); X.hover = null;
  X.select(a); ok(/Mest lika i innehåll/.test(p.els.info.innerHTML) && /90 %/.test(p.els.info.innerHTML), "the note panel lists the most alike notes with likeness");
  X.select(X.N[10]); ok(!/Mest lika i innehåll/.test(p.els.info.innerHTML), "no list for a note without likeness data");
  const old = load(1400, 900, 30, true); old.run(5);
  ok(old.els.laybox.style.display === "none", "data without likeness: the layout selector is hidden");
}
console.log(fails ? fails + " FAILED" : "all ok"); process.exit(fails ? 1 : 0);
