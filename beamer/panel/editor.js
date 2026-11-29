import '/panel.js';

const $ = id => document.getElementById(id);
const unit = 72 / 25.4, density = 2.5;
const canvas = document.querySelector('canvas'), context = canvas.getContext('2d');
const viewport = document.querySelector('visual-viewport');
let state, page = 0, view = 'presentation', selected, photo, generation = 0, busy = false;
let regions = {}, titles = {}, copies = {}, formats = {};
const current = () => state.pages[view][page];
const frame = () => current().regions[0]?.key.split('.').slice(0, -2).join('.');
const initial = key => state.values.regions[key] ?? [0, 0, 1];
const value = key => key in regions ? regions[key] ?? [0, 0, 1] : initial(key);
const dirty = () => Object.keys(regions).length + Object.keys(titles).length + Object.keys(copies).length + Object.keys(formats).length > 0;
function changed() {
  $('save').disabled = busy || !dirty();
  $('status').textContent = dirty() ? '有待保存的调整。保存后查看实际排版。' : '点选或拖动页面中的区域。';
}
// Zero inherits the original TeX style for that property.
const inherited = [0, 0, 0];
function fontControls(id, prefix) {
  const group = $(id);
  group.append($('fontControls').content.cloneNode(true));
  const size = group.querySelector('[data-size]');
  const weight = group.querySelector('[data-weight]');
  const shape = group.querySelector('[data-shape]');
  let key;
  function render() {
    const [pt, w, s] = (key in formats ? formats[key] : state.values.formats[key]) ?? inherited;
    size.value = pt || '';
    weight.value = w;
    shape.value = s;
  }
  function record(style) {
    const saved = state.values.formats[key] ?? inherited;
    if (style.every((value, index) => value === saved[index])) delete formats[key];
    else formats[key] = style.some(Boolean) ? style : null;
    render();
    changed();
  }
  group.onchange = () => {
    if (!size.reportValidity()) { render(); return; }
    record([Number(size.value), Number(weight.value), Number(shape.value)]);
  };
  group.querySelector('[data-clear]').onclick = () => record(inherited);
  return target => {
    group.disabled = !target;
    key = prefix + '.' + target;
    render();
  };
}
const showTitleFormat = fontControls('titleFormat', 'title');
const showCopyFormat = fontControls('copyFormat', 'copy');

function bounds(r, adjustment) {
  const [x, y, scale] = adjustment;
  return [r.x + x, r.y + y, r.w * scale, r.h * scale];
}
function paint() {
  if (!photo) return;
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.drawImage(photo, 0, 0, canvas.width, canvas.height);
  const sx = canvas.width / current().width, sy = canvas.height / current().height;
  const changedRegions = current().regions.filter(r => r.key in regions);
  context.setTransform(sx, 0, 0, sy, 0, 0);
  context.fillStyle = 'white';
  for (const r of changedRegions) context.fillRect(...bounds(r, initial(r.key)));
  for (const r of changedRegions) {
    const [x, y, w, h] = bounds(r, initial(r.key));
    context.drawImage(photo, x*sx, y*sy, w*sx, h*sy, ...bounds(r, value(r.key)));
  }
  for (const [i, r] of current().regions.entries()) {
    const [x,y,w,h] = bounds(r, value(r.key));
    const box = $('overlay').children[i];
    Object.assign(box.style, {left:x*density+'px',top:y*density+'px',width:w*density+'px',height:h*density+'px'});
    box.classList.toggle('active', selected === r.key);
  }
}
function select(key) {
  selected = key;
  const r = state.pages.presentation[page].regions.find(item => item.key === key);
  $('copyEditor').hidden = !r?.editable;
  showCopyFormat(r?.editable ? key : null);
  if (r?.editable) $('copy').value = key in copies ? copies[key] ?? '' : state.values.copies[key] ?? r.text;
  $('region').value = key || '';
  if (key) {
    const [x,y,z] = value(key);
    $('x').value = (x/unit).toFixed(2); $('y').value = (y/unit).toFixed(2);
    $('scale').value = +(z*100).toFixed(2);
  }
  paint();
}
function updateRegion(key, v) {
  if (v === null && !(key in state.values.regions) || JSON.stringify(v) === JSON.stringify(initial(key))) delete regions[key];
  else regions[key] = v;
  select(key);
  changed();
}
function showPages() {
  $('pages').replaceChildren(...state.pages.main.map((p, i) => {
    const button = document.createElement('button'), n = document.createElement('small');
    n.textContent = String(i+1).padStart(2,'0');
    button.append(n, p.regions.length ? p.title : i === 0 ? '封面' : '结束页 '+(i-state.pages.main.length+4));
    button.setAttribute('aria-current', i === page);
    button.onclick = () => { if (!busy) show(i); };
    return button;
  }));
}
function show(i) {
  page=i; view=$('view').value; photo=null; const serial=++generation, p=current();
  const width=Math.round(p.width*density), height=Math.round(p.height*density);
  viewport.setAttribute('width',width); viewport.setAttribute('height',height);
  Object.assign($('sheet').style,{width:width+'px',height:height+'px'});
  canvas.width=width; canvas.height=height;
  $('fields').disabled=busy || !p.regions.length;
  $('title').disabled=!frame() || /^frame-\d+$/.test(frame());
  $('original').disabled=$('title').disabled;
  showTitleFormat($('title').disabled ? null : frame());
  $('title').value=frame() in titles ? titles[frame()] ?? '' : state.values.titles[frame()] ?? state.pages.presentation[i].title;
  $('title').placeholder='使用源码中的原标题';
  $('number').textContent='第 '+(i+1)+' 页'; $('pdf').href='/'+view+'.pdf';
  $('region').replaceChildren(...p.regions.map((r,j)=>new Option((j+1)+' · '+r.label,r.key)));
  $('overlay').replaceChildren(...p.regions.map(r=>{
    const b=document.createElement('button'); b.className='box'; b.title=r.label;
    b.setAttribute('aria-label',r.label);
    b.onfocus=()=>select(r.key);
    b.onpointerdown=e=>{
      if (busy || !photo) return;
      select(r.key); const [x,y,z]=value(r.key), startX=e.clientX,startY=e.clientY;
      const ratio=p.width/canvas.getBoundingClientRect().width;
      b.setPointerCapture(e.pointerId);
      b.onpointermove=move=>updateRegion(r.key,[x+(move.clientX-startX)*ratio,y+(move.clientY-startY)*ratio,z]);
      b.onlostpointercapture=()=>{b.onpointermove=null;};
    };
    return b;
  }));
  select(p.regions.some(r=>r.key===selected)?selected:p.regions[0]?.key);
  showPages(); changed();
  if (!p.regions.length) $('status').textContent='此页使用封面或结束页模板。';
  const img=new Image();
  img.onload=()=>{if(serial===generation){photo=img;paint();}};
  img.onerror=()=>{if(serial===generation) $('status').textContent='页面预览读取失败，请刷新。';};
  img.src='/image/'+view+'/'+i+'?v='+encodeURIComponent(state.revision);
}
$('view').onchange=()=>show(page);
$('region').onchange=()=>select($('region').value);
for (const id of ['x','y','scale']) $(id).onchange=()=>{
  const v=[$('x').valueAsNumber*unit,$('y').valueAsNumber*unit,$('scale').valueAsNumber/100];
  if(v.every(Number.isFinite) && v[2]>=.1 && v[2]<=4) updateRegion(selected,v);
  else select(selected);
};
$('reset').onclick=()=>updateRegion(selected,null);
$('title').oninput=()=>{
  const key=frame(), text=$('title').value.trim();
  if(text===state.pages.presentation[page].title) delete titles[key];
  else titles[key]=text || null;
  changed();
};
$('original').onclick=()=>{titles[frame()]=null;$('title').value='';changed();};
$('copy').oninput=()=>{
  const text=$('copy').value.trim();
  const r=state.pages.presentation[page].regions.find(r=>r.key===selected);
  if(text===(state.values.copies[selected] ?? r.text)) delete copies[selected];
  else copies[selected]=text || null;
  changed();
};
$('originalCopy').onclick=()=>{copies[selected]=null;$('copy').value='';changed();};
window.addEventListener('beforeunload',e=>{if(dirty()){e.preventDefault();e.returnValue='';}});
$('save').onclick=async()=>{
  busy=true; $('save').disabled=true; $('fields').disabled=true; $('view').disabled=true;
  $('status').textContent='正在用 XeLaTeX 编译两份 PDF…';
  try {
    const r=await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({revision:state.revision,regions,titles,copies,formats})});
    if(!r.ok) throw new Error(await r.text());
    state=await r.json(); regions={};titles={};copies={};formats={};busy=false;show(page);
    $('status').textContent='已保存，预览来自新编译的 PDF。';
  } catch(error) {$('status').textContent=error.message;}
  finally {busy=false;$('view').disabled=false;$('fields').disabled=!current().regions.length;$('save').disabled=!dirty();}
};
try {
  const response=await fetch('/state');
  if(!response.ok) throw new Error(await response.text());
  state=await response.json();
  if (!state.values.formats) throw new Error('请关闭旧面板的终端窗口，再双击微调面板打开新版。');
  show(Math.max(0, state.pages.main.findIndex(p=>p.regions.length)));
} catch(error) {$('status').textContent=error.message;}
