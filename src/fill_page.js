// 此脚本只接收核对过的当前作业。只操作题目内的可见选项和编辑器。
({url, entries, ids}) => {
  const text = x => String(x ?? '').trim();
  const visible = el => !!el && el.isConnected && el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility === 'visible' && !el.closest('[hidden],[inert],[aria-disabled=true]');
  const used = '已有答案，已保留';
  const missing = '没有可用的作答框';
  const check = '请在网页核对';
  const stale = '作业页面已变化';
  function samePage() {
    return location.href === url && Object.entries(ids).every(([name, expected]) => {
      const fields = document.querySelectorAll('input#' + name);
      return !expected || fields.length === 0 ||
        (fields.length === 1 && (!text(fields[0].value) || fields[0].value === expected));
    });
  }

  function optionKey(s, kind) {
    const v = text(s).toUpperCase();
    if (kind === '判断') {
      if (['TRUE','正确','对','是','√'].includes(v)) return '对';
      if (['FALSE','错误','错','否','×'].includes(v)) return '错';
    }
    return v;
  }
  function selected(el) {
    return el.checked || el.getAttribute('aria-checked') === 'true' ||
      el.getAttribute('aria-selected') === 'true' ||
      !!el.querySelector('input:checked,.check_answer,.chosen,.selected,.active') ||
      [el,...el.querySelectorAll('[class*="num_option"]')].some(node=>
        /(^|\s)(?:checked|selected|active|check_answer|check_answer_dx|on|cur|current|choose)(\s|$)/i.test(node.className));
  }
  function choose(root, item) {
    const kind = item.kind;
    const stored = root.querySelectorAll('input[type=hidden]');
    const field = Array.from(stored).find(e => e.id==='answer'+item.qid || e.name==='answer'+item.qid);
    const rows = [...root.querySelectorAll('div.answerBg')];
    const choices = rows.length ? rows : [...root.querySelectorAll(kind === '多选' ?
      'input[type=checkbox]' : 'input[type=radio]')];
    if (!choices.length || choices.some(el=>!visible(el) || el.disabled)) return missing;
    if (text(field?.value) || choices.some(selected)) return used;
    const byKey = new Map();
    for (let index=0; index<choices.length; index++) {
      const el=choices[index];
      const span=el.querySelector('[class*="num_option"]');
      let value=span?.getAttribute('data') || span?.textContent || el.value;
      if (kind==='判断' && !['对','错'].includes(optionKey(value,kind))) {
        value=el.querySelector('.answer_p')?.textContent || el.closest('label')?.textContent;
      }
      if (el.matches('div.answerBg')) {
        const role=el.getAttribute('role');
        if (!span || (role && role!==(kind==='多选'?'checkbox':'radio')) ||
            (el.hasAttribute('qid') && el.getAttribute('qid')!==item.qid) ||
            el.closest('a,button') || el.querySelector('button,input[type=submit]')) return missing;
        const handler=el.getAttribute('onclick') || '';
        if (handler && !/^\s*(?:return\s+)?(?:addChoice|addMultipleChoice)\s*\(\s*this\s*\)\s*;?\s*$/.test(handler))
          return '选项控件已变化';
      } else if (el.type!=='radio' && el.type!=='checkbox') return missing;
      const key=optionKey(value,kind);
      if (!key || byKey.has(key)) return '选项不明确';
      byKey.set(key,el);
    }
    const wanted = kind==='判断' ? [item.answer] : [...item.answer];
    if (wanted.some(key=>!byKey.has(key))) return '没有对应选项';
    for (const key of wanted) {
      const el=byKey.get(key);
      if (!samePage() || !visible(el) || el.disabled) return check;
      if (!selected(el)) el.click();
    }
    const after = optionKey(field?.value,kind);
    const keys = [...byKey.keys()].filter(k=>selected(byKey.get(k)));
    const exact = actual=>actual.length===wanted.length && wanted.every(v=>actual.includes(v));
    if (after) return exact(kind==='判断'?[after]:[...after.replace(/[,，\s]/g,'')]) ? '' : check;
    return exact(keys) ? '' : check;
  }

  function setInput(el, value) {
    el.value=value;
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
    return el.value.replace(/\r\n/g,'\n')===value.replace(/\r\n/g,'\n');
  }
  function editable(el, value) {
    el.replaceChildren();
    value.split(/\r?\n/).forEach((line,i)=>{
      if (i) el.append(el.ownerDocument.createElement('br'));
      el.append(el.ownerDocument.createTextNode(line));
    });
    el.dispatchEvent(new Event('input',{bubbles:true}));
    el.dispatchEvent(new Event('change',{bubbles:true}));
    return !!text(el.textContent);
  }
  function typeAnswer(root,item) {
    const fields=[...root.querySelectorAll('textarea,input[type=text]')].filter(el=>
      !el.disabled && !el.readOnly && !el.classList.contains('code-editor') &&
      (el.id.startsWith('answer') || el.closest('.stem_answer,.stem_answer2') || !el.id));
    if (fields.some(el=>text(el.value) && !/^<p>(?:<br\s*\/?>|&nbsp;|\s)*<\/p>$/i.test(text(el.value)))) return used;
    const inputs=fields.filter(visible);
    const rich=[...root.querySelectorAll('.stem_answer [contenteditable=true],.stem_answer2 [contenteditable=true],.edui-editor [contenteditable=true]')]
      .filter(el=>visible(el) && el.isContentEditable && !el.parentElement.isContentEditable);
    for (const frame of root.querySelectorAll('.edui-editor-iframeholder iframe,iframe[id^="ueditor_"],.stem_answer iframe.edui-editor-iframe')) {
      if (!visible(frame)) continue;
      const body=frame.contentDocument?.body;
      if (body?.isContentEditable) rich.push(body);
    }
    const controls=[...inputs,...rich];
    if (!controls.length || (inputs.length && rich.length)) return missing;
    if (rich.some(el=>text(el.textContent) || el.querySelector('img,video,audio,table,object,svg'))) return used;
    const values=item.kind==='填空'?item.answer.split('||').map(text):[item.answer];
    if (values.length!==controls.length) return '作答框数量不符';
    if (inputs.some((el,i)=>el.maxLength>=0 && values[i].length>el.maxLength)) return '字数超过作答框限制';
    for (let i=0;i<controls.length;i++) {
      const el=controls[i];
      if (!samePage() || !el.isConnected) return check;
      if (inputs.length ? text(el.value) : text(el.textContent)) return used;
      if (!(inputs.length?setInput(el, values[i]):editable(el, values[i]))) return check;
    }
    return '';
  }

  function program(root,item) {
    const saved = [...root.querySelectorAll('input[type=hidden]')].find(el=>el.id==='answer'+item.qid);
    if (text(saved?.value)) return used;
    const source=root.querySelectorAll('textarea.code-editor');
    if (source.length!==1 || source[0].disabled || source[0].readOnly) return missing;
    const field=source[0];
    const mirrors=[...root.querySelectorAll('.CodeMirror')].filter(visible);
    const cm=mirrors.length===1?mirrors[0].CodeMirror:null;
    const norm=v=>text(v).replace(/\r\n/g,'\n');
    const blank=v=>!norm(v) || (item.template && norm(v)===norm(item.template));
    if (!blank(field.value)) return used;
    if (cm) {
      if (cm.getOption('readOnly')) return missing;
      if (!blank(cm.getValue())) return used;
      cm.setValue(item.answer);
      if (!setInput(field,item.answer)) return check;
      return norm(cm.getValue())===norm(item.answer)?'':check;
    }
    if (!visible(field) || mirrors.length) return '请手动粘贴到代码编辑器';
    return setInput(field,item.answer)?'':check;
  }

  const all=[...document.querySelectorAll('div.questionLi')];
  return entries.map(item=>{
    let reason = '';
    try {
      const matches=all.filter(e=>(e.getAttribute('data') || e.id.replace(/^question/,''))===item.qid);
      const root=matches[0];
      if (!samePage() || matches.length!==1) reason=stale;
      else if (!visible(root)) reason='题目当前不可见';
      else if (['单选','多选','判断'].includes(item.kind)) reason=choose(root,item);
      else if (item.kind==='代码题') reason=program(root,item);
      else if (['填空','简答','文本输入'].includes(item.kind)) reason=typeAnswer(root,item);
      else reason=missing;
    } catch {reason=check;}
    return {n:item.n,reason};
  });
}
