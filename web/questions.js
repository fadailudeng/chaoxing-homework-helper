'use strict';
$('topActions').innerHTML=`<a href="/" class="btn">${icon('left')}返回看板</a>`;
const one = new URLSearchParams(location.search).has('one');
let focus = null;
try { if (one) focus = JSON.parse(sessionStorage.getItem('focusWork')); } catch {}
let result=[], candidates={}, current=null, indexVersion='', lastDataVersion='';
let loading=false, starting=false, first=true, pendingIndex=false, localMessage='';
const expanded = new Set();
const key=t=>JSON.stringify([String(t.course_id),String(t.work_id || ''),t.work_id?'':t.title]);
const isFocused=t=>focus && key(focus)===key(t);
const getCourse=t=>String(t.course_id ?? t.course_name);
function clean(text) {
  const link=/https?:\/\/(?:[\w-]+\.)*chaoxing\.com(?::\d+)?\/[^\s<>"'，。；、）)\]]*/gi;
  const privateParam=/(?:[?&]|&amp;)(?:enc|workEnc|cpi|token|access_token|workId|answerId)=/i;
  return String(text??'').replace(link,url=>
    ['/work/task','/work/dowork'].some(part=>url.toLowerCase().includes(part)) || privateParam.test(url) ? '[学习通链接已省略]' : url);
}

function codeBlock(text) {
  const width=(text.match(/`+/g)||[]).reduce((n,s)=>Math.max(n,s.length+1),3);
  const fence='`'.repeat(width);
  return [fence,text,fence].join('\n');
}

function mdQuestion(q, copyIndex=0) {
  const lines=[];
  if(q.section && !copyIndex) lines.push('## '+q.section,'');
  lines.push('### '+(copyIndex?'【Q'+copyIndex+'】 ':'')+'第 '+(q.number??(copyIndex||'?'))+' 题（'+(q.typename||'题目')+(q.score?'，'+q.score+' 分':'')+'）','');
  if(q.title) lines.push('**'+q.title+'**','');
  const sections=Object.entries(q.sections || {}).filter(([,v])=>v);
  sections.forEach(([name,body])=>{
    if (name!=='_intro' && name!==q.title) lines.push('#### '+name,'');
    lines.push(/^(示例|样例)/.test(name)?codeBlock(body):body,'');
  });
  if(!sections.length && q.body_text && q.title!==q.body_text) lines.push(q.body_text,'');
  if(q.options?.length) lines.push(...q.options.map(x=>'- '+x),'');
  if(q.code_template) lines.push('#### 代码模板','',codeBlock(q.code_template),'');
  if(q.need_upload) lines.push('需提交附件。','');
  return clean(lines.join('\n').trim());
}
function mdFor(t) {
  const lines=['# '+t.course_name+' · '+t.title,''];
  let section='';
  for(const [i,q] of (t.questions || []).entries()) {
    if(q.section && q.section!==section){section=q.section;lines.push('## '+section,'');}
    lines.push(mdQuestion(q,i+1),'');
  }
  if(t.copy_guide) lines.push('---','',t.copy_guide);
  return clean(lines.join('\n').trim());
}
async function copyText(btn, text) {
  try {
    await navigator.clipboard.writeText(text);
    toast(btn.dataset.copy==='all'?'已复制整份作业，提示词在末尾。':'题目已复制');
  } catch {
    $('content').value=text;
    $('manualCopy').showModal();
    $('content').focus();
    $('content').select();
  }
}
function question(q,i) {
  const entries=Object.entries(q.sections || {}).filter(([,v])=>v);
  let html=`<section class="question">
    <div class="q-label"><strong>第 ${esc(q.number??i+1)} 题</strong>
      <span class="tag todo">${esc(q.typename||'题目')}</span>
      ${q.score?esc(q.score)+' 分':''}
      <button class="link push" data-copy="${i}" title="复制本题 Markdown">${icon('copy')}复制本题</button></div>`;
  if(q.title) html+=' <h3>'+esc(q.title)+'</h3>';
  if(!entries.length && q.body_text && q.title!==q.body_text) html+='<div class="text">'+esc(q.body_text)+'</div>';
  for (const [name,body] of entries) {
    if (name!=='_intro' && name!==q.title) html+='<h4>'+esc(name)+'</h4>';
    html+=/^(示例|样例)/.test(name)?'<pre>'+esc(body)+'</pre>':'<div class="text">'+esc(body)+'</div>';
  }
  if(q.options?.length) html+='<ul class="choices">'+q.options.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>';
  if(q.code_template) html+='<h4>代码模板</h4><pre>'+esc(q.code_template)+'</pre>';
  const tags=[q.need_upload?'需交附件':'',q.language?'语言编号 '+q.language:'',...(q.warnings||[])].filter(Boolean);
  if(tags.length) html+='<p class="muted">'+tags.map(esc).join(' · ')+'</p>';
  return html+'</section>';
}
function bodyHTML(t) {
  let section='', html='';
  (t.questions || []).forEach((q,i)=>{
    if(q.section && q.section!==section) {
      section=q.section;html+='<div class="section-title">'+esc(section)+'</div>';
    }
    html+=question(q,i);
  });
  if(!html && t.fallback_text && !t.requirement) html='<section class="question"><h3>网页正文</h3><pre>'+esc(t.fallback_text.slice(0,6000))+'</pre></section>';
  return html;
}
function currentItem(t) {
  const c=appState.data?.courses.find(c=>String(c.course_id)===String(t.course_id));
  const h=c?.homeworks?.find(h=>key({course_id:c.course_id,...h})===key(t));
  return h ? {...h,course_id:c.course_id,course_name:c.name,observed_at:h.observed_at||c.updated_at||c.cached_at||appState.data.scanned_at} : null;
}
function card(t,i) {
  const available=currentItem(t), url=workURL(available?.url);
  const active=available && ['todo','peer'].includes(available.state) && !available.is_expired;
  const open=expanded.has(key(t)) && !t.requirement;
  const stats=t.summary||{}, count=t.questions?.length||0;
  const meta=[t.course_name,count+' 道题',stats.score?stats.score+' 分':'',stats.need_upload?'需交附件':'',
    '读取于 '+dateLabel(parseTime(t.fetched_at))];
  if (active) meta.push(dueText(available,deadline(available)).main);
  const copy=count?`<button data-copy="all" title="复制这份作业的 Markdown，末尾附带提示词">${icon('copy')}复制整份</button>`:'';
  const draft=t.ok && count && active && url && available.state==='todo' && t.work_id ?
    '<button class="draft-entry" data-draft>AI 草稿</button>':'';
  const read=!focus && url && active?`<button class="link" data-read title="重新读取这份作业">更新</button>`:'';
  const work=url?`<a href="${esc(url)}" rel="noopener noreferrer" target="_blank" class="btn soft" ${active?'data-work':''}>${active?(available.state==='peer'?'去互评':'去完成'):'查看原文'}${icon('arrow')}</a>`:'';
  const warn=t.requirement || (t.error?(t.ok?'这次没能更新，显示的是上次保存的题目。':'题目没读全，请到学习通查看。'):'');
  return `<article class="panel qcard" data-i="${i}">
    <div class="q-head">
      <button class="toggle" aria-expanded="${open}" aria-controls="body${i}">
        ${subject(t.course_name,i)}
        <span class="title-box"><span class="title">${esc(t.title)}</span><small>${meta.filter(Boolean).map(esc).join(' · ')}</small></span>
        ${icon('down')}</button>
      <div class="q-actions">${read}${copy}${draft}${work}</div>
    </div>
    ${warn?'<div class="notice warn">'+esc(warn)+'</div>':''}
    <div class="qbody" id="body${i}" ${open && !t.requirement?'':'hidden'}>${open?bodyHTML(t):''}</div>
  </article>`;
}
function render() {
  const filter=$('course').value, kw=$('query').value.trim().toLowerCase();
  const shown=result.map((t,i)=>({t,i})).filter(({t})=>{
    if(focus && !isFocused(t)) return false;
    if(filter && getCourse(t)!==filter) return false;
    return !kw || [t.title,t.course_name,...(t.questions||[]).map(q=>q.title+' '+q.body_text+' '+(q.options||[]).join(' '))]
      .join(' ').toLowerCase().includes(kw);
  });
  $('taskTools').hidden=!result.length;
  $('foot').hidden=!shown.length;
  if(shown.length) {
    $('list').innerHTML=shown.map(({t,i})=>card(t,i)).join('');
  } else {
    const busy=appState.operation==='tasks' || starting;
    const title=kw || filter?'没有匹配的题目':busy?'正在读取题目…':focus?'还没有这份作业的题目':
      !appState.data?'先同步作业':'还没保存题目';
    const hint=kw || filter?'换个关键词，或切换到全部课程。':busy?'读完后会显示在这里。':
      !appState.data?'先在看板登录学习通。':focus?'点上方的「重新读取这份」再试一次。':
      !candidates.pending?'有了待办作业，就能在这里读题。':'点「读取待办题目」可以批量保存。只想看一份，就在看板点「看题」。';
    $('list').innerHTML=`<div class="panel empty"><span class="big-ico">${icon('book')}</span>
      <strong>${title}</strong>${hint}<br>${!appState.data?'<a class="btn primary" href="/">返回作业看板</a>':''}</div>`;
  }
}
function scope() {
  const {pending=0,expired=0}=candidates;
  const possible=pending-($('expired').checked?0:expired);
  const max=Number.parseInt($('maxn').value,10);
  const total=max>0?Math.min(max,possible):possible;
  const busy=appState.operation==='tasks' || starting;
  $('options').hidden=!!focus;
  $('go').disabled=!!appState.busy || starting || (focus?!current:!total);
  $('go').innerHTML=icon('sync')+(busy?'读取中…':focus?'重新读取这份':'读取待办题目'+(total?' · '+total+' 份':''));
  $('go').title=appState.busy?appState.busy_message:'';
  $('scope').textContent=focus?(current?.title || focus.title || '当前作业'):
    `已保存 ${result.length} 份作业，${result.reduce((n,t)=>n+(t.questions?.length||0),0)} 道题`+
    (expired && !$('expired').checked?'　·　默认跳过 '+expired+' 份已过期作业':'');
  if(focus && !$('qTitle').querySelector('a')) $('qTitle').innerHTML='当前作业　<a class="link muted" href="/tasks">查看全部题目</a>';
  $('course').hidden=!!focus;
}
async function loadIndex() {
  if (loading) {pendingIndex=true;return;}
  loading=true;
  try {
    const d=await api('tasks');
    candidates=d.candidates || {};
    result=d.saved?.tasks || [];
    indexVersion=d.revision;lastDataVersion=appState.revision;
    current=focus?currentItem(focus):null;
    if(first) {
      $('speed').innerHTML=(d.speeds||[]).map(s=>`<option value="${esc(s.id)}">${esc(s.label)}</option>`).join('');
      $('speed').value=d.speed||'standard';
      if(!focus && result.length) expanded.add(key(result[0]));
    }
    if (focus) expanded.add(key(focus));
    const old=$('course').value;
    const courses=new Map(result.map(t=>[getCourse(t),t.course_name]));
    $('course').innerHTML='<option value="">全部课程</option>'+Array.from(courses,([id,name])=>
      `<option value="${esc(id)}">${esc(name)}</option>`).join('');
    if(courses.has(old)) $('course').value=old;
    if(!focus && !expanded.size && result.length) expanded.add(key(result[0]));
    const fresh=first;
    first=false;
    if(fresh && focus && current && !result.some(t=>isFocused(t)&&t.ok) &&
       (!appState.busy || (appState.operation==='scan' && appState.scan_reason==='auto'))) {
      await start(current.url);
    }
    scope();render();
  } catch(err) {
    $('scope').textContent=err.message;
  } finally {
    loading=false;
    if(pendingIndex) {pendingIndex=false;loadIndex();}
  }
}
async function start(url=null) {
  if(starting || (appState.busy && !(url && appState.operation==='scan' && appState.scan_reason==='auto'))) return;
  const payload={speed:$('speed').value};
  if(url) payload.url=url;
  else {
    payload.include_expired=$('expired').checked;
    const n=Number.parseInt($('maxn').value,10);
    if(n>0) payload.max_items=n;
  }
  starting=true;
  localMessage='';
  scope();
  try{
    if(url) payload.url=await priorityURL(url);
    await api('tasks/fetch',payload);
    $('query').value='';$('course').value='';
    if(!url) expanded.clear();
  }catch(err){localMessage=err.message;toast(localMessage);}
  finally {starting=false;schedule();}
}

onState=(s,changed,previous)=>{
  const t=s.task_info, busy=s.operation==='tasks';
  if (indexVersion!==s.task_revision || lastDataVersion!==s.revision) loadIndex();
  $('prog').hidden=!busy;
  $('notice').hidden=true;
  if(busy){
    $('pmsg').textContent=t.message;
    $('count').textContent=t.total?t.done+' / '+t.total+' 份':'';
    showMeter($('pbar'),t);renderLog($('plog'),t);
  } else {
    const verify=t.phase==='aborted' || s.phase==='aborted';
    const message=s.busy?s.busy_message:localMessage || (verify?'请先在学习通完成验证，再读题。':
      ['error','partial'].includes(t.phase)?t.message:'');
    if(message){
      $('notice').hidden=false;
      $('notice').className='notice'+(s.busy?'':' warn');
      $('notice').innerHTML='<span class="copy">'+esc(message)+'</span>'+
        (verify && !s.busy?'<button id="finishVerify">去验证</button>':'');
      if($('finishVerify')) $('finishVerify').onclick=verifyNow;
    } else if (previous.operation==='tasks' && t.phase==='done') toast(t.message);
  }
  if(!first) scope();
  showVerify(s,'verify');
};
$('list').onclick=ev=>{
  const btn=ev.target.closest('button,a');
  if(!btn || !btn.closest('article'))return;
  const node=btn.closest('article'), i=+node.dataset.i,t=result[i];
  if(btn.matches('.toggle')) {
    if(t.requirement){toast(t.requirement);return;}
    const body=$('body'+i), open=body.hidden;
    if(open && !body.childElementCount)body.innerHTML=bodyHTML(t);
    if(open)expanded.add(key(t));else expanded.delete(key(t));
    body.hidden=!open;btn.setAttribute('aria-expanded',String(open));
  } else if(btn.hasAttribute('data-draft')) {
    openDraft(t);
  } else if(btn.hasAttribute('data-copy')) {
    const what=btn.dataset.copy;
    copyText(btn,what==='all'?mdFor(t):mdQuestion(t.questions[+what]));
  } else if(btn.hasAttribute('data-work')) {
    if(ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();openWork(currentItem(t).url,btn);
  } else if(btn.hasAttribute('data-read')) {
    if(appState.busy){toast(appState.busy_message);return;}
    expanded.add(key(t));start(currentItem(t).url);
  }
};
$('course').onchange=render;
$('query').oninput=render;
$('go').onclick=()=>start(focus?current?.url:null);
$('expired').onchange=scope;
$('maxn').oninput=scope;
$('options').onclick=()=>{
  $('opts').hidden=!$('opts').hidden;
  $('options').setAttribute('aria-pressed',String(!$('opts').hidden));
};
$('folder').onclick=async()=>{
  try{await api('tasks/folder',{});}
  catch(err){toast(err.message);}
};
const aiButtons=document.querySelectorAll('[data-ai]');
aiButtons.forEach(btn=>{
  btn.title='只打开网页，题目需要手动粘贴';
  btn.onclick=async()=>{
    btn.disabled=true;
    try{
      const sites=await api('ai-sites');
      await api('open-url',{url:sites[btn.dataset.ai].url});
      toast('已打开网页。需要粘贴时按 Ctrl + V。');
    }catch(err){toast(err.message);}
    finally{btn.disabled=false;}
  };
});
refresh();
