"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ref = (href, title) => href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(title)}</a>` : `<small>${esc(title)}缺失</small>`;
const rendered = new Map();
const math = tex => {
  if (rendered.has(tex)) return rendered.get(tex);
  let html;
  try { html = katex.renderToString(tex, {displayMode:true, throwOnError:true, trust:false, strict:"ignore", output:"htmlAndMathml"}); }
  catch { html = `<code class="fallback">${esc(tex)}</code>`; }
  if (rendered.size >= 128) rendered.delete(rendered.keys().next().value);
  rendered.set(tex, html);
  return html;
};
const equation = tex => `<div class="equation">${math(tex)}</div>`;
const byPaper = new Map(), entries = new Map(), chosen = new Map();
for (const row of db.rows) {
  if (!byPaper.has(row.paper)) byPaper.set(row.paper, []);
  byPaper.get(row.paper).push(row);
  entries.set(row.id, row);
}
for (const m of db.models) entries.set(m.key, m);
let activeModel = db.models[0], kind = "formula", tab = "space";
let page = 0, paperID = "", results = [], visible = new Map();
const statusName = s => ({unverified:"转录未核",needs_review:"转录待复核",latex_visually_checked:"已对照排版"}[s] || s);
const needsReview = r => r.status === "needs_review" || r.notes.length > 0;
const formulaLabel = r => r.label ? `式（${r.label}）` : "无式号";
const cite = (p, page) => `<div class="cite">${esc(p.title)}</div><div class="actions">${ref(p.pdf && p.pdf + "#page=" + page, "PDF 第 " + page + " 页 ↗")}${p.doi ? ref("https://doi.org/" + encodeURI(p.doi), "DOI ↗") : ""}</div>`;
const pick = id => `<button class="primary" data-pick="${esc(id)}">${chosen.has(id) ? "移出探索材料" : "加入探索材料"}</button>`;
function tabs(name) {
  tab = name;
  for (const id of ["space","learn","map","library","explore"]) $(id).hidden = id !== name;
  document.querySelectorAll("[data-tab]").forEach(b => b.setAttribute("aria-current", b.dataset.tab === name));
  $("heading").textContent = {space:"OLED 三维知识图谱",learn:"OLED 学习地图",map:"公式组",library:"文献索引",explore:"理论探索材料"}[name];
  if (name === "explore") explore();
  if (name === "library" && !$("record").childElementCount) search();
  if (name === "map" && !$("familyDetail").childElementCount) filterFamilies();
  if (name === "learn") {
    if (!$("topicCard").childElementCount) renderTopic("efficiency");
    if (!$("routeDetail").childElementCount) renderRoute("photon-budget");
  }
}
function drawMap() {
  const legend = '<div class="legend"><span>理论模型</span><i></i><span>文献公式</span><i></i><span>条件推论</span></div>';
  $("graph").innerHTML = legend + db.models.map(m => {
    const node = (type, cap, name) => `<button class="node" data-model="${esc(m.key)}" data-kind="${type}" aria-pressed="${m === activeModel && type === kind}"><small>${esc(cap)}</small><strong>${esc(name)}</strong></button>`;
    const wire = name => `<div class="wire"><span>${name}</span></div>`;
    return '<div class="lane">' + node("model", m.area, m.model) + wire("描述") + node("formula",formulaLabel(m), m.title) + wire("推导") + node("derived","本项目推导",m.derived) + '</div>';
  }).join("");
  const m = activeModel;
  const symbolList = Object.entries(m.symbols).map(([s,def]) => `<dt>${esc(s)}</dt><dd>${esc(def)}</dd>`).join("");
  $("modelDetail").innerHTML = `<div class="detail"><div class="panel pad"><div class="eyebrow">${esc(m.area)} · ${{model:"模型语境",formula:"文献公式",derived:"本项目条件推论"}[kind]}</div><h2>${esc(kind === "derived" ? m.derived : kind === "model" ? m.model : m.title)}</h2>${equation(kind === "derived" ? m.result : m.latex)}<p>${esc(kind === "derived" ? m.reason : m.meaning)}</p><div class="experiment"><label for="ratio" id="experimentLabel"></label><input type="range" min="0" max="4" step=".01" value="1" id="ratio"><output id="value"></output></div><div class="actions">${pick(m.key)}<button id="ask">用示例问题探索 ↗</button></div></div><div class="panel pad"><div class="eyebrow">来源与边界</div><h3>适用条件</h3><p>${esc(m.domain)}</p><dl class="symbols">${symbolList}</dl>${cite(m.citation,m.page)}<div class="actions">${ref(m.crop,"核对公式裁图 ↗")}</div></div></div>`;
  for (const research of Object.values(m).filter(item => item && typeof item === "object" && "entry" in item)) {
    const details = $("modelDetail").querySelector(".panel:last-child");
    details.insertAdjacentHTML("beforeend", `<h3>${esc(research.title)}</h3>
      <p>${esc(research.quantity)}</p><p>${esc(research.domain)}</p><p>${esc(research.inference)}</p>
      ${research.partition_inference ? `<p>${esc(research.partition_inference)}</p>` : ""}
      <div class="actions">${ref(research.entry, "阅读研究稿 ↗")}${research.material_test ? ref(research.material_test.entry, "材料检验 ↗") : ""}${research.partition_entry ? ref(research.partition_entry, "相邻停留时间与三相位测量 ↗") : ""}${"index" in research ? ref(research.index, "复算与数据索引 ↗") : ""}</div>`);
  }
  $("ratio").oninput = updateExperiment;
  updateExperiment();
  $("ask").onclick = () => {
    chosen.set(m.key, m);
    const prior = $("question").value.trim();
    if (!prior.includes(m.question)) $("question").value = [prior, m.question].filter(Boolean).join("\n");
    updateBasket(); tabs("explore");
  };
}
function updateExperiment() {
  const r = Number($("ratio").value);
  const experiments = {
    yield:["非辐射 / 辐射速率", "Φ", 1/(1+r)],
    decay:["归一化时间 t/τ（β 固定为 0.5）","L/L₀",Math.exp(-Math.sqrt(r))],
    field:["归一化场强 E/E₀","μₚ/μ(E=0)",Math.exp(Math.sqrt(r))]
  };
  const [name, sym, value] = experiments[activeModel.key];
  $("experimentLabel").textContent = name + " = " + r.toFixed(2);
  $("value").textContent = sym + " = " + value.toFixed(4);
}
function search(target = null) {
  const q = $("query").value.trim().toLowerCase(), filter = $("filter").value;
  visible = new Map(); results = [];
  for (const [id,p] of Object.entries(db.papers)) {
    const paperMatches = [id,p.title,p.doi].join(" ").toLowerCase().includes(q);
    const rows = (byPaper.get(id) || []).filter(r => (filter !== "review" || needsReview(r)) &&
        (paperMatches || [r.title,r.latex,JSON.stringify(r.variables)].join(" ").toLowerCase().includes(q)));
    if (rows.length || (filter === "all" && paperMatches)) {
      visible.set(id, rows); results.push(id);
    }
  }
  results.sort((a,b) => visible.get(b).length - visible.get(a).length || db.papers[a].title.localeCompare(db.papers[b].title));
  setPage(0, target);
}
function setPage(n, target) {
  page = n;
  const ids = results.slice(page*8,page*8+8);
  paperID = ids.includes(paperID) ? paperID : (ids[0] || "");
  $("matches").textContent = results.length + " 篇匹配 · " + [...visible.values()].reduce((n,rows) => n + rows.length,0) + " 条公式";
  $("page").textContent = results.length ? (page+1) + " / " + Math.ceil(results.length/8) : "0 / 0";
  $("prev").disabled = page === 0; $("next").disabled = (page+1)*8 >= results.length;
  $("list").innerHTML = ids.map(id => `<button class="item ${id === paperID ? "active":""}" data-paper="${esc(id)}">${esc(db.papers[id].title)}<small>${visible.get(id).length} 条匹配公式</small></button>`).join("");
  showPaper(target);
}
function symbols(row) {
  const values = Array.isArray(row.variables) ? row.variables : Object.keys(row.variables);
  return values.filter(s => typeof s === "string" && s.trim());
}
function showLinks(id) {
  const row = entries.get(id);
  const box = document.getElementById("links-" + id);
  if (box.childElementCount) {box.replaceChildren(); return;}
  const overlapping = [];
  const terms = new Set(symbols(row));
  for (const other of db.rows) {
    if (other.paper === row.paper || (db.papers[row.paper].sha && db.papers[other.paper].sha === db.papers[row.paper].sha)) continue;
    const shared = [...new Set(symbols(other).filter(s => terms.has(s)))];
    if (shared.length) overlapping.push({other,shared});
  }
  overlapping.sort((a,b) => b.shared.length-a.shared.length);
  const links = overlapping.slice(0,6).map(({other,shared}) =>
    `<button class="item" data-jump="${esc(other.id)}">${esc(other.title)}<small>同名符号　${esc(shared.join("，"))} · PDF 第 ${esc(other.page)} 页</small></button>`
  ).join("");
  box.innerHTML = `<div class="related"><div class="eyebrow">跨文献关联</div><p>有 ${overlapping.length} 条其他文献公式使用同名符号。物理含义和单位需逐篇核对。</p>${links}</div>`;
}
function jump(id) {
  const target = entries.get(id);
  $("query").value = target.paper;
  $("filter").value = "has";
  search(target);
  tabs("library");
  document.getElementById("formula-"+id)?.scrollIntoView({block:"center"});
}
function paperReview(paper) {
  const topic = {title_supported:"题名支持 OLED 主题", needs_topic_review:"主题待复核"}[paper.topic_status] || "主题状态未知";
  const training = {has_verified_latex:"有逐式核验回执", awaiting_scientific_review:"等待科学核验"}[paper.training_status] || "核验状态未知";
  return [topic, training, paper.verified_count == null ? "" : "已核原式 " + paper.verified_count + " 条",
    paper.failed_batches_at_export?.length ? "导出时异常批次 " + paper.failed_batches_at_export.join("、") : ""].filter(Boolean).join(" · ");
}
const formulasPerPage = 12;
function showPaper(target, start = 0) {
  if (!paperID) { $("record").innerHTML = '<p class="empty">没有匹配文献，可更换关键词或筛选条件。</p>'; return; }
  const p = db.papers[paperID], rows = visible.get(paperID);
  if (target) start = Math.max(0, Math.floor(rows.indexOf(target)/formulasPerPage)*formulasPerPage);
  const end = start + formulasPerPage;
  const pager = rows.length <= formulasPerPage ? "" : `<div class="pages">
    <button data-offset="${start-formulasPerPage}" ${start ? "" : "disabled"}>上一批公式</button>
    <span>${start+1}–${Math.min(end,rows.length)} / ${rows.length}</span>
    <button data-offset="${end}" ${end >= rows.length ? "disabled" : ""}>下一批公式</button></div>`;
  $("record").innerHTML = `<div class="eyebrow">单篇导出 · 已检查 ${p.checked} / ${p.expected} 页</div><h3>${esc(p.title)}</h3><div class="actions">${ref(p.export,"查看上游导出 ↗")}</div><p class="muted">文献收录 ${p.count} 条公式 · ${esc(paperReview(p))}</p>` +
    pager + (rows.length ? rows.slice(start,end).map(r => `<div class="formula" id="formula-${esc(r.id)}"><div class="meta">PDF 第 ${esc(r.page)} 页 · ${esc(formulaLabel(r))} · ${esc(statusName(r.status))}</div><h3>${esc(r.title)}</h3>${equation(r.latex)}<p class="muted">变量　${esc(Array.isArray(r.variables) ? r.variables.join("，") : Object.entries(r.variables).map(([k,v]) => k+" · "+v).join("，")) || "未知"}</p><p class="notes">${esc(r.notes.join(" · "))}</p><div class="actions">${pick(r.id)}<button data-family-of="${esc(r.id)}">查看公式组</button>${ref(p.pdf && p.pdf+"#page="+r.page,"原文 ↗")}${ref(r.crop,"裁图 ↗")}<button data-links="${esc(r.id)}">查看跨文献关联</button></div><div id="links-${esc(r.id)}"></div></div>`).join("") : '<p class="empty">本次导出尚无公式。</p>');
}
function context(item) {
  if (item.key) {
    const m = item;
    const group = familyOf.get(m.key);
    return [m.model + " / " + m.title, "公式组　" + group.title, "归组依据　" + (group.reason || "当前单条收录"), "文献公式　" + m.latex, "语境　" + m.meaning,
      "条件　" + m.domain, "符号　" + JSON.stringify(m.symbols), "本项目推导　" + m.result,
      "推导依据　" + m.reason, "出处　" + m.citation.title + " | DOI " + m.citation.doi,
      "PDF 第 " + m.page + " 页，" + formulaLabel(m) + "，裁图区 " + m.region,
      "PDF SHA-256　" + m.citation.sha, "状态　已对照示例裁图，条件推论需独立检验。"].join("\n");
  }
  const p = db.papers[item.paper];
  const group = familyOf.get(item.id);
  return [item.title, "公式组　" + group.title, "归组依据　" + (group.reason || "当前单条收录"), "转录　" + item.latex, "变量　" + JSON.stringify(item.variables),
      "适用条件　未知，须回原文核对", "转录状态　" + statusName(item.status),
      "论文导出　" + paperReview(p), "科学核验　" + (item.scientific ? "上游标记已核" : "未确认"), ...item.notes,
      "出处　"+p.title + (p.doi ? " | DOI " + p.doi : ""), "PDF 第 "+item.page+" 页，"+formulaLabel(item),
      "论文 "+item.paper+"，批次 "+item.batch, "PDF SHA-256　"+p.sha, "导出 SHA-256　"+p.fingerprint].join("\n");
}
function preview() {
  $("message").textContent = "";
  $("copy").disabled = chosen.size === 0;
  $("preview").textContent = chosen.size ? [
    "研究问题", $("question").value.trim() || "请根据下列材料提出一个可以推导或证伪的问题。",
    ...[...chosen.values()].map((item,i) => "["+(i+1)+"] "+context(item)),
    "请引用材料编号，先列共同假设、量纲和参数定义，再逐步推导。跨论文的变量对应须给出物理依据。分别标明原文命题、数学推论、待验证假设，并给出边界情形或反例。",
    "本地图谱版本　"+version].join("\n\n") : "从理论图谱或文献索引加入公式后，可在这里核对完整材料。";
}
function explore() {
  $("selection").innerHTML = chosen.size ? [...chosen].map(([id,item]) => `<div class="selection-item"><span>${esc(item.title)}</span><button data-pick="${esc(id)}">移除</button></div>`).join("") : '<p class="empty">尚未选取公式。</p>';
  preview();
}
function updateBasket() {
  $("basket").textContent = chosen.size;
  document.querySelectorAll("[data-pick]").forEach(b => {
    if (!b.closest("#selection")) b.textContent = chosen.has(b.dataset.pick) ? "移出探索材料" : "加入探索材料";
  });
}
document.addEventListener("click", event => {
  const b = event.target.closest("button"); if (!b) return;
  if (b.dataset.tab) tabs(b.dataset.tab);
  if (b.dataset.model) {activeModel = entries.get(b.dataset.model); kind = b.dataset.kind; drawMap();}
  if (b.dataset.offset !== undefined) showPaper(null, Number(b.dataset.offset));
  if (b.dataset.paper && b.dataset.paper !== paperID) {
    paperID = b.dataset.paper;
    $("list").querySelector(".active")?.classList.remove("active");
    b.classList.add("active");
    showPaper();
  }
  if (b.dataset.links) showLinks(b.dataset.links);
  if (b.dataset.jump) jump(b.dataset.jump);
  if (b.dataset.pick) {
    const id = b.dataset.pick;
    if (chosen.has(id)) chosen.delete(id); else chosen.set(id, entries.get(id));
    updateBasket(); if (tab === "explore") explore();
  }
});
$("query").oninput = $("filter").onchange = () => search();
$("prev").onclick = () => setPage(page-1); $("next").onclick = () => setPage(page+1);
$("question").oninput = preview;
$("copy").onclick = async () => {
  try { await navigator.clipboard.writeText($("preview").textContent); $("message").textContent = "已复制"; }
  catch { const range=document.createRange(); range.selectNodeContents($("preview")); const s=getSelection(); s.removeAllRanges(); s.addRange(range); $("message").textContent="已选中材料，请按系统复制快捷键"; }
};
$("counts").innerHTML = [[db.families.length,"公式组"],[db.rows.length,"候选公式"],[Object.keys(db.papers).length,"单篇导出"]].map(([v,label]) => `<span><strong>${v}</strong>${label}</span>`).join("");
$("examples").ontoggle = () => {
  if ($("examples").open && !$("modelDetail").childElementCount) drawMap();
};
