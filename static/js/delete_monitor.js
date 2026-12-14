/* Extracted from templates; keep behavior identical to the previous inline scripts. */
window.updatePendingSelection=function(){
  var checks=Array.prototype.slice.call(document.querySelectorAll('.pending-check'));
  var count=checks.filter(function(c){return c.checked;}).length;
  var bar=document.getElementById('pendingBulkBar');
  if(bar) bar.style.display=count?'flex':'none';
  var tip=document.getElementById('pendingSelectionTip');
  if(tip) tip.textContent='已选 '+count+' 项';
};
window.togglePendingAll=function(checked){
  document.querySelectorAll('.pending-check').forEach((el)=>{el.checked=!!checked;});
  window.updatePendingSelection();
};
if(!window.__pendingSelBound){
  window.__pendingSelBound=true;
  document.addEventListener('change', function(e){
    if(e.target && e.target.classList && e.target.classList.contains('pending-check')) window.updatePendingSelection();
  });
}
window.addEventListener('DOMContentLoaded', window.updatePendingSelection);
window.submitPendingBulk=async function(action){
  const form=document.querySelector('form[action="/delete-monitor/pending/bulk"]');
  if(!form) return;
  const checked=document.querySelectorAll('.pending-check:checked').length;
  if(checked===0){ window.HLMNotice && window.HLMNotice('请先勾选待确认项','warning'); return; }
  window.HLMNotice && window.HLMNotice(`已选择 ${checked} 项，准备批量处理`,'info');
  if(action==='confirm' && !(await window.HLMConfirm('确认批量执行删种？该操作不可恢复。'))) return;
  const input=document.getElementById('bulkActionInput');
  if(input) input.value=action;
  if (typeof form.requestSubmit === "function") {
    form.requestSubmit();
  } else {
    form.submit();
  }
};
window.invertPending=function(){
  document.querySelectorAll('.pending-check').forEach((el)=>{el.checked=!el.checked;});
  window.updatePendingSelection();
};

/* Delegated handlers replacing former inline onclick attributes. */
document.addEventListener('click', function(e){
  var el=e.target.closest('[data-pending-action]');
  if(!el) return;
  var action=el.getAttribute('data-pending-action');
  if(action==='all'){ window.togglePendingAll(true); }
  else if(action==='none'){ window.togglePendingAll(false); }
  else if(action==='invert'){ window.invertPending(); }
  else if(action==='bulk-confirm'){ window.submitPendingBulk('confirm'); }
  else if(action==='bulk-reject'){ window.submitPendingBulk('reject'); }
});
document.addEventListener('change', function(e){
  var el=e.target.closest('[data-pending-toggle]');
  if(el) window.togglePendingAll(el.checked);
});
