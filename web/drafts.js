'use strict';

const draftDialog=$('draftDialog');
const recentDrafts=new Map();
let activeDraft=null, previewTimer, chatTimer;

function draftError(message='') {
  $('draftError').textContent=message;
  $('draftError').hidden=!message;
}
function draftStatus(text='', running=false) {
  $('draftChat').hidden=!text;
  $('draftChatText').textContent=text;
  $('draftStop').hidden=!running;
}
function updateDraftButtons() {
  const d=activeDraft;
  const busy=!d?.ready || d.filling;
  for (const id of ['draftAsk','draftSite','draftOpen']) $(id).disabled=busy || !!d?.job;
  for (const id of ['draftShow','draftCopy','draftReply','draftClear']) $(id).disabled=busy;
  const n=$('draftRows').querySelectorAll('input:checked').length;
  $('draftApply').disabled=busy || !n || !!d?.filled;
  $('draftApply').textContent=d?.filling?'正在打开作业…':d?.filled?'已处理，请到学习通核对':
    '填入学习通'+(n?' · '+n+' 题':'');
  $('draftClear').hidden=!$('draftReply').value;
}
function refreshSite() {
  $('draftAsk').textContent='发给 '+$('draftSite').selectedOptions[0].textContent;
}
$('draftSite').onchange=()=>{
  refreshSite();
  try {localStorage.setItem('draftSite',$('draftSite').value);} catch {}
};
$('draftShow').onclick=()=>{
  const show=$('draftPrompt').hidden;
  $('draftPrompt').hidden=!show;
  $('draftShow').setAttribute('aria-expanded',String(show));
  $('draftShow').textContent=show?'收起提问内容':'预览提问内容';
};

async function openDraft(task) {
  if (draftDialog.open) return;
  const d={ref:{course_id:String(task.course_id),work_id:String(task.work_id)},seq:0};
  activeDraft=d;
  $('draftName').textContent=task.title;
  $('draftReply').value='';
  $('draftPrompt').value='';
  $('draftPrompt').hidden=true;
  $('draftShow').textContent='预览提问内容';
  $('draftShow').setAttribute('aria-expanded','false');
  $('draftCount').textContent='正在准备题目…';
  $('draftRows').replaceChildren();
  $('draftSummary').hidden=$('draftReport').hidden=true;
  draftError();
  draftStatus();
  try {
    const previous=localStorage.getItem('draftSite');
    if ([...$('draftSite').options].some(o=>o.value===previous)) $('draftSite').value=previous;
  } catch {}
  refreshSite();
  updateDraftButtons();
  draftDialog.showModal();
  draftDialog.querySelector('.dialog-body').scrollTop=0;
  try {
    const data=await api('draft/prepare', d.ref);
    if (activeDraft!==d) return;
    d.ready=true;
    d.ref.sheet=data.sheet;
    $('draftPrompt').value=data.prompt;
    $('draftCount').textContent=(data.total-data.skipped)+' 题'+(data.skipped?'，另有 '+data.skipped+' 题需手动处理':'');
    $('draftReply').value=recentDrafts.get(data.sheet)||'';
    updateDraftButtons();
    if ($('draftReply').value) previewDraft();
  } catch(err) {
    if (activeDraft===d) {
      $('draftCount').textContent='未能生成草稿';
      draftError(err.message);
    }
  }
}

function renderAnswers(items) {
  const rows=document.createDocumentFragment();
  for (const item of items) {
    const row=document.createElement('div');
    row.className='draft-item'+(item.reason?' skipped':'');
    const label=document.createElement('label');
    const box=document.createElement('input');
    box.type='checkbox';
    box.checked=!item.reason;
    box.disabled=!!item.reason;
    box.dataset.n=String(item.n);
    const title=document.createElement('b');
    title.textContent='Q'+item.n+' · '+item.kind;
    const desc=document.createElement('span');
    desc.textContent=desc.title=item.label;
    label.append(box,title,desc);
    row.append(label);
    if (item.reason) {
      const hint=document.createElement('small');
      hint.textContent='已跳过　'+item.reason;
      row.append(hint);
    } else {
      const answer=document.createElement('textarea');
      answer.setAttribute('aria-label','Q'+item.n+' 答案');
      answer.spellcheck=false;
      answer.rows=Math.min(10,Math.max(1,item.value.split('\n').length,Math.ceil(item.value.length/44)));
      answer.value=item.value;
      if (item.kind==='代码题') answer.className='mono';
      row.append(answer);
      if (Object.keys(item.options || {}).length) {
        const selected=document.createElement('small');
        selected.className='draft-options';
        const describe=()=>{
          selected.textContent=[...answer.value.toUpperCase()].map(k=>item.options[k]).filter(Boolean).join('　');
        };
        answer.oninput=describe;
        describe();
        row.append(selected);
      }
      box.onchange=()=>{answer.disabled=!box.checked;updateDraftButtons();};
    }
    rows.append(row);
  }
  $('draftRows').replaceChildren(rows);
  const count=items.filter(item=>!item.reason).length;
  $('draftSummary').hidden=false;
  $('draftSummary').textContent='已匹配 '+count+' / '+items.length+' 题'+
    (count?'　可以修改答案，取消勾选的题不会填入。':'　请检查回复格式。');
  updateDraftButtons();
}

function previewDraft() {
  const d=activeDraft;
  if (!d?.ready || d.filling) return;
  const seq=++d.seq, text=$('draftReply').value;
  clearTimeout(previewTimer);
  $('draftRows').replaceChildren();
  $('draftSummary').hidden=$('draftReport').hidden=true;
  d.filled=false;
  draftError();
  updateDraftButtons();
  if (!text.trim()) {
    recentDrafts.delete(d.ref.sheet);
    return;
  }
  if (text.length<=400000) recentDrafts.set(d.ref.sheet,text);
  previewTimer=setTimeout(async()=>{
    try {
      const data=await api('draft/preview',{...d.ref,text});
      if (activeDraft===d && seq===d.seq) renderAnswers(data.items);
    } catch(err) {
      if (activeDraft===d && seq===d.seq) draftError(err.message);
    }
  },220);
}
$('draftReply').oninput=previewDraft;
$('draftClear').onclick=()=>{
  $('draftReply').value='';
  previewDraft();
  $('draftReply').focus();
};

async function copyPrompt(open) {
  const d=activeDraft, provider=$('draftSite').value;
  try {
    await navigator.clipboard.writeText($('draftPrompt').value);
  } catch {
    if (activeDraft!==d) return;
    if ($('draftPrompt').hidden) $('draftShow').click();
    $('draftPrompt').select();
    draftStatus('请按 Ctrl + C 复制选中的提问内容。',!!d.job);
    return;
  }
  if (activeDraft!==d) return;
  if (open) {
    try {
      const sites=await api('ai-sites');
      await api('open-url',{url:sites[provider].url});
    } catch(err) {draftStatus('已复制。'+err.message);return;}
  }
  if (!d.job) draftStatus('已复制题目和提示词。到 AI 窗口按 Ctrl + V 发送，再把完整回复粘贴到下方。');
  $('draftReply').focus();
}
$('draftOpen').onclick=()=>copyPrompt(true);
$('draftCopy').onclick=()=>copyPrompt(false);

function stopChat(d) {
  if (!d?.job) return;
  const request_id=d.job;
  d.job=null;
  clearTimeout(chatTimer);
  api('draft/stop',{request_id}).catch(()=>{});
}
$('draftStop').onclick=()=>{
  stopChat(activeDraft);
  draftStatus('已停止自动提问。');
  updateDraftButtons();
};
async function pollChat(d, job) {
  if (activeDraft!==d || d.job!==job) return;
  try {
    const state=await api('draft/status',{request_id:job});
    if (activeDraft!==d || d.job!==job) return;
    const finished=state.finished || state.phase==='ready';
    draftStatus(state.message,!finished);
    if (state.reply && state.phase==='ready') {
      if ($('draftReply').value.trim()) {
        draftStatus('已经收到新回复。保留了你输入的内容，点这里可换成新回复。');
        const use=document.createElement('button');
        use.textContent='使用新回复';
        use.onclick=()=>{
          $('draftReply').value=state.reply;
          previewDraft();
          draftStatus('已换成新回复。');
        };
        $('draftChatText').append(use);
      } else {
        $('draftReply').value=state.reply;
        previewDraft();
      }
    }
    if (finished) {d.job=null;updateDraftButtons();return;}
    chatTimer=setTimeout(()=>pollChat(d,job),900);
  } catch(err) {
    if (activeDraft!==d || d.job!==job) return;
    stopChat(d);
    draftStatus(err.message);
    updateDraftButtons();
  }
}
$('draftAsk').onclick=async()=>{
  const d=activeDraft, job=crypto.randomUUID();
  if (!d || d.job) return;
  d.job=job;
  updateDraftButtons();
  draftStatus('正在打开独立的聊天窗口…',true);
  try {
    await api('draft/ask',{...d.ref,provider:$('draftSite').value,request_id:job});
    if (activeDraft!==d || d.job!==job) {
      await api('draft/stop',{request_id:job});
      return;
    }
    pollChat(d,job);
  } catch(err) {
    if (activeDraft===d && d.job===job) {
      d.job=null;
      draftStatus(err.message);
      updateDraftButtons();
    }
  }
};

$('draftApply').onclick=async()=>{
  const d=activeDraft;
  if (!d?.ready || d.filling || d.filled) return;
  const answers=[...$('draftRows').querySelectorAll('input:checked')].map(box=>({
    n:Number(box.dataset.n),value:box.closest('.draft-item').querySelector('textarea').value
  }));
  if (!answers.length) return;
  d.filling=true;
  draftError();
  updateDraftButtons();
  $('draftRows').inert=true;
  try {
    if (appState.operation==='scan' && appState.scan_reason==='auto') await api('scan/interrupt-auto',{});
    const info=await api('draft/fill',{...d.ref,answers});
    if (activeDraft!==d) return;
    d.filled=true;
    const missing=info.report.filter(r=>r.reason);
    const summary='已填入 '+info.filled+' / '+answers.length+' 题，未提交。请在学习通窗口检查。';
    $('draftReport').textContent=[summary,...missing.map(r=>'Q'+r.n+'　'+r.reason)].join('\n');
    $('draftReport').hidden=false;
    $('draftReport').className='notice'+(missing.length?' warn':'');
    $('draftReport').scrollIntoView({block:'nearest'});
  } catch(err) {
    if (activeDraft===d) {
      draftError(err.message);
      $('draftError').scrollIntoView({block:'nearest'});
    }
  } finally {
    if (activeDraft===d) {
      d.filling=false;
      $('draftRows').inert=false;
      updateDraftButtons();
    }
    schedule();
  }
};
draftDialog.addEventListener('close',()=>{
  clearTimeout(previewTimer);
  stopChat(activeDraft);
  activeDraft=null;
  $('draftRows').inert=false;
  $('draftRows').replaceChildren();
  $('draftReply').value=$('draftPrompt').value='';
});
