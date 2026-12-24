'use strict';

const startup = new URLSearchParams(location.search).has('startup');
if (startup) history.replaceState(null, '', '/');
let autoChecked = false;

// 从题目本返回时，恢复离开前的筛选和滚动位置。
let returning=null;
try {
  if(!startup) returning=JSON.parse(sessionStorage.getItem('boardReturn'));
  sessionStorage.removeItem('boardReturn');
  if(returning && Object.hasOwn(labels,returning.filter)){
    filter=returning.filter;
    $('query').value=returning.query || '';
    (returning.folded || []).forEach(i=>folded.add(i));
  }
} catch { returning=null; }
function rememberBoard() {
  sessionStorage.setItem('boardReturn',JSON.stringify({
    filter,query:$('query').value,folded:Array.from(folded),y:scrollY
  }));
}
$('btnTasks').addEventListener('click',rememberBoard);

$('topActions').innerHTML = `<button id="btnScan" class="primary" hidden>${icon('sync')}同步作业</button>
  <button id="more" class="icon-btn" aria-label="设置" title="设置">${icon('settings')}</button>`;
$('more').onclick = () => {
  $('auto').checked = appState.auto_sync !== false;
  $('setError').textContent = '';
  $('scopeText').textContent = scopeLabel();
  $('version').textContent = appState.version ? '学习通作业助手  ' + appState.version : '';
  $('settings').showModal();
};

function scopeLabel() {
  return appState.selected_count ? '已选 '+appState.selected_count+' 门' : '全部课程';
}

function welcome() {
  $('dateText').textContent=dateLine();
  $('headline').textContent='还有哪些作业没交？';
  $('quick').innerHTML=`<p>在弹出的学习通窗口登录。<br>各门课的作业和互评会按截止时间排在这里。</p>
    <button class="primary" id="begin">登录并同步作业 ${icon('forward')}</button>`;
  $('begin').onclick=()=>scan();
}
function showStatus(s,previous) {
  const status=$('notice'), note=$('special');
  const scanning=s.operation==='scan';
  if ($('picker').open && pickerReady && !scanRequested) updateCount();
  $('btnPick').disabled=!!s.busy;
  $('btnUnblock').disabled=!!s.busy;
  $('btnClean').disabled=!!s.busy;
  $('progress').hidden=!scanning;
  $('btnScan').hidden=!s.data;
  $('btnScan').disabled=!!s.busy || scanRequested;
  $('btnScan').title=s.busy?s.busy_message:'同步范围 · '+scopeLabel();
  if ($('begin')) {
    $('begin').disabled=!!s.busy;
    $('begin').innerHTML=s.busy?(s.phase==='waiting_login'?'等待登录…':s.total?'正在同步作业…':'正在连接学习通…'):`登录并同步作业 ${icon('forward')}`;
  }
  if (scanning) {
    $('phase').textContent=s.message;
    $('counter').textContent=s.total?s.done+' / '+s.total+' 门':'';
    $('meter').hidden=!s.total;
    showMeter($('meter'),s);
    $('details').hidden=!s.log.length;
    renderLog($('logs'),s);
    $('stop').disabled=s.message.startsWith('正在停止');
  }
  status.hidden=true;
  if (s.busy && !scanning && s.operation!=='verify') {
    status.textContent=s.operation==='homework'?'作业已在学习通打开。关掉作业窗口后会更新这门课。':
      s.operation==='tasks'?'正在读取题目，进度见「题目本」。':s.busy_message;
    status.className='notice';status.hidden=false;
  } else if (!s.busy && ['error','cancelled','partial'].includes(s.phase)) {
    status.className='notice warn';
    status.innerHTML=`<span class="copy">${esc(s.message)}</span>${s.error==='selection'?'<button id="fixSelection">重新选课</button>':''}`;
    status.hidden=false;
    if ($('fixSelection')) $('fixSelection').onclick=()=>openPicker();
  } else if (previous.running && !s.running && s.phase==='done') toast(s.message);
  note.hidden=true;
  const failed=(s.data?.courses||[]).filter(c=>c.error);
  if (!s.busy && (s.phase==='aborted' || s.data?.aborted_reason)) {
    note.hidden=false;
    note.innerHTML='<span class="copy">学习通需要验证，已同步的作业仍可查看。</span><button id="fixVerify">去验证</button>';
    $('fixVerify').onclick=verifyNow;
  } else if (!s.busy && failed.length) {
    note.hidden=false;
    note.innerHTML=`<span class="copy">还没更新完的课　${failed.slice(0,3).map(c=>esc(c.name)).join('、')}${failed.length>3?' 等 '+failed.length+' 门':''}</span>`;
  } else if (!s.busy && s.data?.cancelled && s.phase!=='cancelled') {
    note.hidden=false;note.textContent='上次同步中断，部分课程还没更新。';
  }
  showVerify(s,'verify');
}
onState=(s,changed,previous)=>{
  $('loading').hidden=true;
  $('hero').hidden=false;
  $('board').hidden=!s.data;
  $('hero').classList.toggle('welcome',!s.data);
  if(changed) {
    if(s.data){
      rebuild(s.data);draw();
      if(returning) {
        const y=returning.y || 0;
        requestAnimationFrame(()=>window.scrollTo(0,y));
        returning=null;
      }
    }
    else welcome();
  }
  showStatus(s,previous);
  if (!autoChecked) {
    autoChecked=true;
    if (startup && s.auto_due) scan({auto:true});
  }
};
async function scan(payload={}) {
  if(scanRequested) return false;
  scanRequested=true;
  $('btnScan').disabled=true;
  if($('begin')) $('begin').disabled=true;
  try {
    const r=await api('scan',payload);
    if(r.started) { $('details').open=false; $('stop').disabled=false; }
    return r.started;
  } catch (err) {
    if ($('picker').open) $('pkError').textContent=err.message;
    else toast(err.message);
    return false;
  } finally {scanRequested=false; schedule();}
}

$('btnScan').onclick=()=>scan();
$('stop').onclick=async()=>{
  $('stop').disabled=true;
  try{await api('scan/cancel',{});}catch(err){toast(err.message);}
  schedule();
};

$('list').onclick=ev=>{
  const el=ev.target.closest('[data-work],[data-question]');
  if(!el) return;
  const r=rows[el.closest('[data-id]').dataset.id];
  if(el.hasAttribute('data-question')) {
    rememberBoard();
    // 不在地址栏传学习通的访问参数，仅在当前标签页保存要查看的作业标识。
    sessionStorage.setItem('focusWork',JSON.stringify({course_id:r.c.course_id,work_id:r.h.work_id,title:r.h.title}));
    location.href='/tasks?one=1';
    return;
  }
  if(ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
  ev.preventDefault();
  openWork(r.h.url,el);
};

let courses=[], picked=new Set(), speeds=[], pickerReady=false;
const cid=c=>String(c.course_id);
function pickList() {
  const kw=$('pkSearch').value.trim().toLowerCase();
  const found=courses.filter(c=>!kw || [c.name,c.teacher].join(' ').toLowerCase().includes(kw));
  $('pkList').innerHTML=found.length?found.map(c=>{
    const last=c.last, label=last?.error?'更新失败':last?.pending?'待办 '+last.pending:last?'共 '+last.total+' 份':'尚未同步';
    return `<label class="course-option"><input type="checkbox" value="${esc(cid(c))}" ${picked.has(cid(c))?'checked':''}>
      <span><b>${esc(c.name)}</b> <small>${esc(c.teacher)}</small></span>
      <span class="tag ${last?.pending?'todo':''} push">${label}</span></label>`;
  }).join(''):'<div class="empty">没有匹配的课程。</div>';
  updateCount();
}
function updateCount() {
  const n=picked.size;
  $('pkCount').textContent='已选 '+n+' / '+courses.length+' 门';
  $('pkSave').disabled=!pickerReady || !n || !!appState.busy;
  const selected=speeds.find(s=>s.id===$('pkSpeed').value);
  const seconds=Math.round(n*(selected?.sec_per_course || 1.9));
  const estimate=seconds<60?seconds+' 秒':Math.ceil(seconds/60)+' 分钟';
  $('pkHint').textContent=!n?'至少选一门课才能同步。':
    '预计 '+estimate+'。'+(n===courses.length?'新加入的课也会同步。':'下次也只更新这些课，其他课保留上次记录。');
}
async function openPicker(force=false) {
  if (appState.busy) {
    if ($('settings').open) $('setError').textContent=appState.busy_message;
    else toast(appState.busy_message);
    return;
  }
  $('settings').close();
  if(!$('picker').open) $('picker').showModal();
  $('pkSearch').value='';
  $('pkError').textContent='';
  $('pkList').innerHTML='<div class="empty"><span class="spinner"></span> 正在读取课程…</div>';
  pickerReady=false;
  $('pkSave').disabled=true;
  $('pkRefresh').disabled=true;
  $('pkSearch').disabled=true;
  try {
    let d=force?await api('courses/refresh',{}):await api('courses');
    if(!d.courses.length && !force && $('picker').open) d=await api('courses/refresh',{});
    courses=d.courses;
    if(!courses.length) throw new Error('这个账号下还没有课程。');
    speeds=d.speeds;
    $('pkSpeed').innerHTML=speeds.map(s=>`<option value="${esc(s.id)}">${esc(s.label)}</option>`).join('');
    $('pkSpeed').value=d.speed || 'standard';
    const old=new Set((d.selected||[]).map(String));
    picked=new Set(courses.map(cid).filter(id=>!old.size || old.has(id)));
    if(old.size && !picked.size) $('pkError').textContent='上次选的课已不在列表里，请重新选课。';
    pickerReady=true;
    pickList();
  } catch (err) {
    $('pkError').textContent=err.message;
    $('pkList').innerHTML='<div class="empty">点右上角的刷新按钮重试。</div>';
  } finally {
    $('pkSearch').disabled=!pickerReady;
    $('pkRefresh').disabled=false;
    schedule();
  }
}
$('btnPick').onclick=$('scopeHint').onclick=()=>openPicker();
$('pkSearch').oninput=pickList;
$('pkRefresh').onclick=()=>openPicker(true);
$('pkSpeed').onchange=updateCount;
$('pkAll').onclick=()=>{picked=new Set(courses.map(cid));pickList();};
$('pkNone').onclick=()=>{picked.clear();pickList();};
$('pkTodo').onclick=()=>{picked=new Set(courses.filter(c=>c.last?.pending).map(cid));pickList();};
$('pkList').onchange=ev=>{
  if(ev.target.checked)picked.add(ev.target.value);
  else picked.delete(ev.target.value);
  updateCount();
};
$('pkSave').onclick=async()=>{
  if(!picked.size || !pickerReady) return;
  $('pkSave').disabled=true;
  const ids=picked.size===courses.length?[]:Array.from(picked);
  if (await scan({course_ids:ids,speed:$('pkSpeed').value})) $('picker').close();
  else updateCount();
};
$('auto').onchange=async()=>{
  const checked=$('auto').checked;
  try{await api('preferences',{auto_sync:checked}); appState.auto_sync=checked;}
  catch(err){$('setError').textContent=err.message;$('auto').checked=!checked;}
};
$('btnUnblock').onclick=()=>{$('settings').close();verifyNow();};
let surveyID=0;
async function survey() {
  const id=++surveyID;
  $('clGo').disabled=true;
  $('clHint').textContent='';
  try{
    const d=await api('clean/survey?optional='+Number($('clOpt').checked));
    if(id!==surveyID) return;
    $('clSize').textContent='可释放约 '+d.total_mb+' MB';
    $('clList').textContent=d.items.map(it=>it.path+'　'+it.size_mb+' MB').join('\n')||'暂无可清理的缓存';
    $('clGo').textContent=appState.clean_pending?'取消清理':'退出时清理';
    $('clGo').disabled=!appState.clean_pending && !d.items.length;
  }catch(err){$('clHint').textContent=err.message;}
}
$('btnClean').onclick=()=>{
  $('settings').close();
  $('cleaner').showModal();
  $('clOpt').checked=false;
  survey();
};
$('clOpt').onchange=survey;
$('clGo').onclick=async()=>{
  const cancel=!!appState.clean_pending;
  try {
    await api('clean-cache',{include_optional:$('clOpt').checked,cancel});
    $('cleaner').close();
    toast(cancel?'已取消清理。':'退出时会清理缓存，退出前可以取消。');
    schedule();
  } catch(err){$('clHint').textContent=err.message;}
};

refresh();
