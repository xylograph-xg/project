'use strict';
const $ = id => document.getElementById(id);
const passwordless = document.querySelector('[name="paper-passwordless"]').content === 'true';
let token = new URLSearchParams(location.hash.slice(1)).get('access') || sessionStorage.getItem('paperAccessToken') || '';
if (location.hash) history.replaceState(null, '', location.pathname + location.search);
const limit = 50;
let offset = 0, requestNumber = 0, editing;
function message(text) { $('status').textContent = text; }
async function request(path, body) {
  const write = body !== undefined;
  const headers = token && !passwordless ? {'X-Paper-Token': token} : {};
  const options = {headers, method: write ? 'POST' : 'GET'};
  if (write) {
    options.body = body instanceof Blob ? body : JSON.stringify(body);
    headers['Content-Type'] = body instanceof Blob ? 'application/pdf' : 'application/json';
  }
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetch(path, options);
      const data = await response.json();
      if (!response.ok) throw Object.assign(new Error(data.error || '请求失败'), {status: response.status});
      return data;
    } catch (error) {
      const retry = !error.status || [502,503,504].includes(error.status);
      if (write && !error.status) throw new Error('未收到完整回执，请先刷新核对结果。');
      if (write || !retry || attempt >= 2) throw error;
      await new Promise(resolve => setTimeout(resolve, (attempt + 1) * 350));
    }
  }
}
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}
function action(label, callback) {
  const button = element('button', label);
  button.onclick = async () => {
    button.disabled = true;
    try { await callback(); }
    catch (error) { message(error.message); }
    finally { button.disabled = false; }
  };
  return button;
}
function article(paper) {
  const node = document.createElement('article');
  const info = [paper.metadata.year, paper.metadata.venue, paper.metadata.doi,
                paper.manual_selected ? '手选' : '', paper.is_read ? '已读' : '未读'].filter(Boolean);
  node.append(element('h2', paper.title), element('small', info.join(' · ')));
  if (paper.metadata.abstract) {
    const details = document.createElement('details');
    details.append(element('summary','摘要'), element('p',paper.metadata.abstract));
    node.append(details);
  }
  if (paper.note) node.append(element('p',paper.note));
  const controls = document.createElement('div');
  controls.className = 'actions';
  if (paper.has_original) {
    const link = element('a', '阅读原文');
    link.href = '/asset?' + new URLSearchParams({id:paper.id});
    link.target = '_blank'; link.rel = 'noopener';
    controls.append(link);
  }
  controls.append(action(paper.is_read ? '设为未读' : '标记已读', async () => {
    await request('/api/reading', {id:paper.id, is_read:!paper.is_read});
    await refresh();
  }), action('编辑备注', async () => {
    editing = await request('/api/reading?' + new URLSearchParams({id:paper.id}));
    $('note').value = editing.note; $('noteStatus').textContent = '';
    $('noteTitle').textContent = paper.title; $('editor').showModal();
  }));
  node.append(controls);
  return node;
}
async function refresh() {
  const number = ++requestNumber;
  const params = new URLSearchParams({tab:$('tab').value,q:$('query').value,offset,limit});
  const data = await request('/api/state?' + params);
  if (number !== requestNumber) return;
  if (offset && offset >= data.total) {
    offset = Math.max(0, Math.floor((data.total - 1) / limit) * limit);
    return refresh();
  }
  $('papers').replaceChildren(...data.papers.map(article));
  $('count').textContent = data.total ? (offset + 1) + '–' + (offset + data.papers.length) + ' / ' + data.total : '暂无文献';
  $('prev').disabled = !offset; $('next').disabled = offset + limit >= data.total;
}
function load() { refresh().catch(error => message(error.message)); }
$('filters').onsubmit = event => { event.preventDefault(); offset = 0; load(); };
$('tab').onchange = () => { offset = 0; load(); };
$('prev').onclick = () => { offset -= limit; load(); };
$('next').onclick = () => { offset += limit; load(); };
$('close').onclick = () => $('editor').close();
$('save').onclick = async () => {
  $('save').disabled = true;
  try {
    await request('/api/reading', {id:editing.paper_id, note:$('note').value, note_version:editing.note_version});
    $('editor').close(); load();
  } catch (error) { $('noteStatus').textContent = error.message; }
  finally { $('save').disabled = false; }
};
$('files').onchange = async () => {
  const files = Array.from($('files').files);
  $('files').disabled = true;
  const results = [];
  try {
    for (const file of files) {
      message('正在导入 ' + file.name);
      try {
        const row = await request('/api/import-selected', file);
        results.push(file.name + ' · ' + (row.detail || '已入库'));
      } catch (error) { results.push(file.name + ' · ' + error.message); }
    }
    await refresh();
  } catch (error) { results.push(error.message); }
  finally { $('files').disabled = false; $('files').value = ''; message(results.join('；')); }
};
async function login() {
  try {
    await request('/api/session', {});
    if (!passwordless) sessionStorage.setItem('paperAccessToken', token);
    $('token').value = ''; $('login').hidden = true; $('library').hidden = false;
    message(''); await refresh();
  } catch (error) {
    if (!passwordless && error.status === 403) {
      sessionStorage.removeItem('paperAccessToken'); $('login').hidden = false; $('library').hidden = true;
    }
    message(error.message);
  }
}
$('login').onsubmit = event => { event.preventDefault(); token = $('token').value.trim(); login(); };
if (passwordless || token) login(); else $('login').hidden = false;
