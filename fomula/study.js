"use strict";
const knowledge = db.knowledge;
const familyIndex = new Map(db.families.map(f => [f.id, f]));
const topics = Object.values(knowledge.topics);
const routes = Object.values(knowledge.routes);
const edges = Object.values(knowledge.relations);
const topicCounts = new Map();
for (const topic of Object.values(knowledge.topic_of)) {
  topicCounts.set(topic, (topicCounts.get(topic) || 0) + 1);
}
const relationNames = edge => [...edge.inputs, edge.output];
const activeEdges = edges.filter(edge => edge.available);
const anchorFamily = name => familyIndex.get(knowledge.anchors[name].family);
const topicButton = key => `<button data-topic="${esc(key)}">${esc(knowledge.topics[key].title)}</button>`;
const routeButton = route => `<button data-route="${esc(route.id)}">${esc(route.title)}</button>`;
function anchorButton(name) {
  const anchor = knowledge.anchors[name];
  if (!anchor) return '<small>原式版本待核对</small>';
  const row = entries.get(anchor.record);
  return `<button data-jump="${esc(row.id)}" title="${esc(db.papers[row.paper].title)}">${esc(anchorFamily(name).title)} · p.${esc(row.page)}</button>`;
}
function routeTopics(route) {
  return new Set(route.steps.flatMap(key => relationNames(knowledge.relations[key]))
    .filter(name => knowledge.anchors[name]).map(name => knowledge.topic_of[knowledge.anchors[name].family]));
}

function renderTopic(key) {
  const topic = knowledge.topics[key];
  const next = topics.filter(t => t.prerequisites.includes(key));
  const applicable = routes.filter(route => routeTopics(route).has(key));
  $("topicSelect").value = key;
  $("topicCard").innerHTML = `<div class="concept-flow">
    <div><h3>建议先学</h3><div class="concept-links">${topic.prerequisites.map(topicButton).join("") || '<small>可从本知识点开始</small>'}</div></div>
    <div class="concept-main"><div class="eyebrow">${esc(topic.domain)}</div><h2>${esc(topic.title)}</h2><p>${esc(topic.summary)}</p>
      <button data-scope="${esc(key)}">浏览 ${topicCounts.get(key) || 0} 个公式组 ↗</button></div>
    <div><h3>接下来可学</h3><div class="concept-links">${next.map(t => topicButton(t.id)).join("") || '<small>可深入下方公式与出处</small>'}</div></div>
    </div>${applicable.length ? `<div class="topic-routes"><small>相关推导</small> ${applicable.map(routeButton).join(" ")}</div>` : ""}`;
}

function renderRoute(key) {
  const route = knowledge.routes[key];
  $("routeSelect").value = key;
  const steps = route.steps.map((id, i) => {
    const edge = knowledge.relations[id];
    return `<details class="step" ${i === 0 ? "open" : ""}>
      <summary><small>${esc(edge.type)}</small> ${esc(edge.title)}</summary>
      <div class="step-body"><div class="formula-flow"><div>${edge.inputs.map(anchorButton).join(" + ")}</div><span>→</span>${anchorButton(edge.output)}</div>
        <p>${esc(edge.operation)}</p>${equation(edge.result)}
        <p class="muted">成立条件　${esc(edge.conditions)}</p>
        ${edge.reference ? ref(edge.reference.href, edge.reference.label) : ""}</div></details>`;
  }).join("");
  const names = new Set(route.steps.flatMap(id => relationNames(knowledge.relations[id])));
  const sourceIds = new Set([...names].filter(name => knowledge.anchors[name]).map(name => knowledge.anchors[name].record));
  const sources = [...sourceIds].map(id => entries.get(id));
  const papers = new Set(sources.map(row => row.paper));
  const incomplete = [...papers].filter(id => !db.papers[id].complete).length;
  const visual = sources.filter(row => row.notes.includes("原页需视觉复核")).length;
  const verified = sources.filter(row => row.scientific).length;
  const needsTranscription = sources.filter(row => row.status === "needs_review").length;
  const topicReview = [...papers].filter(id => db.papers[id].topic_status === "needs_topic_review").length;
  const example = route.example;
  const values = fields => Object.entries(fields).map(([k, v]) => esc(k) + " = " + esc(v.value) + " " + esc(v.unit)).join("，");
  $("routeDetail").innerHTML = `<div class="eyebrow">学习目标</div><h2>${esc(route.goal)}</h2>
    ${route.research_index ? `<p>${ref(route.research_index, "研究交付索引")} · ${ref("reverse-index.json", "发布文件与核验状态")}</p>` : ""}
    <div class="route-steps">${steps}</div>
    <div class="study-exercises"><div><h3>数值自检</h3><p>${esc(route.benchmark)}</p>
      ${example ? `<p>${esc(example.origin)}</p><p>输入　${values(example.inputs)}</p><p>期望值　${values(example.expected)}</p>` : ""}</div>
      <div><h3>进一步推导</h3><p>${esc(route.question)}</p></div></div>
    <p class="muted">已绑定 ${sources.length} 条原式，其中 ${verified} 条有上游科学核验回执，${needsTranscription} 条转录待复核，${visual} 条原页待视觉复核。涉及 ${papers.size} 篇来源，其中 ${incomplete} 篇尚未查完全部预期页，${topicReview} 篇的主题待复核。</p>
    <div class="actions"><button class="primary" data-import-route="${esc(key)}" ${route.available ? "" : "disabled"}>将推导和出处加入探索材料</button>
    <small>${route.available ? "公式来自逐篇导出，连接与练习由本项目整理。" : "部分来源版本待核对。"}</small></div>`;
}

function renderConnections(family) {
  const topic = knowledge.topic_of[family.id];
  const related = activeEdges.filter(e => relationNames(e).some(a => knowledge.anchors[a].family === family.id));
  const methods = Object.entries(knowledge.method_of[family.id] || {}).map(([key, ids]) =>
    `<button data-method="${esc(key)}" title="${esc(knowledge.methods[key].question)}">${esc(knowledge.methods[key].title)} · ${ids.length} 条原式</button>`
  ).join("");
  const links = related.map(e => {
    const input = e.inputs.some(a => knowledge.anchors[a].family === family.id);
    return `<details><summary>${input ? "用本组公式" : "回看前提"} · ${esc(e.title)}</summary><p>${esc(e.operation)}</p>
      <p class="muted">${esc(e.conditions)}</p><div class="formula-flow">${e.inputs.map(anchorButton).join(" + ")} → ${anchorButton(e.output)}</div></details>`;
  }).join("");
  const members = new Set(family.members);
  // Expand only this neighborhood; global single-letter postings can be very large.
  const leads = [];
  let leadCount = 0;
  const checked = new Set(Object.values(db.inference?.signatures || {}).map(s => s.record));
  function visible(id) {
    const r = entries.get(id);
    return r && !r.page_conflict && (r.scientific || checked.has(id) ||
      (!r.visual_review_required && r.status !== "needs_review"));
  }
  function addLead(source,target,symbol) {
    if (!visible(source) || !visible(target)) return;
    leadCount++;
    if (leads.length < 30) leads.push({source,target,symbol});
  }
  for (const [symbol,defs] of Object.entries(knowledge.symbol_index.definitions)) {
    const users = knowledge.symbol_index.uses[symbol] || [];
    for (const m of members) {
      if (defs.includes(m)) for (const t of users) { if (!members.has(t)) addLead(m,t,symbol); }
      if (users.includes(m)) for (const s of defs) { if (!members.has(s)) addLead(s,m,symbol); }
    }
  }
  const suggestions = leads.map(e => {
    const used = members.has(e.source);
    const other = entries.get(used ? e.target : e.source);
    return `<button data-jump="${esc(other.id)}">${esc(e.symbol)} · ${used ? "使用处" : "定义候选"} · p.${esc(other.page)} ${esc(formulaLabel(other))}</button>`;
  }).join("");
  const physics = db.inference || {};
  const signatures = Object.entries(physics.signatures || {}).filter(([,s]) => s.family === family.id);
  const findings = Object.values(physics.claims || {}).filter(c => signatures.some(([k]) => k in c.premises));
  const claims = findings.map(c => {
    const results = c.candidates.map(x => x.output + " = " + x.expression +
      (x.nonzero.length ? "（要求 " + x.nonzero.join("、") + " 均非零）" : ""));
    return `<details><summary>条件推论 · ${esc(c.domain)}</summary><p>${esc(results.join("；"))}</p>
      <p>${esc(c.conditions.join("；"))}</p>${c.scale_invariance ? `<p>${esc(c.scale_invariance.failure_regime)}</p>` : ""}</details>`;
  }).join("");
  $("familyConnections").innerHTML = `<div class="actions"><small>知识点</small>${topic ? topicButton(topic) : '<small>待定位</small>'}
    ${topic ? `<button data-scope="${esc(topic)}">同知识点公式组</button>` : ""}</div>${methods ? `<div class="actions"><small>数学结构</small>${methods}</div>` : ""}${links}${claims}
    ${leads.length ? `<details><summary>同符号线索 · ${leadCount} 条</summary><p class="muted">展示前 ${leads.length} 条定义与使用候选，跨篇须核对物理量、单位与条件。</p><div class="actions">${suggestions}</div></details>` : ""}`;
}

function importRoute(key) {
  const route = knowledge.routes[key];
  if (!route.available) return;
  const parts = [route.goal];
  for (const id of route.steps) {
    const edge = knowledge.relations[id];
    const names = relationNames(edge);
    for (const name of names) {
      const source = knowledge.anchors[name].record;
      chosen.set(source, entries.get(source));
    }
    const label = a => {
      const row = entries.get(knowledge.anchors[a].record);
      return row.paper + " 第" + row.page + "页 " + formulaLabel(row);
    };
    parts.push(edge.title + "（" + edge.type + "）\n" + edge.inputs.map(label).join(" + ") + " → " + label(edge.output) +
      "\n" + edge.operation + "\n条件　" + edge.conditions + "\n关系式　" + edge.result);
    if (edge.reference) parts.push(edge.reference.label + "　" + edge.reference.href);
  }
  parts.push("数值自检　" + route.benchmark, route.question);
  const text = parts.join("\n\n");
  const prior = $("question").value.trim();
  if (!prior.includes(text)) $("question").value = [prior,text].filter(Boolean).join("\n\n");
  updateBasket();
  tabs("explore");
}
$("methodFilter").innerHTML += Object.values(knowledge.methods)
  .map(m => `<option value="${esc(m.id)}">${esc(m.title)}</option>`).join("");
$("methodFilter").onchange = filterFamilies;
const domains = [...new Set(topics.map(t => t.domain))];
$("topicSelect").innerHTML = domains.map(domain => `<optgroup label="${esc(domain)}">${topics.filter(t => t.domain === domain)
  .map(t => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("")}</optgroup>`).join("");
$("routeSelect").innerHTML = routes.map(r => `<option value="${esc(r.id)}">${esc(r.title)}</option>`).join("");
$("topicSelect").onchange = e => renderTopic(e.target.value);
$("routeSelect").onchange = e => renderRoute(e.target.value);
document.addEventListener("click", event => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.topic) {
    tabs("learn"); renderTopic(b.dataset.topic); $("topicCard").scrollIntoView({block:"center"});
  }
  if (b.dataset.route) {
    tabs("learn"); renderRoute(b.dataset.route); $("routeDetail").scrollIntoView({block:"start"});
  }
  if (b.dataset.method) {
    scopedTopic = ""; $("familyQuery").value = ""; $("familyFilter").value = "all";
    $("methodFilter").value = b.dataset.method;
    tabs("map"); filterFamilies(); $("methodFilter").scrollIntoView({block:"center"});
  }
  if (b.dataset.scope) {
    $("methodFilter").value = "";
    scopedTopic = b.dataset.scope; $("familyQuery").value = ""; $("familyFilter").value = "all";
    tabs("map"); filterFamilies(); $("familyQuery").scrollIntoView({block:"center"});
  }
  if (b.dataset.importRoute) importRoute(b.dataset.importRoute);
  if (b.dataset.tab === "map") showFamily();
});
if (knowledge.unassigned.length) {
  const pending = document.createElement("button");
  pending.dataset.scope = "pending";
  pending.textContent = "待定位公式组 · " + knowledge.unassigned.length;
  $("learn").append(pending);
}
renderTopic("efficiency");
renderRoute("photon-budget");
if (selectedFamily) renderConnections(selectedFamily);
