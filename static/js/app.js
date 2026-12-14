/* Extracted from templates; keep behavior identical to the previous inline scripts. */
window.HLMNotice=function(msg,level){
  const box=document.getElementById('liveFeedback');
  if(!box||!msg) return;
  const alert=document.createElement('div');
  alert.className=`alert alert-${level||'info'} alert-dismissible fade show`;
  alert.setAttribute('role','alert');
  const text=document.createElement('span');
  text.textContent=String(msg);
  alert.appendChild(text);
  const closeBtn=document.createElement('button');
  closeBtn.type='button';
  closeBtn.className='btn-close';
  closeBtn.setAttribute('data-bs-dismiss','alert');
  closeBtn.setAttribute('aria-label','关闭');
  alert.appendChild(closeBtn);
  box.appendChild(alert);
  window.setTimeout(()=>{
    if(!alert || !box.contains(alert)) return;
    alert.classList.remove('show');
    setTimeout(()=>{if(box.contains(alert)) alert.remove();},280);
  },5000);
};


window.HLMHelpToggleBind=function(){
  document.querySelectorAll('[data-help-target]').forEach((btn)=>{
    if(btn.dataset.helpBound==='1') return;
    btn.dataset.helpBound='1';
    btn.addEventListener('click', ()=>{
      const id=btn.getAttribute('data-help-target');
      const panel=id?document.getElementById(id):null;
      if(!panel) return;
      const hidden=panel.classList.toggle('d-none');
      btn.setAttribute('aria-expanded', hidden ? 'false' : 'true');
      const label=btn.querySelector('.help-toggle-label');
      if(label) label.textContent = hidden ? '页面说明' : '收起说明';
    });
  });
};

window.HLMCopyBind=function(){
  document.querySelectorAll('.js-copy-btn').forEach((btn)=>{
    if(btn.dataset.copyBound==='1') return;
    btn.dataset.copyBound='1';
    btn.addEventListener('click', async ()=>{
      const text=btn.getAttribute('data-copy-text') || '';
      if(!text) return;
      try{
        if(navigator.clipboard && navigator.clipboard.writeText){
          await navigator.clipboard.writeText(text);
        }else{
          const ta=document.createElement('textarea');
          ta.value=text;
          ta.setAttribute('readonly','readonly');
          ta.style.position='fixed';
          ta.style.left='-9999px';
          document.body.appendChild(ta);
          ta.select();
          document.execCommand('copy');
          ta.remove();
        }
        window.HLMNotice && window.HLMNotice('已复制到剪贴板','success');
      }catch(_){
        window.HLMNotice && window.HLMNotice('复制失败，请手动复制','warning');
      }
    });
  });
};

window.HLMConfirm=function(message){
  return new Promise((resolve)=>{
    const modalEl=document.getElementById('hlmConfirmModal');
    if(!modalEl || !window.bootstrap){
      resolve(window.confirm(message||'确认执行该操作？'));
      return;
    }
    const msgEl=modalEl.querySelector('[data-confirm-message]');
    if(msgEl) msgEl.textContent=String(message||'确认执行该操作？');
    const okBtn=modalEl.querySelector('[data-confirm-accept]');
    const inst=bootstrap.Modal.getOrCreateInstance(modalEl);
    let settled=false;
    const cleanup=()=>{
      if(okBtn) okBtn.removeEventListener('click', onOk);
      modalEl.removeEventListener('hidden.bs.modal', onHidden);
    };
    const onOk=()=>{ settled=true; cleanup(); inst.hide(); resolve(true); };
    const onHidden=()=>{ cleanup(); if(!settled) resolve(false); };
    if(okBtn) okBtn.addEventListener('click', onOk);
    modalEl.addEventListener('hidden.bs.modal', onHidden);
    inst.show();
  });
};

document.addEventListener('submit', (e)=>{
  const form=e.target;
  if(!form || !form.matches || !form.matches('form')) return;
  if(form.classList.contains('js-ajax-form')) return;
  if(form.dataset.hlmConfirmed==='1'){ delete form.dataset.hlmConfirmed; return; }
  const submitter=e.submitter;
  const msg=form.getAttribute('data-confirm') || (submitter && submitter.getAttribute('data-confirm'));
  if(!msg) return;
  e.preventDefault();
  window.HLMConfirm(msg).then((ok)=>{
    if(!ok) return;
    form.dataset.hlmConfirmed='1';
    try{
      if(typeof form.requestSubmit==='function'){ submitter ? form.requestSubmit(submitter) : form.requestSubmit(); }
      else { form.submit(); }
    }catch(_){ form.submit(); }
  });
}, true);

document.body.addEventListener('htmx:beforeSwap', function(evt){
  var target = evt.detail && evt.detail.target;
  if(!target || target.id !== 'jobsPanel') return;
  var details = target.querySelector('.job-history');
  window.__hlmJobsHistoryOpen = !!(details && details.open);
});
document.body.addEventListener('htmx:afterSwap', function(evt){
  var target = evt.detail && evt.detail.target;
  if(!target || target.id !== 'jobsPanel') return;
  var details = target.querySelector('.job-history');
  if(details && window.__hlmJobsHistoryOpen) details.open = true;
});

document.body.addEventListener('htmx:confirm', function(evt){
  if(!evt.detail || !evt.detail.question) return;
  evt.preventDefault();
  window.HLMConfirm(evt.detail.question).then(function(ok){
    if(ok && typeof evt.detail.issueRequest === 'function') evt.detail.issueRequest(true);
  });
});

window.HLMAjax={
  withState(action){
    try{
      const url=new URL(action, window.location.origin);
      if(url.origin!==window.location.origin) return action;
      const current=new URLSearchParams(window.location.search);
      current.forEach((value,key)=>{ if(!url.searchParams.has(key)) url.searchParams.set(key,value); });
      return url.pathname + (url.search || '') + (url.hash || '');
    }catch(_){ return action; }
  },
  replacePanel(targetId, html){
    const panel=document.getElementById(targetId);
    if(!panel) return false;
    const active=document.activeElement;
    const hadFocus=!!(active && panel.contains(active));
    const activeId=active && active.id ? active.id : '';
    const activeName=active && active.getAttribute ? (active.getAttribute('name')||'') : '';
    panel.innerHTML=html;
    document.querySelectorAll('.modal.show').forEach((m)=>{const inst=bootstrap.Modal.getInstance(m);if(inst){inst.hide();}});
    document.querySelectorAll('.modal-backdrop').forEach((b)=>b.remove());
    document.body.classList.remove('modal-open');
    document.body.style.removeProperty('padding-right');
    document.querySelectorAll('.modal form.js-ajax-form').forEach((f)=>{ if(f.hasAttribute('data-keep-values')) return; try{f.reset&&f.reset();}catch(_){}});
    window.HLMAjax.bind();window.HLMAjax.bindFilters&&window.HLMAjax.bindFilters();if(window.HLMProcessStatus) window.HLMProcessStatus.reapply();if(window.HLMSyncAria) window.HLMSyncAria();if(window.HLMEnhanceSwitches) window.HLMEnhanceSwitches();if(window.HLMEnhanceNotifiers) window.HLMEnhanceNotifiers();if(window.bindCronPreview) window.bindCronPreview();if(window.initCronEditModal) window.initCronEditModal();if(window.bindMappingPanel) window.bindMappingPanel();if(window.bindLogMsgToggles) window.bindLogMsgToggles();if(window.HLMHelpToggleBind) window.HLMHelpToggleBind();if(window.HLMCopyBind) window.HLMCopyBind();if(window.HLMInitTooltips) window.HLMInitTooltips();
    if(hadFocus){
      let target=null;
      if(activeId) target=document.getElementById(activeId);
      if(!target && activeName) target=panel.querySelector('[name="'+activeName+'"]');
      if(!target) target=panel.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
      if(target && typeof target.focus==='function') target.focus({preventScroll:true});
    }
    return true;
  },
  refreshPanel(targetId){
    if(!targetId) return;
    fetch(window.location.pathname + window.location.search, {headers:{'X-Requested-With':'XMLHttpRequest'}})
      .then((res)=>res.text())
      .then((text)=>{
        const doc=new DOMParser().parseFromString(text,'text/html');
        const newer=doc.getElementById(targetId);
        if(newer) window.HLMAjax.replacePanel(targetId, newer.innerHTML);
      })
      .catch(()=>{});
  },
  pollJob(jobId, targetId, intervalMs){
    let attempts=0;
    const maxAttempts=90;
    const tick=async()=>{
      attempts+=1;
      let terminal=false;
      try{
        const res=await fetch(`/api/v1/jobs/${jobId}`, {headers:{'X-Requested-With':'XMLHttpRequest'}});
        const data=res.ok?await res.json():null;
        const job=data&&data.job;
        if(job && ['success','failed','cancelled'].includes(job.status)){
          terminal=true;
          if(targetId) window.HLMAjax.refreshPanel(targetId);
          if(job.message) window.HLMNotice && window.HLMNotice(job.message, job.status==='success'?'success':'danger');
        }
      }catch(_){}
      if(!terminal && attempts<maxAttempts){
        window.setTimeout(tick, Math.max(1500, intervalMs||3000));
      } else if(!terminal && targetId){
        window.HLMAjax.refreshPanel(targetId);
      }
    };
    window.setTimeout(tick, Math.max(1500, intervalMs||3000));
  },
  pollJobs(jobIds, targetId, intervalMs){
    const ids=(jobIds||[]).map((id)=>parseInt(id,10)).filter((id)=>id>0);
    if(!ids.length) return;
    let attempts=0;
    const maxAttempts=120;
    const tick=async()=>{
      attempts+=1;
      let terminal=true;
      let failed=0;
      let finished=0;
      try{
        const res=await fetch(`/api/v1/jobs/status?ids=${encodeURIComponent(ids.join(','))}`, {headers:{'X-Requested-With':'XMLHttpRequest'}});
        const data=res.ok?await res.json():null;
        const byId=new Map(((data&&data.jobs)||[]).map((job)=>[Number(job.id), job]));
        ids.forEach((id)=>{
          const job=byId.get(Number(id));
          if(!job || !['success','failed','cancelled'].includes(job.status)){ terminal=false; return; }
          finished+=1;
          if(job.status!=='success') failed+=1;
        });
      }catch(_){ terminal=false; }
      if(terminal){
        if(targetId) window.HLMAjax.refreshPanel(targetId);
        const msg=failed?`批量重试完成：成功 ${finished-failed} 条，失败 ${failed} 条`:`批量重试完成：${finished} 条`;
        window.HLMNotice && window.HLMNotice(msg, failed?'warning':'success');
        return;
      }
      if(attempts<maxAttempts){
        window.setTimeout(tick, Math.max(2000, intervalMs||5000));
      } else {
        if(targetId) window.HLMAjax.refreshPanel(targetId);
        window.HLMNotice && window.HLMNotice('批量任务仍在执行，请稍后刷新映射列表','info');
      }
    };
    window.setTimeout(tick, Math.max(2000, intervalMs||5000));
  },
  bind(){

    document.querySelectorAll('form.js-ajax-form button[type="submit"],form.js-ajax-form button:not([type])').forEach((btn)=>{
      if(btn.dataset.boundClick==='1') return;
      btn.dataset.boundClick='1';
      btn.addEventListener('click', ()=>{ if(btn.form){ btn.form.__lastSubmitter = btn; } });
    });

    document.querySelectorAll('.js-ajax-form').forEach((form)=>{
      if(form.dataset.bound==='1') return;
      form.dataset.bound='1';
      form.addEventListener('submit', async (e)=>{
        e.preventDefault();
        const submitter=e.submitter || form.__lastSubmitter || form.querySelector('button[type="submit"],button:not([type])');
        const formActionAttr=(typeof form.getAttribute==='function' ? form.getAttribute('action') : '') || '';
        const formMethodAttr=(typeof form.getAttribute==='function' ? form.getAttribute('method') : '') || '';
        const rawAction=(submitter && submitter.getAttribute('formaction')) || formActionAttr || (typeof form.action==='string' ? form.action : window.location.pathname);
        const action=form.getAttribute('data-preserve-state')==='false' ? rawAction : window.HLMAjax.withState(rawAction);
        const method=((submitter && submitter.getAttribute('formmethod')) || formMethodAttr || (typeof form.method==='string' ? form.method : 'POST') || 'POST').toUpperCase();
        const confirmMsg=form.getAttribute('data-confirm') || (submitter && submitter.getAttribute('data-confirm'));
        if(confirmMsg && !(await window.HLMConfirm(confirmMsg))) return;
        const btn=submitter;
        const old=btn?btn.textContent:'';
        if(btn){btn.disabled=true;btn.textContent='处理中...';}
        try{
          const res=await fetch(action,{method:method,headers:{'X-Requested-With':'XMLHttpRequest'},body:new FormData(form)});
          const ctype=(res.headers.get('content-type')||'').toLowerCase();
          let data=null;
          if(ctype.includes('application/json')){
            data=await res.json();
          }else{
            const text=await res.text();
            const short=text ? text.slice(0,120).replace(/\s+/g,' ') : '';
            throw new Error(`NON_JSON_${res.status}:${short}`);
          }
          window.HLMNotice(data.message|| (data.ok ? '操作已完成' : '操作未完成，请检查后重试'), data.ok ? 'success' : 'danger');
          const panelApplied = (data.target && data.html) ? window.HLMAjax.replacePanel(data.target, data.html) : false;
          if(Array.isArray(data.job_ids) && data.job_ids.length){
            window.HLMAjax.pollJobs(data.job_ids, data.target||'', data.refresh_after_ms);
          } else if(data.job_id){
            window.HLMAjax.pollJob(data.job_id, data.target||'', data.refresh_after_ms);
          }
          if(!res.ok||!data.ok){return;}
          if(submitter && submitter.hasAttribute('data-process-control')){
            window.setTimeout(()=>{ window.HLMProcessStatus && window.HLMProcessStatus.refresh(); }, 3000);
          }
          if(!panelApplied){
            const refreshOnSuccess = (submitter && submitter.getAttribute('data-refresh-on-success')) || form.getAttribute('data-refresh-on-success');
            if (String(refreshOnSuccess || '').toLowerCase() === 'true') {
              window.location.reload();
            }
          }
        }catch(err){
          const msg=(err&&err.message&&String(err.message).startsWith('NON_JSON_'))
            ? '请求失败：服务器返回异常响应，请稍后重试或查看系统日志'
            : '网络异常：请检查网络连接后重试';
          window.HLMNotice(msg,'danger');
        }
        finally{if(btn){btn.disabled=false;btn.textContent=old;}}
      });
    });
  }
};

window.HLMAjax.bindFilters=function(){
  document.querySelectorAll('form.js-ajax-filter').forEach((form)=>{
    if(form.dataset.filterBound==='1') return;
    form.dataset.filterBound='1';
    form.addEventListener('submit', async (e)=>{
      e.preventDefault();
      const targetId=form.getAttribute('data-target');
      const target=document.getElementById(targetId||'');
      if(!target) return form.submit();
      const btn=form.querySelector('button[type="submit"],button:not([type])');
      const old=btn?btn.textContent:'';
      if(btn){btn.disabled=true;btn.textContent='筛选中...';}
      try{
        const qs=new URLSearchParams(new FormData(form)).toString();
        const filterAction=(typeof form.getAttribute==='function' ? form.getAttribute('action') : '') || (typeof form.action==='string' ? form.action : window.location.pathname);
        const nextUrl=filterAction + (qs ? ('?' + qs) : '');
        const res=await fetch(nextUrl, {headers:{'X-Requested-With':'XMLHttpRequest'}});
        const text=await res.text();
        const doc=new DOMParser().parseFromString(text,'text/html');
        const newer=doc.getElementById(targetId);
        if(newer){
          target.innerHTML=newer.innerHTML;
          try{ window.history.replaceState(null,'',nextUrl); }catch(_){ }
          window.HLMAjax.bind();
          window.HLMAjax.bindFilters();
          if(window.HLMProcessStatus) window.HLMProcessStatus.reapply();
          if(window.HLMEnhanceSwitches) window.HLMEnhanceSwitches();if(window.HLMEnhanceNotifiers) window.HLMEnhanceNotifiers();
          if(window.bindCronPreview) window.bindCronPreview();
          if(window.initCronEditModal) window.initCronEditModal();
          if(window.bindMappingPanel) window.bindMappingPanel();if(window.bindLogMsgToggles) window.bindLogMsgToggles();if(window.HLMHelpToggleBind) window.HLMHelpToggleBind();if(window.HLMCopyBind) window.HLMCopyBind();if(window.HLMInitTooltips) window.HLMInitTooltips();
          window.HLMNotice && window.HLMNotice('筛选已更新','success');
        }
      }catch(_){window.HLMNotice && window.HLMNotice('筛选失败，请稍后重试','danger');}
      finally{if(btn){btn.disabled=false;btn.textContent=old;}}
    });
  });
};

window.HLMTheme={
  current(){return document.documentElement.dataset.theme || 'light';},
  apply(theme){document.documentElement.dataset.theme=theme;try{localStorage.setItem('hlm-theme',theme);}catch(e){} const btn=document.getElementById('themeToggle'); if(btn){btn.setAttribute('aria-pressed',theme==='dark'?'true':'false');btn.setAttribute('title',theme==='dark'?'当前为深色主题，点击切换为浅色':'当前为浅色主题，点击切换为深色');} const label=document.getElementById('themeToggleLabel'); if(label) label.textContent='切换主题';},
  toggle(){this.apply(this.current()==='dark'?'light':'dark');}
};
window.HLMSyncAria=function(){
  document.querySelectorAll('.nav-link.active, .hub-tab.active').forEach(function(el){ el.setAttribute('aria-current','page'); });
  document.querySelectorAll('.nav-link:not(.active), .hub-tab:not(.active)').forEach(function(el){ el.removeAttribute('aria-current'); });
};

window.HLMEnhanceSwitches=function(root){
  (root || document).querySelectorAll('select.form-select[name]').forEach(function(sel){
    if(sel.dataset.switchEnhanced==='1') return;
    var options=[].slice.call(sel.options || []);
    if(options.length!==2) return;
    var values=options.map(function(o){return o.value;}).sort().join(',');
    if(values!=='false,true') return;
    var wrapper=sel.closest('.section-subcard') || sel.parentElement;
    if(!wrapper) return;
    var labelEl=wrapper.querySelector('label.form-label');
    var labelText=labelEl ? labelEl.textContent.trim() : (sel.getAttribute('name') || '开关');
    sel.dataset.switchEnhanced='1';
    sel.classList.add('d-none');
    wrapper.classList.add('setting-row');

    var main=document.createElement('div');
    main.className='setting-main';
    if(labelEl){ labelEl.classList.add('setting-label'); main.appendChild(labelEl); }
    wrapper.querySelectorAll('.form-text').forEach(function(el){
      if(main.contains(el)) return;
      el.classList.add('setting-help');
      main.appendChild(el);
    });

    var trueOpt=options.filter(function(o){return o.value==='true';})[0] || {};
    var falseOpt=options.filter(function(o){return o.value==='false';})[0] || {};
    var trueText=(trueOpt.textContent || '启用').trim();
    var falseText=(falseOpt.textContent || '禁用').trim();
    var standard=['启用','禁用','开启','关闭','是','否','开','关'];
    var state=null;
    if(standard.indexOf(trueText)===-1 || standard.indexOf(falseText)===-1){
      state=document.createElement('div');
      state.className='setting-state';
      main.appendChild(state);
    }

    var label=document.createElement('label');
    label.className='switch';
    var input=document.createElement('input');
    input.type='checkbox'; input.className='switch-input'; input.setAttribute('role','switch');
    input.checked=sel.value==='true';
    if(labelText) input.setAttribute('aria-label', labelText);
    var track=document.createElement('span'); track.className='switch-track'; track.setAttribute('aria-hidden','true');
    var thumb=document.createElement('span'); thumb.className='switch-thumb'; track.appendChild(thumb);
    function updateState(){ if(state) state.textContent=input.checked ? trueText : falseText; }
    input.addEventListener('change', function(){
      sel.value=input.checked ? 'true' : 'false';
      updateState();
      sel.dispatchEvent(new Event('change',{bubbles:true}));
    });
    updateState();
    label.appendChild(input); label.appendChild(track);
    wrapper.insertBefore(main, sel);
    wrapper.insertBefore(label, sel);
  });
};

window.HLMProcessStatus={
  _timer:null,
  _last:null,
  _hasTargets(){
    return !!document.querySelector('[data-process-badge], [data-process-meta], [data-process-control]');
  },
  _apply(data){
    const embedded=!!data.embedded;
    const apply=(name,info)=>{
      const badge=document.querySelector(`[data-process-badge="${name}"]`);
      if(badge){
        let text='检查中', cls='text-bg-secondary';
        if(info.desired==='stopped'){ text='已停止'; cls='text-bg-secondary'; }
        else if(info.online){ text='在线'; cls='text-bg-success'; }
        else if(['starting','stopping'].includes(info.manager_state)){ text=info.manager_state==='starting'?'启动中':'停止中'; cls='text-bg-warning'; }
        else { text='离线'; cls='text-bg-danger'; }
        badge.textContent=text;
        badge.classList.remove('text-bg-success','text-bg-secondary','text-bg-danger','text-bg-warning');
        badge.classList.add(cls);
        badge.title=`${name} ${info.desired} / ${info.manager_state}`;
      }
      document.querySelectorAll(`[data-process-meta="${name}"]`).forEach((el)=>{
        const age=info.age_seconds===null?'-':`${info.age_seconds}s`;
        const pid=info.pid||'-';
        const err=info.manager_error?` | 错误：${info.manager_error}`:'';
        el.textContent=`最后心跳 ${age} 前 | PID ${pid} | 状态 ${info.manager_state}${err}`;
      });
      document.querySelectorAll(`[data-process-control="${name}"]`).forEach((el)=>{
        const external=info.manager_state==='external';
        el.disabled=!embedded||external;
        el.title=!embedded?'当前为外部服务模式，请使用 Compose 管理':(external?'检测到外部服务进程，请使用 Compose 管理':'');
      });
    };
    apply('worker', data.worker||{});
    apply('scheduler', data.scheduler||{});
    const workerOnline=!!(data.worker&&data.worker.online&&data.worker.desired!=='stopped');
    document.querySelectorAll('[data-process-requires="worker"]').forEach((el)=>{
      el.disabled=!workerOnline;
      el.title=workerOnline?'':'Worker 离线或已停止，无法批量重试';
    });
  },
  reapply(){
    if(this._last) this._apply(this._last);
    else this.refresh();
  },
  refresh(){
    if(document.hidden) return;
    if(!this._hasTargets()) return;
    fetch('/api/runtime/processes',{headers:{'X-Requested-With':'XMLHttpRequest'}})
      .then((res)=>res.ok?res.json():null)
      .then((data)=>{
        if(!data||!data.ok) return;
        this._last=data;
        this._apply(data);
      })
      .catch(()=>{});
  },
  start(){
    this.refresh();
    // 仅设置页（有控制/心跳信息）持续轮询；其它页面只取一次并按缓存复用。
    const needsLive=!!document.querySelector('[data-process-control], [data-process-meta]');
    if(needsLive && !this._timer) this._timer=window.setInterval(()=>this.refresh(),15000);
  }
};
window.addEventListener('DOMContentLoaded',()=>{
  window.HLMTheme.apply(window.HLMTheme.current());
  const toggle=document.getElementById('themeToggle');
  if(toggle) toggle.addEventListener('click',()=>window.HLMTheme.toggle());
  window.HLMAjax.bind();window.HLMAjax.bindFilters();if(window.HLMSyncAria) window.HLMSyncAria();if(window.HLMEnhanceSwitches) window.HLMEnhanceSwitches();if(window.HLMHelpToggleBind) window.HLMHelpToggleBind();if(window.HLMCopyBind) window.HLMCopyBind();
  window.HLMProcessStatus.start();
});
window.HLMInitTooltips=function(){
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((el)=>{
    if(el.dataset.tooltipBound==='1') return;
    el.dataset.tooltipBound='1';
    const title=el.getAttribute('title')||'';
    if(title && !el.getAttribute('aria-label')) el.setAttribute('aria-label', title);
    const tag=(el.tagName||'').toLowerCase();
    if(!el.hasAttribute('tabindex') && !['a','button','input','select','textarea'].includes(tag)){
      el.setAttribute('tabindex','0');
    }
    try{ new bootstrap.Tooltip(el); }catch(_){}
  });
};
window.addEventListener('DOMContentLoaded',()=>{ window.HLMInitTooltips(); });
