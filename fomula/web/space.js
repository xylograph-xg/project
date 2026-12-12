"use strict";
(() => {
  const palette = ["#a59be6","#7db6d5","#88c4b0","#e5b47c","#d799ad","#aebbc7"];
  const root = "overview", all = "all";
  const catalog = new Map();
  const children = new Map();
  function register(id, type, title, parent, color, source) {
    const node = {id,type,title,parent,color,source};
    catalog.set(id,node);
    if (parent) {
      if (!children.has(parent)) children.set(parent,[]);
      children.get(parent).push(id);
    }
    return node;
  }
  const get = id => catalog.get(id);
  const kids = id => children.get(id) || [];
  const key = (kind,id) => kind+":"+id;
  const domainID = d => key("domain",d);
  const topicID = t => key("topic",t);
  const familyID = f => key("family",f);
  const pendingDomain = domainID("待定位");
  const types = {overview:"总览",all:"全库",domain:"领域",topic:"知识点",subtopic:"专题",family:"公式组",relation:"推导步骤",route:"学习路线"};
  register(root,"overview","OLED",null,"#ebd7ac");
  register(all,"all","全库",null,"#ebd7ac");
  for (const [i,d] of domains.entries()) register(domainID(d),"domain",d,root,palette[i%palette.length]);
  for (const t of topics) register(topicID(t.id),"topic",t.title,domainID(t.domain),get(domainID(t.domain)).color,t);
  if (knowledge.unassigned.length) {
    register(domainID("待定位"),"domain","待定位",root,"#abb9b1");
    register(topicID("pending"),"topic","待定位公式组",domainID("待定位"),"#abb9b1");
  }
  for (const f of db.families) {
    let parent = topicID(knowledge.topic_of[f.id] || "pending");
    const label = knowledge.subtopic_of[f.id];
    if (label) {
      const section = key("subtopic", parent + ":" + label);
      if (!catalog.has(section)) register(section,"subtopic",label,parent,get(parent).color);
      parent = section;
    }
    register(familyID(f.id),"family",f.title,parent,get(parent).color,f);
  }
  for (const e of activeEdges) register(key("edge",e.id),"relation",e.title,null,"#f0ce7d",e);
  for (const r of routes.filter(r => r.available)) register(key("route",r.id),"route",r.title,null,"#90d1eb",r);
  const edgeFamilies = e => [...new Set(relationNames(e).map(a => familyID(knowledge.anchors[a].family)))];
  const related = id => activeEdges.filter(e => edgeFamilies(e).includes(id));
  const radius = {overview:13,domain:11,topic:6,subtopic:5,family:4,relation:7};
  const corners = (i,n,r=1) => {
    const a = 2*Math.PI*i/n - Math.PI/2;
    return {x:r*Math.cos(a),y:r*.79*Math.sin(a),z:r*.30*Math.cos(2*a+.5)};
  };
  // Fibonacci shells spread large neighborhoods in all three dimensions.
  function shell(i,n,r) {
    const z = 1-2*(i+.5)/n, a = i*Math.PI*(3-Math.sqrt(5))+.6, t = Math.sqrt(1-z*z);
    return {x:r*t*Math.cos(a),y:r*t*Math.sin(a),z:r*z};
  }
  const add = (a,b) => ({x:a.x+b.x,y:a.y+b.y,z:a.z+b.z});
  const origin = {x:0,y:0,z:0};
  const button = (id,label=get(id).title) => `<button data-space-id="${esc(id)}">${esc(label)}</button>`;
  let scene = root;
  let previous = [];
  const view = new OrbitView($("spaceCanvas"), id => navigate(id), n => {
    $("spaceHover").hidden = !n;
    if (n) $("spaceHover").textContent = types[n.type]+" · "+n.title;
  });

  function graph(id) {
    const selected = get(id), nodes = new Map(), links = [];
    function place(nodeID, xyz, size, label=false) {
      const n = get(nodeID);
      nodes.set(nodeID,{...n,...xyz,size:size || radius[n.type],label});
    }
    const connect = (from,to,type="branch") => links.push({from,to,type});
    const priorLinks = () => {
      for (const t of topics) {
        for (const p of t.prerequisites) {
          if (nodes.has(topicID(t.id)) && nodes.has(topicID(p))) connect(topicID(p),topicID(t.id),"prior");
        }
      }
    };
    if (id===root || id===all) {
      place(root,origin,14,true);
      kids(root).filter(d => id===all || d!==pendingDomain).forEach((d,i,ds) => {
        const hub = corners(i,ds.length,.84);
        hub.x *= 1.32;
        place(d,hub,8,true); connect(root,d);
        kids(d).forEach((t,j,ts) => {
          const offset = corners(j,ts.length,.255);
          offset.z += .11*Math.sin(j*2.4+i);
          const center = add(hub,offset);
          place(t,center,id===all ? 3.3 : 4,false); connect(d,t);
          if (id===all) kids(t).forEach((f,k,fs) => {
            const pos = add(center,shell(k,fs.length,.112));
            place(f,pos,2); connect(t,f);
            kids(f).forEach((g,m,gs) => {
              place(g,add(pos,shell(m,gs.length,.035)),1.5); connect(f,g);
            });
          });
        });
      });
      priorLinks();
    } else if (selected.type==="domain" || selected.type==="topic" || selected.type==="subtopic") {
      place(id,origin,12,true);
      kids(id).forEach((child,i,ids) => {
        const small = ids.length<=12;
        const xyz = small ? corners(i,ids.length,.83) : shell(i,ids.length,.83);
        place(child,xyz,small ? 8 : 4.8,small || i%Math.ceil(ids.length/6)===0);
        connect(id,child);
      });
      priorLinks();
    } else {
      let steps;
      if (selected.type==="route") steps = selected.source.steps.map(s => knowledge.relations[s]);
      else if (selected.type==="relation") steps = [selected.source];
      else steps = related(id);
      const ids = new Set();
      if (selected.type==="family") {
        ids.add(id); ids.add(selected.parent); connect(selected.parent,id);
      }
      for (const step of steps) {
        const stepID = key("edge",step.id);
        ids.add(stepID);
        for (const f of edgeFamilies(step)) ids.add(f);
        const inputs = new Set(step.inputs.map(a => familyID(knowledge.anchors[a].family)));
        inputs.forEach(f => connect(f,stepID,"use"));
        connect(stepID,familyID(knowledge.anchors[step.output].family),"use");
      }
      // Rank every input before its operation, and the result after it. A cyclic
      // neighborhood uses a ring; direction still comes from the actual arrows.
      const pending = new Set(ids), columns = [];
      while (pending.size) {
        const ready = [...pending].filter(n => !links.some(l => l.to===n && pending.has(l.from)));
        if (!ready.length) break;
        columns.push(ready); ready.forEach(n => pending.delete(n));
      }
      if (pending.size) {
        [...ids].forEach((n,i) => place(n,corners(i,ids.size,.82),n===id ? 12 : 7,true));
      } else {
        columns.forEach((column,i) => column.forEach((n,j) => {
          const x = columns.length===1 ? 0 : (i/(columns.length-1)-.5)*1.76;
          const y = column.length===1 ? .16*Math.sin(i*1.45) : (j/(column.length-1)-.5)*1.1;
          place(n,{x,y,z:.26*Math.sin(i*1.7+j*2.3)},n===id ? 12 : 7,true);
        }));
      }
    }
    return {nodes:[...nodes.values()],links};
  }

  function side(id, start=0) {
    const n = get(id);
    const limit = 60;
    const childrenPage = kids(id).slice(start,start+limit);
    const pager = kids(id).length <= limit ? "" : `<div class="pages">
      <button data-start="${start-limit}" ${start ? "" : "disabled"}>上一页</button>
      <span>${start+1}–${start+childrenPage.length}</span>
      <button data-start="${start+limit}" ${start+limit >= kids(id).length ? "disabled" : ""}>下一页</button></div>`;
    const colorDot = color => `<i style="background:${color}"></i>`;
    const nodeList = (ids,counts=false) => '<div class="space-node-list">'+ids.map(s => {
      const t=get(s);
      const topicIDs=kids(s);
      const detail = counts && t.type==="domain" ? `<small>${topicIDs.length} 个知识点 · ${topicIDs.reduce((sum,k)=>sum+(topicCounts.get(get(k).source?.id) || 0),0)} 个公式组</small>` : t.type==="subtopic" ? `<small>${kids(s).length} 个公式组</small>` : "";
      return `<button data-space-id="${esc(s)}">${colorDot(t.color)}<span>${esc(t.title)}${detail}</span><b aria-hidden="true">›</b></button>`;
    }).join("")+'</div>';
    let body = "";
    if (id===root || id===all) {
      body = `<h2>研究领域</h2><p class="muted">选择领域，逐层查看知识点与公式。</p>${nodeList(kids(root).filter(d=>d!==pendingDomain),true)}
        ${knowledge.unassigned.length ? `<div class="pending-link">${button(topicID("pending"),"待定位公式组 · "+knowledge.unassigned.length)}</div>` : ""}
        <label for="spaceRoute">按推导顺序学习</label><select id="spaceRoute"><option value="">选择一条学习路线</option>${routes.filter(r => r.available).map(r => `<option value="${esc(key("route",r.id))}">${esc(r.title)}</option>`).join("")}</select>`;
    } else if (n.type==="domain" || n.type==="topic" || n.type==="subtopic") {
      body = `<small>${types[n.type]}</small><h2>${esc(n.title)}</h2>${n.source ? `<p>${esc(n.source.summary)}</p>` : ""}
        <h3>${n.type==="domain" ? "知识点" : get(kids(id)[0])?.type==="subtopic" ? "专题" : "公式组"} · ${kids(id).length}</h3>${pager}${nodeList(childrenPage,n.type==="domain")}`;
      if (n.type==="topic" && n.source) {
        const pre = n.source.prerequisites.map(topicID);
        if (pre.length) body += `<h3>建议先学</h3>${nodeList(pre)}`;
      }
    } else if (n.type==="family") {
      const f=n.source, row=entries.get(f.members[0]);
      body = `<small>公式组 · ${f.members.length} 条来源记录</small><h2>${esc(f.title)}</h2>${equation(row.latex)}
        <p>${esc(f.reason || "本组当前收录一条记录。")}</p>
        <button class="primary" data-family-of="${esc(f.members[0])}">查看原式与文献出处 ↗</button>
        <h3>所属${types[get(n.parent).type]}</h3>${nodeList([n.parent])}`;
      const steps=related(id);
      body += steps.length ? `<h3>已整理的推导</h3>${nodeList(steps.map(e => key("edge",e.id)))}` : '<p class="muted">本组待补公式间的推导关系。</p>';
    } else if (n.type==="relation") {
      const e=n.source;
      body = `<small>${esc(e.type)}</small><h2>${esc(e.title)}</h2><p>${esc(e.operation)}</p>${equation(e.result)}
        <h3>成立条件</h3><p>${esc(e.conditions)}</p><h3>输入公式</h3>${nodeList([...new Set(e.inputs.map(a => familyID(knowledge.anchors[a].family)))])}
        <h3>目标公式</h3>${nodeList([familyID(knowledge.anchors[e.output].family)])}`;
    } else {
      const r=n.source;
      body = `<small>学习路线</small><h2>${esc(r.goal)}</h2><h3>按顺序查看推导</h3>${nodeList(r.steps.map(s => key("edge",s)))}
        <button data-route="${esc(r.id)}">查看条件与数值自检 ↗</button>`;
    }
    $("spaceSide").innerHTML=body;
    $("spaceSide").scrollTop=0;
    if ($("spaceRoute")) $("spaceRoute").onchange = e => {if(e.target.value) navigate(e.target.value);};
  }

  function navigate(id, remember=true) {
    if (!catalog.has(id)) return;
    if (remember && scene!==id) previous.push(scene);
    scene=id;
    const {nodes,links}=graph(id);
    view.setScene(nodes,links,id);
    const ancestors=[];
    for (let cur=get(id); cur; cur=get(cur.parent)) ancestors.unshift(cur.id);
    if (!ancestors.includes(root)) ancestors.unshift(root);
    const back = previous.length ? '<button id="spaceBack" aria-label="返回上一视图">←</button>' : "";
    $("spacePath").innerHTML=back+ancestors.map((a,i) => i===ancestors.length-1 ? `<strong>${esc(a===root ? "领域总览" : get(a).title)}</strong>` : button(a,a===root ? "领域总览" : get(a).title)).join('<span>›</span>');
    if ($("spaceBack")) $("spaceBack").onclick=() => navigate(previous.pop(),false);
    $("spaceAll").textContent=id===all ? "回到分层浏览" : "展开全库";
    $("spaceStats").textContent=(id===all ? db.families.length+" 个公式组 · " : "")+nodes.length+" 个可见节点";
    const labels={branch:"归属",prior:"先修 → 后续",use:"输入 → 推导步骤 → 目标"};
    $("spaceLegend").innerHTML=[...new Set(links.map(l=>l.type))].map(t=>`<span class="space-key ${t}">${labels[t]}</span>`).join("");
    side(id);
    closeSearch();
  }

  const query = $("spaceQuery"), resultsBox = $("spaceMatches");
  let matches=[], page=0;
  const pageSize=7;
  function closeSearch() { resultsBox.hidden=true; }
  function searchSpace() {
    const q=query.value.trim().toLowerCase();
    if (!q) {closeSearch();return;}
    const titleHits=[], textHits=[];
    for (const n of catalog.values()) {
      if ([root,all].includes(n.id)) continue;
      if (n.title.toLowerCase().includes(q)) titleHits.push(n);
      else if (n.type==="family" && familyText(n.source).includes(q)) textHits.push(n);
    }
    matches=titleHits.concat(textHits); page=0; renderMatches();
  }
  function renderMatches() {
    resultsBox.hidden=false;
    resultsBox.innerHTML=matches.length ? matches.slice(page*pageSize,(page+1)*pageSize).map(n =>
      `<button class="space-result" data-space-id="${esc(n.id)}"><small>${types[n.type]}</small> ${esc(n.title)}</button>`).join("")+
      `<div class="space-pager"><button id="spacePrev" ${page===0 ? "disabled" : ""}>上一页</button><small>${page+1}/${Math.ceil(matches.length/pageSize)} · ${matches.length} 项</small><button id="spaceNext" ${(page+1)*pageSize>=matches.length ? "disabled" : ""}>下一页</button></div>` :
      '<p>没有匹配节点，试试论文标题、变量或 DOI。</p>';
    if ($("spacePrev")) $("spacePrev").onclick=()=>{page--;renderMatches();};
    if ($("spaceNext")) $("spaceNext").onclick=()=>{page++;renderMatches();};
  }
  document.addEventListener("keydown", e => {
    if (tab==="space" && e.key==="/" && !e.metaKey && !e.ctrlKey && !e.altKey &&
        !e.target.closest("input,textarea,select,[contenteditable=true]")) {
      e.preventDefault();
      query.focus();
      query.select();
    }
  });
  query.oninput=searchSpace;
  query.onfocus=searchSpace;
  query.onkeydown=e=>{
    if(e.isComposing) return;
    if(e.key==="Escape") closeSearch();
    if(!resultsBox.hidden && matches.length && e.key==="Enter") navigate(matches[page*pageSize].id);
    if(e.key==="ArrowDown" && !resultsBox.hidden) {e.preventDefault();resultsBox.querySelector("button")?.focus();}
  };
  document.addEventListener("click",e=>{
    if (!e.target.closest(".space-search")) closeSearch();
    const b=e.target.closest("button"); if(!b) return;
    if(b.dataset.start !== undefined) side(scene,Number(b.dataset.start));
    if(b.dataset.spaceId) navigate(b.dataset.spaceId);
    if(b.dataset.camera==="home") view.reset();
    if(b.dataset.camera==="plus") view.scale(1.25);
    if(b.dataset.camera==="minus") view.scale(.8);
    if(b.dataset.tab==="space") view.invalidate();
  });
  $("spaceAll").onclick=()=>navigate(scene===all ? root : all);
  tabs("space");
  navigate(root,false);
})();
