'use strict';
const stateText = {todo:'未交', peer:'待互评', grading:'待批阅', done:'已完成', unknown:'未分类'};
const labels = {pending:'待办', urgent:'24 小时内', peer:'待互评', todo:'未交', grading:'待批阅', done:'已完成', expired:'已过期', all:'全部'};
const pending = h => ['todo','peer'].includes(h.state) && !h.is_expired;
let filter = 'pending', grouped = !snapshot && localStorage.getItem('groupByCourse')==='1';
let rows = [], now = Date.now(), drawing = false, scanRequested = false;
const folded = new Set();
function matches(row, key) {
  const h = row.h;
  switch(key) {
    case 'pending': return pending(h);
    case 'urgent': return pending(h) && row.due>now && row.due-now<=86400000;
    case 'expired': return h.is_expired && ['todo','peer','unknown'].includes(h.state);
    case 'all': return true;
    case 'todo': case 'peer': return pending(h) && h.state===key;
    default: return h.state===key;
  }
}
function rebuild(data) {
  rows = [];
  (data.courses || []).forEach((c,i) => {
    (c.homeworks || []).forEach(h => {
      const base = c.updated_at || c.cached_at || data.scanned_at;
      rows.push({c,h,i,id:rows.length,base,due:deadline(h,base),
        keywords:[h.title,c.name,c.teacher].join(' ').toLowerCase()});
    });
  });
}
function rank(r) {
  if (pending(r.h)) return r.due<=now ? 1 : Number.isFinite(r.due) ? 0 : 2;
  if (r.h.state==='grading') return 3;
  if (r.h.state==='done') return 5;
  return 4;
}
function rowHTML({h,c,i,id,base,due}) {
  const t = dueText(h,due,now), url=safeLink(h.url);
  const active=pending(h), actionable=!snapshot && active && workURL(h.url);
  const status = h.is_expired && ['todo','peer'].includes(h.state) ? '已过期' : (stateText[h.state] || '未分类');
  const cls = status==='已过期' ? 'expired' : Object.hasOwn(stateText,h.state)?h.state:'unknown';
  const hint = c.from_cache ? `<span class="old" title="上次更新于 ${esc(base)}">上次记录</span>` : '';
  const dataset = actionable?' data-work':'';
  const href = url?`href="${esc(url)}" target="_blank" rel="noopener noreferrer"${dataset}`:'';
  const title=esc(h.title || '未命名作业');
  const name=esc(c.name || '未命名课程');
  const workLabel = h.state==='peer'?'去互评':'去完成';
  const link = url ? `<a class="btn ${active?'soft':''}" ${href} aria-label="${active?workLabel:'查看'} · ${title}">${active?workLabel:'查看原文'}${icon('arrow')}</a>` : snapshot ? '' : '<small>暂无链接</small>';
  return `<article class="item" data-id="${id}">
      ${subject(c.name,i)}
      <div><a class="title" ${href}>${title}</a>
        <div class="item-meta">${name}${hint}</div></div>
      <span class="tag ${cls}">${status}</span>
      <div class="due ${t.cls}"><strong>${t.main}</strong><small>${t.sub}</small></div>
      <div class="row-actions">${actionable?`<button class="link" data-question aria-label="看题 · ${title}">看题</button>`:''}${link}</div>
    </article>`;
}
function setFilter(value) {
  filter=value;
  draw();
  $('tabs').querySelector('.on')?.focus({preventScroll:true});
}
function dateLine() {
  const date = new Date();
  return `${date.getMonth()+1} 月 ${date.getDate()} 日　星期${'日一二三四五六'[date.getDay()]}`;
}
function draw() {
  if (drawing || !appState.data) return;
  drawing=true;
  try {
    now=Date.now();
    const data=appState.data;
    const n={};
    Object.keys(labels).forEach(k=>n[k]=rows.filter(r=>matches(r,k)).length);
    const incomplete = data.incomplete || data.cancelled || data.aborted_reason || data.courses.some(c=>c.error);
    $('dateText').textContent=dateLine();
    $('headline').innerHTML=n.pending?`还有 <b>${n.pending}</b> 份待办`:
      incomplete?'已更新的课程里没有待办':'暂时没有待办';
    $('quick').innerHTML=n.pending?`<button data-filter="urgent">${icon('clock')}24 小时内截止 <b>${n.urgent}</b> 份</button>
      <button data-filter="peer">${icon('peer')}待互评 <b>${n.peer}</b> 份</button>`:
      `<button data-filter="done">${icon('done')}已完成 <b>${n.done}</b> 份</button><button data-filter="grading">${icon('book')}待批阅 <b>${n.grading}</b> 份</button>`;
    const keys=['pending','todo','grading','done','expired','all'];
    if (!keys.includes(filter)) keys.splice(1,0,filter);
    const query=$('query').value.trim().toLowerCase();
    const terms=query.split(/\s+/);
    const found=query ? rows.filter(r=>terms.every(term=>r.keywords.includes(term))) : rows;
    $('tabs').innerHTML=keys.map(k=>{
      const count=query ? found.filter(r=>matches(r,k)).length : n[k];
      return `<button class="${filter===k?'on':''}" aria-pressed="${filter===k}" data-filter="${k}">${labels[k]}<span class="num">${count}</span></button>`;
    }).join('');
    const shown=found.filter(r=>matches(r,filter));
    shown.sort((a,b)=>rank(a)-rank(b) || a.due-b.due || a.id-b.id);
    $('group').setAttribute('aria-pressed',String(grouped));
    $('group').title=grouped?'按截止时间排序':'按课程分组';
    $('group').setAttribute('aria-label',$('group').title);
    $('group').innerHTML=icon(grouped?'list':'group');
    if (!shown.length) {
      const elsewhere=query && found.length>0;
      const title=elsewhere?`「${labels[filter]}」里没找到这份作业`:
        query?'没找到相关作业':filter==='pending'?'没有待办作业':'这个分类里还没有作业';
      const desc=elsewhere?`其他分类里有 ${found.length} 份符合条件的作业。`:
        query?'可以搜课程名、老师姓名或作业标题。':incomplete?
        '部分课程还没更新，请同步后再确认。':'';
      const action=elsewhere?'查看搜索结果':query?'清空搜索':filter==='pending'?'查看全部作业':'返回待办';
      $('list').innerHTML=`<div class="empty panel"><span class="big-ico">${icon(query?'search':'done')}</span>
        <strong>${title}</strong>${desc}<br><button id="clearFilter">${action}</button></div>`;
      $('clearFilter').onclick=()=>{
        if (elsewhere) return setFilter('all');
        $('query').value='';
        setFilter(query?filter:filter==='pending'?'all':'pending');
      };
    } else if (grouped) {
      const groups=new Map();
      shown.forEach(r=>{if(!groups.has(r.i))groups.set(r.i,[]);groups.get(r.i).push(r);});
      $('list').innerHTML=Array.from(groups,([i,rs])=>{
        const c=rs[0].c;
        return `<details class="stack" data-course="${i}" ${!folded.has(i)||query?'open':''}>
          <summary class="group-head">${esc(c.name)} <small>${esc(c.teacher)} · ${rs.length} 份</small></summary>
          ${rs.map(rowHTML).join('')}</details>`;
      }).join('');
    } else $('list').innerHTML='<div class="stack">'+shown.map(rowHTML).join('')+'</div>';
    const cached=data.courses.filter(c=>c.from_cache).length;
    const stamp=parseTime(data.scanned_at);
    $('stamp').textContent='上次同步 '+dateLabel(stamp)+(cached?'　·　'+cached+' 门课显示上次记录':'');
    if (!snapshot) $('scopeHint').innerHTML=esc('同步范围 · '+scopeLabel())+icon('right');
  } finally { drawing=false; }
}
$('group').onclick=()=>{grouped=!grouped;if(!snapshot) localStorage.setItem('groupByCourse',grouped?'1':'0');draw();};
$('query').oninput=draw;
document.addEventListener('keydown',ev=>{
  if (document.querySelector('dialog[open]') || !appState.data) return;
  if ((ev.key==='/' && document.activeElement!==$('query')) || (ev.ctrlKey && ev.key==='f')) {
    ev.preventDefault();$('query').focus();$('query').select();
  }
});
document.addEventListener('click',ev=>{
  const tab=ev.target.closest('[data-filter]');
  if(tab) setFilter(tab.dataset.filter);
});
$('list').addEventListener('toggle',ev=>{
  const d=ev.target;
  if (!d.matches('details[data-course]') || $('query').value) return;
  if (d.open) folded.delete(+d.dataset.course); else folded.add(+d.dataset.course);
},true);
// 只有跨过截止时间或 24 小时分界时才需要重新排序。
function tick() {
  if(!appState.data || document.hidden) return;
  const active=document.activeElement;
  const prev=now;
  now=Date.now();
  const boundary=rows.some(r=>pending(r.h) && [0,86400000].some(t=>r.due>prev+t && r.due<=now+t));
  if(boundary && !$('list').contains(active)) {draw();return;}
  $('dateText').textContent=dateLine();
  document.querySelectorAll('.item[data-id]').forEach(row=>{
    const r=rows[+row.dataset.id], el=row.querySelector('.due'), t=dueText(r.h,r.due,now);
    el.className='due '+t.cls;
    el.firstChild.textContent=t.main;el.lastChild.textContent=t.sub;
  });
}
document.addEventListener('visibilitychange',tick);
setInterval(tick,30000);

if (snapshot) {
  const data=JSON.parse(snapshot.textContent);
  if (data.demo) {
    data.scanned_at=new Date().toISOString();
    $('mode').textContent='示例课程';
    $('hint').textContent='可以搜索、筛选或按课程分组。示例不会连接学习通。';
  } else if (data.incomplete || data.courses.some(c=>c.error)) {
    $('hint').textContent='部分课程未更新，请在助手里重新同步。';
    $('hint').classList.add('warn');
  }
  appState={data};
  rebuild(data);
  draw();
}
