// 阅读顺序：底部 form.onsubmit 发起检索 → renderGallery 生成缩略图 → selectMatch 切换主图。
// result 是 /search 返回的整批结果，photo 只表示打开详情时的记录。上传文件不会写入搜索历史。

const el = id => document.getElementById(id);
const form = el('search-form');
const file = el('file');
const query = el('query');
const format = value => value.toLocaleString('en-US');
let currentRequest, result, upload, sourceId, photo, previewUrl;
let mode = 't2i', tab = 'all';
const fields = ['topic','section','year'];

async function refresh() {
  try {
    const response = await fetch('/status');
    if (!response.ok) throw Error();
    const s = await response.json();
    el('count').textContent = format(s.total);
    el('status').title = '可检索图片 '+format(s.images)+' 张，文本 '+format(s.texts)+' 条';
    if (s.images !== s.total || s.texts !== s.total) {
      el('count').textContent = format(s.total)+'（图片 '+format(s.images)+' · 文本 '+format(s.texts)+'）';
    }
  } catch {
    el('count').textContent = '—';
    el('status').title = '无法读取索引，请检查本地服务';
  }
}

// 每次检索只能有一个有效响应。切换条件时让旧请求失效，同时禁用旧数据的导出和操作。
// 保留上张照片作为暗色背景，文字、分数、缩略图都清空，避免把旧结果当成新匹配。
function clearResults() {
  currentRequest?.abort();
  result = null;
  el('stage').classList.add('idle');
  el('cards').replaceChildren();
  el('feature').hidden = el('enlarge').hidden = el('cards').hidden = true;
  el('save').disabled = true;
  el('distribution').hidden = true;
  el('index-status').append(el('status'));
  el('notice').textContent = '';
  el('empty').textContent = mode === 't2i' ? '输入英文描述，查找新闻图片' :
    mode === 'joint' ? '选择图片并输入英文描述' : '选择图片后点击检索';
  el('empty').hidden = false;
  el('go').disabled = false;
}
function showError(message) {
  el('notice').className = 'error';
  el('notice').textContent = message;
}
function setLink(link, item) {
  link.href = item.url;
  link.textContent = item.headline || '查看新闻原文';
}

// 以图搜文可能匹配到尚未下载图片的文本。没有图片时仍能阅读图注和打开原文。
function openPhoto(r) {
  photo = r;
  el('full').hidden = !r.image;
  el('viewer').querySelector('.detail-actions').hidden = !r.image;
  if (r.image) el('full').src = r.image;
  else el('full').removeAttribute('src');
  el('full').alt = r.headline;
  el('caption').textContent = r.caption;
  el('record').textContent = 'CSV 第 '+r.id+' 行 · '+r.section+' · '+r.year+' · 相似度 '+r.score.toFixed(4);
  setLink(el('photo-title'),r);
  el('viewer').showModal();
}
el('close').onclick = () => el('viewer').close();

// 后端已按分数排序。selected 是当前列表的下标，从 0 开始，与数据库中的 r.id 不同。
let selected = 0;
const twoDigits = n => String(n).padStart(2,'0');
function thumbnail(r, i) {
  const button = document.createElement('button');
  button.className = 'thumb';
  const score = r.score.toFixed(4);
  button.title = '第 '+(i+1)+' 名 · '+r.headline+' · 相似度 '+score;
  button.setAttribute('aria-label',button.title);
  const label = document.createElement('span');
  label.className = 'thumb-text';
  label.textContent = r.headline || r.caption;
  if (r.image) {
    const img = new Image();
    img.alt = '';
    img.onerror = () => img.replaceWith(label);
    img.src = r.image;
    button.append(img);
  } else button.append(label);
  const value = document.createElement('span');
  value.className = 'thumb-score';
  value.textContent = score;
  button.append(value);
  button.onclick = () => selectMatch(i);
  return button;
}

// 切换图片只更新当前展示项，整批分数、图表与 CSV 不变，不需要再次运行模型。
function selectMatch(index) {
  const rows = result.matches;
  selected = (index + rows.length) % rows.length;
  const r = rows[selected];
  const strip = el('cards');
  const active = strip.children[selected];
  for (const item of strip.children) item.setAttribute('aria-current',String(item === active));
  // 只横向移动缩略图带，避免滚动整页使搜索框跳出视口。
  const gap = parseFloat(getComputedStyle(strip).paddingLeft);
  const box = active.getBoundingClientRect();
  if (selected === 0) strip.scrollLeft = 0;
  else if (box.left < gap) strip.scrollLeft += box.left - gap;
  else if (box.right > strip.clientWidth - gap) strip.scrollLeft += box.right - strip.clientWidth + gap;

  el('backdrop').hidden = el('enlarge').hidden = el('similar').hidden = !r.image;
  if (r.image) el('backdrop').src = r.image;
  el('position').textContent = twoDigits(selected+1)+' / '+twoDigits(rows.length);
  el('category').textContent = [r.section,r.year].filter(Boolean).join('　/　');
  el('score').textContent = r.score.toFixed(4);
  el('score').title = '余弦相似度 · CSV 第 '+r.id+' 行';
  setLink(el('headline'),r);
  el('description').textContent = r.caption;
  el('description').hidden = !r.caption;
  el('feature').classList.toggle('text-result',mode === 'i2t');
  el('prev').disabled = el('next').disabled = rows.length === 1;
}
el('backdrop').onerror = () => {
  el('backdrop').hidden = el('enlarge').hidden = true;
};
el('prev').onclick = () => selectMatch(selected-1);
el('next').onclick = () => selectMatch(selected+1);
el('more').onclick = el('enlarge').onclick = () => openPhoto(result.matches[selected]);
el('similar').onclick = () => usePhoto(result.matches[selected],'i2i');
document.addEventListener('keydown', event => {
  // 输入框、权重滑块、下拉列表要保留浏览器原生的左右键操作。
  if (!result || el('viewer').open || event.target.matches('input,select,textarea') ||
      event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
  event.preventDefault();
  selectMatch(selected + (event.key === 'ArrowRight' ? 1 : -1));
  if (event.target.closest('.thumb')) el('cards').children[selected].focus({preventScroll:true});
});

function renderGallery(matches) {
  if (!matches.length) throw Error('没有匹配结果，请放宽筛选条件');
  el('stage').classList.remove('idle');
  el('empty').hidden = true;
  el('feature').hidden = el('cards').hidden = false;
  el('save').disabled = false;
  // 索引状态与搜索结果来自不同接口。复用同一个节点，避免两处计数更新不同步。
  document.querySelector('.stats').prepend(el('status'));
  el('cards').replaceChildren(...matches.map(thumbnail));
  el('elapsed').textContent = (result.stats.total_ms / 1000).toFixed(2)+' s';
  selectMatch(0);
}

// 缩略图按组展示峰值，展开后保留完整的 Matplotlib 图表。
function drawChart(data) {
  const chart = el('distribution');
  chart.hidden = false;
  el('plot').src = 'data:image/png;base64,' + data.plot;
  el('summary').textContent = format(data.count)+' 个候选 · 按 CSV 行号排列，圆点标记最高分';
  chart.querySelector('.overview').hidden = chart.querySelector('.axis').hidden = !data.overview;
  chart.querySelector('summary small').hidden = !data.overview;
  if (!data.overview) {
    chart.open = true;
    return;
  }
  const {peaks,first,last} = data.overview;
  const canvas = el('spark');
  const ctx = canvas.getContext('2d');
  // 这里只画每组的最高分。下方“完整柱状图”使用服务端发回的逐条分数图。
  const step = canvas.width/peaks.length;
  const high = Math.max(...peaks);
  const low = Math.min(0,...peaks);
  const scale = (canvas.height-16)/(Math.max(high,0)-low || 1);
  const baseline = canvas.height-8+low*scale;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const best = peaks.indexOf(high);
  peaks.forEach((value,i) => {
    const x = step*(i+.5);
    const width = Math.min(44,step*.7);
    ctx.fillStyle = i === best ? '#d5fa8a' : '#829d76';
    ctx.fillRect(x-width/2,baseline,width,-value*scale);
    if (i === best) {
      ctx.beginPath();
      ctx.arc(x,baseline-value*scale,6,0,2*Math.PI);
      ctx.fill();
    }
  });
  el('first').textContent = format(first);
  el('last').textContent = first === last ? '' : format(last);
}
// t2i 从文字找图片，i2t 从图片找文字，i2i 从图片找图片，joint 同时使用图和文。
// 同时禁用和隐藏本模式不需要的输入框，防止浏览器校验不可见的必填项。
function switchMode(next) {
  mode = next;
  closePanels();
  clearResults();
  const needsImage = next !== 't2i';
  const needsText = next === 't2i' || next === 'joint';
  document.querySelectorAll('[data-mode]').forEach(b =>
    b.setAttribute('aria-pressed', b.dataset.mode === mode));
  file.disabled = el('upload').hidden = el('hint').hidden = !needsImage;
  query.disabled = query.hidden = !needsText;
  form.classList.toggle('upload', needsImage);
  form.classList.toggle('joint', next === 'joint');
  el('mix').hidden = next !== 'joint';
  if (needsText) query.focus({preventScroll:true});
}
document.querySelectorAll('[data-mode]').forEach(b => {
  b.onclick = () => { if (b.dataset.mode !== mode) switchMode(b.dataset.mode); };
});
query.oninput = clearResults;
function preview(src, label) {
  // 本地文件用临时 URL 做预览，换图时释放旧地址。图库图片直接使用 /images/行号。
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = upload ? src : null;
  el('filename').textContent = label;
  el('preview').hidden = !src;
  if (src) el('preview').src = src;
  else el('preview').removeAttribute('src');
}
function selectFile(f) {
  if (!f) return;
  if (mode === 't2i') switchMode('i2t');
  clearResults();
  upload = null;
  sourceId = null;
  if (f.size > 8388608 || !['image/png','image/jpeg','image/webp'].includes(f.type)) {
    preview(null,'选择一张图片');
    return showError('请选择不超过 8 MB 的 JPG、PNG 或 WebP 图片');
  }
  upload = f;
  preview(URL.createObjectURL(f), f.name);
}
file.onchange = () => { selectFile(file.files[0]); file.value = ''; };
document.addEventListener('paste', event => {
  const image = [...event.clipboardData.files].find(f => f.type.startsWith('image/'));
  if (image) { event.preventDefault(); selectFile(image); }
});
document.addEventListener('dragover', event => {
  if (!event.dataTransfer.types.includes('Files')) return;
  event.preventDefault();
  form.classList.add('dragging');
});
document.addEventListener('dragleave', event => {
  if (!event.relatedTarget) form.classList.remove('dragging');
});
document.addEventListener('drop', event => {
  event.preventDefault();
  form.classList.remove('dragging');
  selectFile(event.dataTransfer.files[0]);
});
// 复用图库特征时只发送行号，服务器从索引读取向量，省去上传和重新编码。
function usePhoto(r, next) {
  el('viewer').close();
  switchMode(next);
  upload = null;
  sourceId = r.id;
  preview(r.image,'图库第 '+r.id+' 行');
  form.scrollIntoView({block:'center'});
  if (next === 'i2i') form.requestSubmit();
  else query.select();
}
el('use-image').onclick = () => usePhoto(photo,'i2i');
el('use-joint').onclick = () => usePhoto(photo,'joint');
el('weight').oninput = () => {
  const n = Number(el('weight').value);
  el('weight-label').textContent = '图片 '+n+'% · 文字 '+(100-n)+'%';
  clearResults();
};

// 历史、推荐共用展开逻辑。导出按钮没有关联面板，单独处理。
const toggles = document.querySelectorAll('.tools [aria-controls]');
function closePanels() {
  toggles.forEach(b => {
    b.setAttribute('aria-expanded',false);
    el(b.getAttribute('aria-controls')).hidden = true;
  });
}
toggles.forEach(b => b.onclick = () => {
  const panel = el(b.getAttribute('aria-controls'));
  const open = panel.hidden;
  closePanels();
  panel.hidden = !open;
  b.setAttribute('aria-expanded',open);
});
const topics = {arts_culture:'艺术文化',health_science:'健康科学',society_economy:'社会经济',
  technology_transport:'科技交通',food:'美食',homes_lifestyle:'家居生活',sports:'体育',travel:'旅行'};
async function loadFilters() {
  const response = await fetch('/filters');
  if (!response.ok) throw Error('无法加载筛选项');
  const options = await response.json();
  fields.forEach(key => {
    for (const value of options[key]) {
      el(key).add(new Option(topics[value] || value,value));
    }
  });
}
// 用户可以连续修改多项条件，最后统一提交，避免每次选择都触发编码。
function updateFilters() {
  fields.forEach(f => el(f).classList.toggle('active',Boolean(el(f).value)));
  el('filter-actions').hidden = false;
  clearResults();
}
fields.forEach(f => el(f).onchange = updateFilters);
el('reset').onclick = () => {
  fields.forEach(f => el(f).value = '');
  updateFilters();
  if ((mode === 't2i' || upload || sourceId) && form.checkValidity()) form.requestSubmit();
};
el('apply').onclick = () => { closePanels(); form.requestSubmit(); };

// 历史只记录手动提交的文字查询，不保存上传图片或图片路径。
const historyKey = 'findly.recent.v1';
let recent = [];
try {
  const stored = JSON.parse(localStorage.getItem(historyKey) || '[]');
  if (Array.isArray(stored)) recent = stored.filter(v => typeof v === 'string').slice(0,8);
} catch { /* 禁用存储时仍可在本次打开期间使用历史记录。 */ }
function searchWords(value) {
  closePanels();
  switchMode('t2i');
  query.value = value;
  form.requestSubmit();
}
function renderHistory() {
  const list = el('history-items');
  list.replaceChildren();
  if (!recent.length) list.textContent = '暂无文字搜索记录';
  el('clear-history').hidden = !recent.length;
  recent.forEach(value => {
    const button = document.createElement('button');
    button.textContent = value;
    button.onclick = () => searchWords(value);
    list.append(button);
  });
}
function saveHistory(values) {
  recent = values.slice(0,8);
  try { localStorage.setItem(historyKey,JSON.stringify(recent)); } catch { /* 内存中保留 */ }
  renderHistory();
}
el('clear-history').onclick = () => saveHistory([]);
document.querySelectorAll('#examples-panel button').forEach(b => b.onclick = () => searchWords(b.textContent));

// 完整图来自 Matplotlib。辅助图表按当前结果即时绘制，切换无需再次推理。
function drawBars(labels, values, kind) {
  const canvas = el('secondary');
  const ctx = canvas.getContext('2d');
  const width = canvas.width, height = canvas.height;
  const bottom = height-72, top = 48, left = 98;
  const cell = (width-left-22)/labels.length;
  const barWidth = Math.min(170,cell*.72);
  const low = Math.min(0,...values);
  const high = Math.max(0,...values);
  // 画布坐标向下递增。用 y(0) 作基线，负相似度的柱子就会朝下。
  const y = n => top+(high-n)*(bottom-top)/(high-low || 1);
  const decimals = kind === 'top' ? 4 : kind === 'hist' ? 0 : 2;
  ctx.fillStyle = 'white';
  ctx.fillRect(0,0,width,height);
  ctx.font = '20px Arial, sans-serif';
  ctx.textAlign = 'right';
  for (let i=0; i<=4; i++) {
    const n = low+(high-low)*i/4;
    ctx.fillStyle = '#e5eaf6';
    ctx.fillRect(left,y(n),width-left-22,2);
    ctx.fillStyle = '#61708b';
    ctx.fillText(n.toFixed(kind==='hist' ? 1 : 2),left-9,y(n)+6,88);
  }
  ctx.textAlign = 'center';
  values.forEach((v,i) => {
    const x = left + (i+.5)*cell;
    ctx.fillStyle = i === values.indexOf(Math.max(...values)) ? '#3257e7' : '#97b6fc';
    ctx.fillRect(x-barWidth/2,y(0),barWidth,y(v)-y(0));
    ctx.fillStyle = '#18213c';
    ctx.fillText(v.toFixed(decimals), x, y(v)+(v<0 ? 24 : -10),cell*.94);
    ctx.fillStyle = '#61708b';
    ctx.fillText(labels[i],x,bottom+48,cell*.94);
  });
}
function processSteps(stats) {
  const steps = el('steps');
  steps.replaceChildren();
  const input = stats.inputs.map(i => i.name+' ['+i.shape.join(', ')+']').join(' + ');
  const fusion = stats.weight === null ? '单位化特征' : '图片权重 '+Math.round(stats.weight*100)+'%，融合后单位化';
  const target = stats.target === 'image' ? '图片' : '文本';
  const info = [
    ['01　输入',input,stats.inputs.map(i => i.name==='图片' ? 'ViT · CLS' : i.name==='文本' ? 'BPE · EOT' : '复用已有特征').join(' + ')],
    ['02　'+fusion,'输出 ['+stats.shape.join(', ')+'] · L2 范数 '+stats.norm.toFixed(6),'前 8 维　'+stats.sample.map(x=>x.toFixed(4)).join(', ')],
    ['03　余弦相似度',format(result.count)+' 个'+target+'候选 · 取前 '+result.matches.length+' 条','最高分 '+result.matches[0].score.toFixed(4)+' · CSV 第 '+result.matches[0].id+' 行']
  ];
  for (const row of info) {
    const box = document.createElement('div');
    ['b','span','code'].forEach((tag,i) => {
      const node = document.createElement(tag);
      node.textContent = row[i];
      box.append(node);
    });
    steps.append(box);
  }
}
function selectTab(next) {
  if (!result) return;
  tab = next;
  const {matches,histogram,stats,count} = result;
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-selected',b.dataset.tab===tab));
  el('plot').hidden = tab !== 'all';
  el('secondary').hidden = tab === 'all' || tab === 'steps';
  el('steps').hidden = tab !== 'steps';
  el('save-plot').hidden = tab === 'steps';
  let note = format(count)+' 个候选 · 按 CSV 行号排列，圆点标记最高分';
  if (tab === 'top') {
    drawBars(matches.map((r,i)=>'#'+(i+1)+' · '+r.id), matches.map(r=>r.score),tab);
    note = '横轴为排名与 CSV 行号，纵轴为余弦相似度';
  } else if (tab === 'hist') {
    const labels = histogram.counts.map((_,i)=>((histogram.edges[i]+histogram.edges[i+1])/2).toFixed(3));
    drawBars(labels,histogram.counts,tab);
    note = '横轴为分数区间中点，纵轴为候选数，共 '+format(count)+' 条';
  } else if (tab === 'time') {
    drawBars(Object.keys(stats.timings),Object.values(stats.timings),tab);
    note = '服务端处理 '+stats.total_ms.toFixed(1)+' ms · 含排队与绘图，不含网络传输';
  } else if (tab === 'steps') {
    processSteps(stats);
    note = '使用 OpenCLIP ViT-B-32 的共享特征空间，分数相同时优先返回行号较小的记录。';
  }
  el('summary').textContent = note;
}
document.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => selectTab(b.dataset.tab));

function download(url,name) {
  const link = document.createElement('a');
  link.href=url;
  link.download=name;
  link.click();
}
el('save-plot').onclick = () => {
  const url = tab==='all' ? el('plot').src : el('secondary').toDataURL('image/png');
  download(url,'Findly-'+tab+'.png');
};
el('save').onclick = () => {
  // 将标题和图注作为普通文本导出，避免电子表格把新闻原文识别成公式。
  const quote = value => {
    let s = String(value);
    if (typeof value==='string' && /^\s*[=+@-]/.test(s)) s = "'"+s;
    return '"'+s.replaceAll('"','""')+'"';
  };
  const rows = [['排名','CSV 行号','余弦相似度','标题','图注','主题','栏目','年份','原文链接']];
  result.matches.forEach((r,i)=>rows.push([i+1,r.id,r.score,r.headline,r.caption,r.topic,r.section,r.year,r.url]));
  const csv = rows.map(row=>row.map(quote).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob(['\ufeff',csv],{type:'text/csv;charset=utf-8'}));
  download(url,'Findly-'+mode+'.csv');
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};

let initial = true;
form.onsubmit = async event => {
  event.preventDefault();
  // 首页自动检索一次以展示真实示例，只有用户主动提交的文字才写入历史。
  const automatic = initial;
  initial = false;
  clearResults();
  closePanels();
  const words = query.value.trim();
  if (!query.disabled && !words) return showError('请输入搜索文字');
  if (!file.disabled && !upload && !sourceId) return showError('请先选择一张图片');
  // 手动组装表单，以便选择、粘贴、拖入和使用库中图片走相同的请求流程。
  const body = new FormData();
  body.set('mode',mode);
  body.set('k',el('limit').value);
  fields.forEach(f=>body.set(f,el(f).value));
  if (!query.disabled) body.set('text',words);
  if (!file.disabled) {
    if (sourceId) body.set('source_id',sourceId);
    else body.set('image',upload);
  }
  if (mode==='joint') body.set('weight',Number(el('weight').value)/100);
  currentRequest = new AbortController();
  // 每次提交捕获自己的信号。旧请求的 finally 也要检查信号，避免提前启用新请求的按钮。
  const {signal} = currentRequest;
  el('empty').hidden = true;
  el('go').disabled = true;
  el('notice').className = 'busy';
  el('notice').textContent = '正在计算相似度…';
  try {
    const response = await fetch('/search',{method:'POST',body,signal});
    const data = await response.json();
    if (signal.aborted) return;
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请检查输入内容');
    result = data;
    el('filter-actions').hidden = !fields.some(f => el(f).value);
    renderGallery(data.matches);
    drawChart(data);
    selectTab(tab);
    if (!automatic && mode==='t2i') saveHistory([words,...recent.filter(x=>x!==words)]);
    el('notice').textContent = '';
  } catch (error) {
    if (!signal.aborted) {
      clearResults();
      showError(error.message);
    }
  } finally {
    if (!signal.aborted) el('go').disabled = false;
  }
};
el('limit').onchange = () => {
  if (form.checkValidity() && (file.disabled || upload || sourceId)) form.requestSubmit();
};
renderHistory();
refresh();
loadFilters().catch(()=>showError('无法读取筛选项，请重启服务后刷新'));
setInterval(refresh,30000);
form.requestSubmit();
