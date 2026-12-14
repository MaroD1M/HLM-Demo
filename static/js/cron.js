/* Extracted from templates; keep behavior identical to the previous inline scripts. */
function updateTargetField(){
  const typeEl=document.getElementById('task_type');
  const wrap=document.getElementById('target_wrap');
  const label=document.getElementById('target_label');
  const select=document.getElementById('target_id');
  if(!typeEl || !wrap || !label || !select) return;

  const t=String(typeEl.value || '');

  if(t==='batch_hardlink'){
    wrap.style.display='block';
    label.innerText='关联硬链接任务';
    select.required=true;
  }else{
    wrap.style.display='none';
    label.innerText='关联任务';
    select.required=false;
    select.value='';
  }
}

function explainCron(expr){
  const parts=(expr||'').trim().split(/\s+/);
  if(parts.length!==5){
    return '格式错误：请使用 5 段（分 时 日 月 周）';
  }
  const [minute,hour,day,month,dow]=parts;
  if(day==='*' && month==='*' && /^[0-6]$/.test(dow) && /^\d+$/.test(minute) && /^\d+$/.test(hour)){
    const mm=Number(minute), hh=Number(hour);
    if(mm>=0 && mm<=59 && hh>=0 && hh<=23){
      const names=['周日','周一','周二','周三','周四','周五','周六'];
      return `每周${names[Number(dow)]} ${String(hh).padStart(2,'0')}:${String(mm).padStart(2,'0')} 执行`;
    }
  }
  if(day==='*' && month==='*' && dow==='*'){
    if(/^\d+$/.test(minute) && /^\d+$/.test(hour)){
      const mm=Number(minute), hh=Number(hour);
      if(mm>=0 && mm<=59 && hh>=0 && hh<=23){
        return `每天 ${String(hh).padStart(2,'0')}:${String(mm).padStart(2,'0')} 执行（24小时制）`;
      }
    }
    if(minute.startsWith('*/') && hour==='*'){
      const step=Number(minute.slice(2));
      if(step>0){
        return `每 ${step} 分钟执行一次`;
      }
    }
    if(hour.startsWith('*/') && /^\d+$/.test(minute)){
      const step=Number(hour.slice(2));
      const mm=Number(minute);
      if(step>0 && mm>=0 && mm<=59){
        return `每 ${step} 小时在 ${String(mm).padStart(2,'0')} 分执行（24小时制）`;
      }
    }
  }
  return '自定义计划表达式（可参考下方示例）';
}

window.initCronBuilder = function(root){
  (root || document).querySelectorAll('[data-cron-builder]').forEach(function(builder){
    if(builder.dataset.bound !== '1'){
      builder.dataset.bound='1';
      builder.querySelectorAll('[data-role]').forEach(function(el){
        el.addEventListener('change', function(){ window.updateCronBuilder(builder); });
        if(el.tagName === 'INPUT') el.addEventListener('input', function(){ window.updateCronBuilder(builder); });
      });
    }
    window.parseCronBuilder(builder);
    window.updateCronBuilder(builder);
  });
};

window.parseCronBuilder = function(builder){
  const preset=builder.querySelector('[data-role="preset"]');
  const timeEl=builder.querySelector('[data-role="time"]');
  const weekdayEl=builder.querySelector('[data-role="weekday"]');
  const hoursEl=builder.querySelector('[data-role="hours"]');
  const minutesEl=builder.querySelector('[data-role="minutes"]');
  const minuteEl=builder.querySelector('[data-role="minute"]');
  const customEl=builder.querySelector('[data-role="custom"]');
  const expr=(builder.querySelector('[data-role="expression"]').value || '').trim();
  const parts=expr.split(/\s+/);
  let value='custom';
  const pad=function(n){ return String(n).padStart(2,'0'); };
  if(parts.length===5){
    const m=parts[0], h=parts[1], dom=parts[2], mon=parts[3], dow=parts[4];
    if(/^\d+$/.test(m) && /^\d+$/.test(h) && dom==='*' && mon==='*' && dow==='*'){
      value='daily'; timeEl.value=pad(h)+':'+pad(m);
    } else if(/^\d+$/.test(m) && /^\d+$/.test(h) && dom==='*' && mon==='*' && /^[0-6]$/.test(dow)){
      value='weekly'; timeEl.value=pad(h)+':'+pad(m); weekdayEl.value=dow;
    } else if(/^\d+$/.test(m) && h==='*' && dom==='*' && mon==='*' && dow==='*'){
      value='hourly'; minuteEl.value=String(Number(m));
    } else if(/^\d+$/.test(m) && h.indexOf('*/')===0 && dom==='*' && mon==='*' && dow==='*'){
      value='every_hours'; minuteEl.value=String(Number(m)); hoursEl.value=String(Number(h.slice(2))||1);
    } else if(m.indexOf('*/')===0 && h==='*' && dom==='*' && mon==='*' && dow==='*'){
      value='every_minutes'; minutesEl.value=String(Number(m.slice(2))||1);
    } else {
      value='custom'; customEl.value=expr;
    }
  } else {
    value='custom'; customEl.value=expr;
  }
  preset.value=value;
};

window.updateCronBuilder = function(builder){
  const get=function(role){ return builder.querySelector('[data-role="'+role+'"]'); };
  const preset=get('preset').value;
  const timeVal=get('time').value || '03:00';
  const timeParts=timeVal.split(':');
  const hh=Number(timeParts[0]||0), mm=Number(timeParts[1]||0);
  const weekday=get('weekday').value || '1';
  const hours=Math.max(1, Number(get('hours').value||1));
  const minutes=Math.max(1, Number(get('minutes').value||1));
  const minute=Math.max(0, Number(get('minute').value||0));
  const custom=(get('custom').value||'').trim();
  const pad=function(n){ return String(n).padStart(2,'0'); };
  let expr='';
  if(preset==='daily') expr=pad(mm)+' '+pad(hh)+' * * *';
  else if(preset==='weekly') expr=pad(mm)+' '+pad(hh)+' * * '+weekday;
  else if(preset==='hourly') expr=pad(minute)+' * * * *';
  else if(preset==='every_hours') expr=pad(minute)+' */'+hours+' * * *';
  else if(preset==='every_minutes') expr='*/'+minutes+' * * * *';
  else expr=custom;

  get('expression').value=expr;
  const fields={ time:['daily','weekly'], weekday:['weekly'], hours:['every_hours'], minutes:['every_minutes'], minute:['hourly','every_hours'], custom:['custom'] };
  Object.keys(fields).forEach(function(name){
    const field=builder.querySelector('[data-field="'+name+'"]');
    if(field) field.classList.toggle('d-none', fields[name].indexOf(preset)===-1);
  });
  const preview=builder.querySelector('[data-role="preview"]');
  if(preview){
    if(!expr) preview.textContent='请选择执行时间';
    else preview.textContent=(typeof window.explainCron==='function') ? window.explainCron(expr) : expr;
  }
};

function bindCronPreview(){
  document.querySelectorAll('.cron-input').forEach((el)=>{
    const targetId=el.getAttribute('data-preview-target');
    const target=document.getElementById(targetId);
    if(!target) return;
    const update=()=>{ target.textContent=explainCron(el.value); };
    if(!el.dataset.cronBound){
      el.addEventListener('input', update);
      el.dataset.cronBound='1';
    }
    update();
  });
}

function initCronAddModal(){
  const modalEl=document.getElementById('addCronModal');
  const form=modalEl ? modalEl.querySelector('form') : null;
  const typeEl=document.getElementById('task_type');
  if(typeEl && !typeEl.dataset.bound){
    typeEl.addEventListener('change', updateTargetField);
    typeEl.dataset.bound='1';
  }

  if(modalEl && window.bootstrap){
    modalEl.addEventListener('show.bs.modal', ()=>{
      if(form){
        form.reset();
      }
      updateTargetField();
      bindCronPreview();
      if(window.initCronBuilder) window.initCronBuilder(document.getElementById('addCronModal'));
    });
  }

  updateTargetField();
  bindCronPreview();
  if(window.initCronBuilder) window.initCronBuilder(document.getElementById('addCronModal'));
}

window.addEventListener('DOMContentLoaded', initCronAddModal);



window.initCronBatch = function(){
  const checks=[].slice.call(document.querySelectorAll('.cron-check'));
  const bar=document.getElementById('cronBatchBar');
  const tip=document.getElementById('cronSelectionTip');
  const update=function(){
    const count=checks.filter(function(c){return c.checked;}).length;
    if(bar) bar.style.display=count?'flex':'none';
    if(tip) tip.textContent='已选 '+count+' 项';
  };
  checks.forEach(function(c){
    if(c.dataset.bound==='1') return;
    c.dataset.bound='1';
    c.addEventListener('change',update);
  });
  update();

  document.querySelectorAll('[data-cron-batch-all]').forEach(function(btn){
    if(btn.dataset.allBound==='1') return;
    btn.dataset.allBound='1';
    btn.addEventListener('click', function(){
      checks.forEach(function(c){ c.checked=true; });
      update();
    });
  });
  document.querySelectorAll('[data-cron-batch-clear]').forEach(function(btn){
    if(btn.dataset.clearBound==='1') return;
    btn.dataset.clearBound='1';
    btn.addEventListener('click', function(){
      checks.forEach(function(c){ c.checked=false; });
      update();
    });
  });
  if(!window.__cronEscBound){
    window.__cronEscBound=true;
    document.addEventListener('keydown', function(ev){
      if(ev.key!=='Escape') return;
      document.querySelectorAll('.cron-check:checked').forEach(function(c){ c.checked=false; });
      var bar=document.getElementById('cronBatchBar');
      if(bar) bar.style.display='none';
      var tip=document.getElementById('cronSelectionTip');
      if(tip) tip.textContent='已选 0 项';
    });
  }

  const csrf=document.getElementById('cronCsrf');
  const token=csrf?csrf.value:'';
  function post(url){
    const fd=new FormData(); fd.append('csrf_token',token);
    return fetch(url,{method:'POST',headers:{'X-Requested-With':'XMLHttpRequest'},body:fd})
      .then(function(res){return res.json().catch(function(){return null;}).then(function(data){return {ok:res.ok && (!data || data.ok!==false)};});})
      .catch(function(){return {ok:false};});
  }

  document.querySelectorAll('[data-cron-batch]').forEach(function(btn){
    if(btn.dataset.batchBound==='1') return;
    btn.dataset.batchBound='1';
    btn.addEventListener('click', async function(){
      const action=btn.getAttribute('data-cron-batch');
      const selected=checks.filter(function(c){return c.checked;});
      if(!selected.length) return;
      if(action==='delete' && !(await window.HLMConfirm('确认删除选中的 '+selected.length+' 个计划？不可恢复。'))) return;
      if(action==='run' && !(await window.HLMConfirm('确认立即执行选中的 '+selected.length+' 个计划？'))) return;
      let ok=0, fail=0;
      for(const c of selected){
        const id=c.value;
        const item=c.closest('.cron-item');
        const enabled=item && item.dataset.enabled==='1';
        let url='';
        if(action==='delete') url='/cron/delete/'+id;
        else if(action==='run') url='/cron/run/'+id;
        else if(action==='enable'){ if(enabled){ok++;continue;} url='/cron/toggle/'+id; }
        else if(action==='disable'){ if(!enabled){ok++;continue;} url='/cron/toggle/'+id; }
        if(!url) continue;
        const result=await post(url);
        result.ok?ok++:fail++;
      }
      if(window.HLMNotice) window.HLMNotice('批量处理完成：成功 '+ok+'，失败 '+fail, fail?'warning':'success');
      if(window.HLMAjax && window.HLMAjax.refreshPanel) window.HLMAjax.refreshPanel('cronJobsPanel');
    });
  });
};

window.initCronEditModal = function(){
  if(window.initCronBatch) window.initCronBatch();
  if(window.initCronBuilder) window.initCronBuilder(document);
  if(window.HLMBindCronEdit) window.HLMBindCronEdit();
};
window.addEventListener('DOMContentLoaded', window.initCronEditModal);



function fillCronEditTarget(type, select, current){
  const wrap=document.getElementById('editCronTargetWrap');
  const label=document.getElementById('editCronTargetLabel');
  if(!wrap || !label || !select) return;
  if(type==='batch_hardlink'){
    wrap.style.display='block';
    label.innerText='关联硬链接任务';
    select.required=true;
    select.value=String(current||'');
  }else{
    wrap.style.display='none';
    label.innerText='关联任务';
    select.required=false;
    select.value='';
  }
}

window.HLMBindCronEdit=function(){
  const modal=document.getElementById('editCronModal');
  const type=document.getElementById('editCronType');
  if(!modal) return;
  if(modal.dataset.bound!=='1'){
    modal.dataset.bound='1';
    modal.addEventListener('show.bs.modal', function(ev){
      const btn=ev.relatedTarget;
      if(!btn) return;
      const id=btn.getAttribute('data-id')||'';
      const form=document.getElementById('editCronForm');
      if(form) form.setAttribute('action','/cron/update/'+id);
      const name=document.getElementById('editCronName');
      if(name) name.value=btn.getAttribute('data-name')||'';
      const typeEl=document.getElementById('editCronType');
      const select=document.getElementById('editCronTarget');
      if(typeEl) typeEl.value=btn.getAttribute('data-type')||'batch_hardlink';
      if(typeEl && select) fillCronEditTarget(typeEl.value, select, btn.getAttribute('data-target-id')||'');
      const desc=document.getElementById('editCronDescription');
      if(desc) desc.value=btn.getAttribute('data-description')||'';
      const expr=btn.getAttribute('data-expression')||'0 3 * * *';
      const builder=modal.querySelector('[data-cron-builder]');
      if(builder){
        const input=builder.querySelector('[data-role="expression"]');
        if(input) input.value=expr;
      }
      if(window.initCronBuilder) window.initCronBuilder(modal);
    });
  }
  if(type && type.dataset.bound!=='1'){
    type.dataset.bound='1';
    type.addEventListener('change', function(){
      const select=document.getElementById('editCronTarget');
      if(select) fillCronEditTarget(type.value, select, select.value);
    });
  }
};
window.addEventListener('DOMContentLoaded', function(){ if(window.HLMBindCronEdit) window.HLMBindCronEdit(); });
