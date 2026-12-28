'use strict';
const $ = id => document.getElementById(id);
const snapshot = $('snapshot');
const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
})[c]);
const paths = {
  sync:'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  settings:'M10 2h4l.7 2.6 2 .9 2.4-1.3 2.7 3-1.5 2.2.7 2 2 .6v3.4l-2.6.6-1.1 1.6.8 2.3-3.3 2-1.7-1.9-2 .2-1 2.1-3.6-.9-.1-2.5-1.6-1.1-2.2.8-2.1-3.2 1.7-1.8-.2-2-2.3-.9.7-3.5 2.5-.2 1.5-1.6-.4-2.1L9.3 2zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  x:'M6 6l12 12M18 6L6 18',right:'M9 5l7 7-7 7',left:'M15 5l-7 7 7 7',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M16 16l5 5',
  group:'M3 4h7l2 3h9v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 10h18',
  list:'M4 6h.1M4 12h.1M4 18h.1M9 6h12M9 12h12M9 18h12',
  book:'M12 6c-3-2-6-2-10-1v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14',
  file:'M5 3h9l5 5v13H5zM14 3v5h5M9 12h6M9 16h4',
  code:'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  math:'M5 5h14M8 5L6 19M16 5l-2 11q-.5 4 4 3',
  english:'M3 19L9 5l6 14M6 13h6M21 11v8M21 13a4 4 0 1 0 0 4',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
  peer:'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 20a7 6 0 0 1 14 0M17 5q5 3 0 6M19 15q3 1 3 5',
  check:'M5 12l4 4L19 6',done:'M21 12a9 9 0 1 1-9-9q2 0 4 1M8 11l4 4 9-10',
  arrow:'M6 18L18 6M7 6h11v11',forward:'M3 12h17M14 6l6 6-6 6',
  trash:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
  shield:'M12 2l9 4v6q0 6-9 10-9-4-9-10V6zM8 12l3 3 5-6',
  copy:'M9 8h11v13H9zM15 5V3H4v13h2',down:'M6 9l6 6 6-6',
  sliders:'M3 6h7m4 0h7M3 12h2m4 0h12M3 18h11m4 0h3M10 4v4h4V4zM5 10v4h4v-4zM14 16v4h4v-4z'
};
function icon(name) {
  return `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.book}"/></svg>`;
}
document.querySelectorAll('[data-icon]').forEach(el => el.innerHTML = icon(el.dataset.icon));
$(location.pathname.startsWith('/tasks') ? 'btnTasks' : 'homeNav')?.setAttribute('aria-current','page');
document.querySelectorAll('[data-dismiss]').forEach(el => el.onclick = () => el.closest('dialog').close());
document.querySelectorAll('dialog').forEach(d => d.addEventListener('click', event => {
  if (event.target !== d) return;
  const r = d.getBoundingClientRect();
  if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) d.close();
}));

let toastTimer = null;
function toast(message, ms=3300) {
  const el = $('toast');
  clearTimeout(toastTimer);
  el.textContent = message;
  el.hidden = false;
  toastTimer = setTimeout(() => el.hidden = true, ms);
}
async function api(path, body) {
  let res;
  try {
    res = await fetch('/api/'+path, body === undefined ? {cache:'no-store'} :
      {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  } catch {
    throw new Error('助手暂时没有响应，请重新打开。');
  }
  if (res.status === 404) throw new Error('请关闭助手，重新打开后再试。');
  if (!res.ok) throw new Error('请求失败，请重新打开助手。');
  const data = await res.json();
  if (data.ok === false || (data.started === false && !data.skipped)) {
    throw new Error(data.error || '操作没有完成，请稍后重试。');
  }
  return data;
}

const pad = n => String(n).padStart(2,'0');
function parseTime(raw) {
  if (typeof raw !== 'string') return NaN;
  return Date.parse(raw.trim().replace(' ', 'T'));
}
function dateLabel(ms, compact=false) {
  if (!Number.isFinite(ms)) return '时间未标明';
  const date = new Date(ms), now = new Date();
  const time = pad(date.getHours())+':'+pad(date.getMinutes());
  const day = Math.round((new Date(date).setHours(0,0,0,0) - new Date(now).setHours(0,0,0,0))/86400000);
  const label = day===0 ? '今天' : day===1 ? '明天' : day===-1 ? '昨天' :
    (date.getFullYear()!==now.getFullYear() ? date.getFullYear()+'年' : '') +
    (date.getMonth()+1)+'月'+date.getDate()+'日';
  return (compact && !day ? '' : label+' ') + time;
}
function deadline(h, base) {
  const start = parseTime(h.observed_at || base);
  const hr = h.remain_hours;
  return hr != null && Number.isFinite(+hr) && Number.isFinite(start) ?
    start + Math.round(Number(hr) * 3600000) : Infinity;
}
function dueText(h, due, now=Date.now()) {
  if (h.state === 'done' || h.state === 'grading') return {main:'', sub:'', cls:''};
  if (h.is_expired) return {main:'已过期', sub:'', cls:''};
  if (!Number.isFinite(due)) return {main:'截止时间未标明',sub:'',cls:''};
  const ms = due - now;
  if (ms <= 0) return {main:'预计已到期', sub:'请同步核实', cls:'elapsed'};
  const min = Math.ceil(ms / 60000), hr = Math.floor(min/60), days = Math.floor(hr/24);
  const text = days ? days+' 天'+(hr%24 ? ' '+(hr%24)+' 小时' : '') :
    (hr ? hr+' 小时' : '') + (min%60 ? (hr?' ':'')+min%60+' 分钟' : '');
  return {main:'剩 '+text, sub:'约 '+dateLabel(due), cls:ms<=86400000?'urgent':ms<=259200000?'soon':''};
}
function workURL(raw) {
  try {
    const u = new URL(raw);
    if (u.origin==='https://mooc1.chaoxing.com' && !u.username && !u.password &&
        ['/mooc-ans/mooc2/work/task','/mooc-ans/mooc2/work/dowork'].includes(u.pathname)) return raw;
  } catch {}
  return '';
}
function safeLink(raw) {
  try {
    const u = new URL(raw);
    if (u.protocol==='https:' && !u.username && !u.password &&
        (u.hostname==='chaoxing.com' || u.hostname.endsWith('.chaoxing.com'))) return u.href;
  } catch {}
  return '';
}

let appState = {}, pollTimer, polling=false, repeat=false;
const client = snapshot ? null : crypto.randomUUID();
let onState = () => {};
let present = true;
function schedule(ms=0) {
  clearTimeout(pollTimer);
  if (!present) return;
  pollTimer = setTimeout(refresh, ms);
}
async function refresh() {
  if (!present) return;
  if (polling) {repeat=true; return;}
  polling = true;
  try {
    const data = await api('state?client='+client+'&since='+(appState.revision || ''));
    const previous = appState, changed = Object.hasOwn(data,'data');
    appState = {...previous, ...data};
    $('network').hidden = true;
    if ($('recheckLogin')) {
      const status=appState.operation==='tasks'?appState.task_info:appState;
      $('recheckLogin').hidden=!(status.running && status.phase==='waiting_login');
    }
    onState(appState, changed, previous);
  } catch (err) {
    console.error(err);
    $('network').textContent = '正在重新连接。长时间没有响应时，请重新打开助手。';
    $('network').hidden = false;
  } finally {
    polling=false;
    schedule(repeat ? 0 : appState.busy ? 900 : document.hidden ? 15000 : 4500);
    repeat=false;
  }
}
if (!snapshot) {
  window.addEventListener('pagehide',() => {
    present=false;
    clearTimeout(pollTimer);
    navigator.sendBeacon('/api/leave',JSON.stringify({client}));
  });
  window.addEventListener('pageshow',e => { if(e.persisted){present=true; schedule();} });
  document.addEventListener('visibilitychange',()=>{ if(!document.hidden) schedule(); });
  window.addEventListener('focus',()=>schedule());
}

let opening=false;
async function priorityURL(url) {
  if (appState.operation!=='scan' || appState.scan_reason!=='auto') return url;
  const course=appState.data?.courses.find(c=>c.homeworks?.some(h=>h.url===url));
  const old=course?.homeworks.find(h=>h.url===url);
  toast('正在打开作业…');
  await api('scan/interrupt-auto',{});
  const fresh=await api('state');
  schedule();
  const current=fresh.data?.courses.find(c=>c.course_id===course?.course_id)?.homeworks?.find(
    h=>old?.work_id?String(h.work_id)===String(old.work_id):h.url===url);
  if(!current || !workURL(current.url)) throw new Error('作业有变化，请在最新列表里重新打开。');
  return current.url;
}
async function openWork(url, btn) {
  if (opening) return;
  if (appState.busy && !(appState.operation==='scan' && appState.scan_reason==='auto')) {
    toast(appState.busy_message); return;
  }
  opening=true;
  const text=btn.innerHTML;
  btn.innerHTML='<span class="spinner"></span>打开中';
  btn.setAttribute('aria-busy','true');
  try {
    await api('homework/open',{url:await priorityURL(url)});
    toast('已打开学习通。关掉作业窗口后会更新这门课。');
  } catch (err) {toast(err.message,5200);}
  finally {
    opening=false;
    btn.innerHTML=text;
    btn.removeAttribute('aria-busy');
    schedule();
  }
}
function showVerify(s, target) {
  const el=$(target);
  const v=s.verify || {};
  el.hidden=v.phase==='idle' || !v.message || (!v.running && s.running);
  if (el.hidden) return;
  el.className='notice'+(v.phase==='error'?' warn':'');
  el.textContent=v.message;
}
async function verifyNow() {
  try {await api('unblock',{});}
  catch(err){toast(err.message);}
  schedule();
}
function renderLog(el,s) {
  const text=(s.log || []).map(l=>l.t+'  '+l.m).join('\n');
  if (el.textContent!==text) {
    el.textContent=text;
    el.scrollTop=el.scrollHeight;
  }
}
function showMeter(el, s) {
  if (s.total) el.value=Math.round(s.done/s.total*100);
  else el.removeAttribute('value');
}
function subject(name, index) {
  const kind=/编程|计算机|数据结构|软件|程序|Java|Python|C\+\+/i.test(name)?'code':
    /数学|代数|微积分|统计|概率/.test(name)?'math':/英语|外语|English/i.test(name)?'english':
    index%2?'book':'file';
  return `<span class="subject c${index%6}">${icon(kind)}</span>`;
}

if ($('recheckLogin')) $('recheckLogin').onclick=async function () {
  this.disabled=true;
  try {
    const {checking}=await api('login/recheck',{});
    toast(checking?'正在重新读取课程，无需退出登录。':'登录状态正在更新。');
  } catch(err) {toast(err.message);}
  finally {schedule();setTimeout(()=>{this.disabled=false;},2000);}
};
