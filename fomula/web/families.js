"use strict";
const familyOf = new Map();
const searchText = new Map();
const paperCounts = new Map();
for (const family of db.families) {
  const papers = new Set();
  for (const id of family.members) {
    const row = entries.get(id);
    const paper = row.citation || db.papers[row.paper];
    familyOf.set(id, family);
    papers.add(paper.sha || row.paper);
  }
  paperCounts.set(family.id, papers.size);
}
function familyText(family) {
  if (!searchText.has(family.id)) {
    const terms = [family.title, family.reason];
    for (const id of family.members) {
      const row = entries.get(id), paper = row.citation || db.papers[row.paper];
      terms.push(row.paper, paper.title, paper.doi, row.title, row.latex, JSON.stringify(row.variables || row.symbols));
    }
    searchText.set(family.id, terms.join(" ").toLowerCase());
  }
  return searchText.get(family.id);
}
const familyPageSize = 8;
let filteredFamilies = [];
let familyPage = 0;
let selectedFamily;
let scopedTopic = "";

function filterFamilies() {
  const query = $("familyQuery").value.trim().toLowerCase();
  const filter = $("familyFilter").value;
  $("topicScope").hidden = !scopedTopic;
  $("topicScope").querySelector("span").textContent = db.knowledge.topics[scopedTopic]?.title || "待定位";
  const picker = $("subtopicFilter");
  if (picker.dataset.topic !== scopedTopic) {
    const labels = new Set(db.families.filter(f => scopedTopic && db.knowledge.topic_of[f.id] === scopedTopic)
      .map(f => db.knowledge.subtopic_of[f.id]).filter(Boolean));
    picker.innerHTML = '<option value="">全部专题</option>' + [...labels].map(label =>
      `<option value="${esc(label)}">${esc(label)}</option>`).join("");
    picker.hidden = !labels.size;
    picker.dataset.topic = scopedTopic;
  }
  const method = $("methodFilter").value;
  $("methodQuestion").textContent = db.knowledge.methods[method]?.question || "";
  filteredFamilies = db.families.filter(f => (!picker.value || db.knowledge.subtopic_of[f.id] === picker.value) && (!method || db.knowledge.method_of[f.id]?.[method]) && (!scopedTopic || (db.knowledge.topic_of[f.id] || "pending") === scopedTopic) && (!query || familyText(f).includes(query)) &&
    (filter !== "merged" || f.members.length > 1) && (filter !== "cross" || paperCounts.get(f.id) > 1));
  familyPage = 0;
  showFamilyPage();
}

function showFamilyPage(preferred) {
  const pages = Math.ceil(filteredFamilies.length / familyPageSize);
  const start = familyPage * familyPageSize;
  const current = filteredFamilies.slice(start, start + familyPageSize);
  selectedFamily = current.find(f => f.id === preferred) || current[0];
  $("familyCount").textContent = filteredFamilies.length + " 个公式组";
  $("familyPage").textContent = pages ? (familyPage + 1) + " / " + pages : "0 / 0";
  $("familyPrev").disabled = familyPage === 0;
  $("familyNext").disabled = familyPage + 1 >= pages;
  $("familyList").innerHTML = current.map(f => `<button class="item ${f === selectedFamily ? "active" : ""}" data-family="${esc(f.id)}" aria-pressed="${f === selectedFamily}">${esc(f.title)}<small>${f.members.length} 条记录 · ${paperCounts.get(f.id)} 份来源 PDF</small></button>`).join("");
  showFamily();
}

function showFamily() {
  const family = selectedFamily;
  if (!family) {
    $("familyDetail").innerHTML = '<p class="empty">没有匹配的公式组。</p>';
    return;
  }
  const variants = family.members.map(id => {
    const row = entries.get(id);
    const paper = row.citation || db.papers[row.paper];
    const state = row.key ? "整理示例" : statusName(row.status);
    const open = row.key
      ? `<button data-example="${esc(id)}">查看模型推导</button>`
      : `<button data-jump="${esc(id)}">查看文献记录</button>`;
    return `<div class="variant"><div class="meta">${esc(state)} · PDF 第 ${esc(row.page)} 页 · ${esc(formulaLabel(row))}</div>
      <h3>${esc(row.title)}</h3>${equation(row.latex)}
      <div class="cite">${esc(paper.title)}</div><div class="actions">${ref(paper.pdf && paper.pdf + "#page=" + row.page, "原文 ↗")}${ref(row.crop, "裁图 ↗")}${open}${pick(id)}</div></div>`;
  }).join("");
  $("familyDetail").innerHTML = `<div class="family-root"><div class="eyebrow">公式组 · ${family.members.length} 条来源记录</div>
    <h2>${esc(family.title)}</h2><p>${esc(family.reason || "当前单条收录，保留原始符号与文献出处。")}</p></div>
    <div id="familyConnections"></div><div class="variants">${variants}</div>`;
  renderConnections(family);
}

function openFamily(id) {
  const f = familyOf.get(id);
  if (!f) return;
  tabs("map");
  $("familyQuery").value = "";
  $("familyFilter").value = "all";
  scopedTopic = "";
  $("topicScope").hidden = true;
  $("methodFilter").value = "";
  $("methodQuestion").textContent = "";
  $("subtopicFilter").hidden = true;
  $("subtopicFilter").value = "";
  $("subtopicFilter").dataset.topic = "";
  filteredFamilies = db.families;
  familyPage = Math.floor(db.families.indexOf(f) / familyPageSize);
  showFamilyPage(f.id);
  $("familyDetail").scrollIntoView({block:"start"});
}

document.addEventListener("click", event => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.family && b.dataset.family !== selectedFamily?.id) {
    selectedFamily = familyIndex.get(b.dataset.family);
    for (const item of $("familyList").children) {
      item.classList.toggle("active", item === b);
      item.setAttribute("aria-pressed", item === b);
    }
    showFamily();
  }
  if (b.dataset.familyOf) openFamily(b.dataset.familyOf);
  if (b.dataset.example) {
    activeModel = entries.get(b.dataset.example);
    kind = "formula";
    $("examples").open = true;
    drawMap();
    $("modelDetail").scrollIntoView({block:"start"});
  }
});
$("familyQuery").oninput = filterFamilies;
$("subtopicFilter").onchange = filterFamilies;
$("familyFilter").onchange = filterFamilies;
$("familyPrev").onclick = () => { familyPage--; showFamilyPage(); };
$("familyNext").onclick = () => { familyPage++; showFamilyPage(); };

$("clearTopic").onclick = () => {
  scopedTopic = "";
  $("methodFilter").value = "";
  $("familyFilter").value = "all";
  $("familyQuery").value = "";
  filterFamilies();
};
