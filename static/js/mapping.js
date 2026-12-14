/* Extracted from templates; keep behavior identical to the previous inline scripts. */
window.mappingSelectionScope='page';
window.cacheSelectionScope='page';
window.updateSelectionTips = function(){
  const mapCount=document.querySelectorAll('.map-check:checked').length;
  const cacheCount=document.querySelectorAll('.cache-check:checked').length;
  const mapTotalEl=document.getElementById('mapFilteredTotal');
  const cacheTotalEl=document.getElementById('cacheFilteredTotal');
  const mapTotal=mapTotalEl?parseInt(mapTotalEl.value||'0',10):0;
  const cacheTotal=cacheTotalEl?parseInt(cacheTotalEl.value||'0',10):0;
  const mapTip=document.getElementById('mapSelectionTip');
  const cacheTip=document.getElementById('cacheSelectionTip');
  if(mapTip) mapTip.textContent=window.mappingSelectionScope==='filtered'?`已选全部筛选结果 ${mapTotal} 条`:`已选本页 ${mapCount} 项`;
  if(cacheTip) cacheTip.textContent=window.cacheSelectionScope==='filtered'?`已选全部筛选结果 ${cacheTotal} 条`:`已选本页 ${cacheCount} 项`;
  const mapBulk=document.getElementById('mapBulkActions');
  if(mapBulk) mapBulk.style.display = (mapCount>0 || window.mappingSelectionScope==='filtered') ? 'inline-flex' : 'none';
  const cacheBulk=document.getElementById('cacheBulkActions');
  if(cacheBulk) cacheBulk.style.display = (cacheCount>0 || window.cacheSelectionScope==='filtered') ? 'inline-flex' : 'none';
};
window.selectAllCurrentPage = function(cls){
  if(cls==='map-check') window.mappingSelectionScope='page';
  if(cls==='cache-check') window.cacheSelectionScope='page';
  document.querySelectorAll('.' + cls).forEach((el)=>{el.checked=true;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice(`已全选本页 ${document.querySelectorAll('.'+cls+':checked').length} 项`,'info');
};
window.clearSelection = function(cls){
  if(cls==='map-check') window.mappingSelectionScope='page';
  if(cls==='cache-check') window.cacheSelectionScope='page';
  document.querySelectorAll('.' + cls).forEach((el)=>{el.checked=false;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice('已取消选择','info');
};
window.invertCurrentPage = function(cls){
  if(cls==='map-check') window.mappingSelectionScope='page';
  if(cls==='cache-check') window.cacheSelectionScope='page';
  document.querySelectorAll('.' + cls).forEach((el)=>{el.checked=!el.checked;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice(`反选后已选本页 ${document.querySelectorAll('.'+cls+':checked').length} 项`,'info');
};
window.selectAllFiltered = function(){
  window.mappingSelectionScope='filtered';
  document.querySelectorAll('.map-check').forEach((el)=>{el.checked=false;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice('已选择当前筛选结果；批量操作将作用于全部筛选记录','info');
};
window.selectAllCacheFiltered = function(){
  window.cacheSelectionScope='filtered';
  document.querySelectorAll('.cache-check').forEach((el)=>{el.checked=false;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice('已选择当前筛选缓存结果；批量操作将作用于全部筛选记录','info');
};
window.toggleAllByClass = function(cls, checked){
  if(cls==='map-check') window.mappingSelectionScope='page';
  if(cls==='cache-check') window.cacheSelectionScope='page';
  document.querySelectorAll('.' + cls).forEach((el)=>{el.checked=!!checked;});
  window.updateSelectionTips();
  window.HLMNotice && window.HLMNotice(`已${checked ? '全选本页' : '取消全选'} ${document.querySelectorAll('.'+cls+':checked').length} 项`,'info');
};
window.invertByClass = function(cls){
  window.invertCurrentPage(cls);
};
window.addBulkField = function(form, name, value){
  const input=document.createElement('input');
  input.type='hidden';
  input.name=name;
  input.value=value;
  input.dataset.bulkTemp='1';
  form.appendChild(input);
};
window.submitBulkSelection = async function(formId, checkboxClass, fieldName, confirmText){
  const form=document.getElementById(formId);
  if(!form) return;
  form.querySelectorAll('input[data-bulk-temp="1"]').forEach((el)=>el.remove());
  const isCache=fieldName==='cache_ids';
  const scope=isCache?(window.cacheSelectionScope||'page'):(window.mappingSelectionScope||'page');
  window.addBulkField(form,'scope',scope);
  if(scope==='filtered'){
    const filterForm=document.querySelector('form.js-ajax-filter');
    if(filterForm){
      const fd=new FormData(filterForm);
      fd.forEach((value,key)=>{ if(key!=='csrf_token') window.addBulkField(form,key,value); });
    }
    const totalEl=document.getElementById(isCache?'cacheFilteredTotal':'mapFilteredTotal');
    const total=totalEl?parseInt(totalEl.value||'0',10):0;
    if(total<=0){
      window.HLMNotice && window.HLMNotice('当前筛选结果为空','warning');
      return;
    }
    if(confirmText && !(await window.HLMConfirm(`${confirmText}\n\n将处理当前筛选结果，共 ${total} 条。`))) return;
  } else {
    const checked=document.querySelectorAll('.' + checkboxClass + ':checked');
    if(!checked.length){
      window.HLMNotice && window.HLMNotice('请先勾选要处理的记录','warning');
      return;
    }
    const count=checked.length;
    if(confirmText && !(await window.HLMConfirm(`${confirmText}\n\n当前页选中：${count} 项。`))) return;
    checked.forEach((el)=>window.addBulkField(form,fieldName,el.value));
  }
  if(typeof form.requestSubmit === 'function'){
    form.requestSubmit();
  }else{
    form.dispatchEvent(new Event('submit', {cancelable:true, bubbles:true}));
  }
};
window.submitBulkRetry = function(mode){
  const input=document.getElementById('mapRetryMode');
  if(input) input.value=mode;
  const text=mode==='deep'
    ? '确认批量深度重试？深度重试会扫描全部种子文件并受时间预算限制。'
    : '确认批量快速重试？';
  window.submitBulkSelection('mapRetryForm','map-check','map_ids',text);
};
window.bindMappingPanel = function(){
  window.mappingSelectionScope='page';
  window.cacheSelectionScope='page';
  document.querySelectorAll('.map-check,.cache-check').forEach((el)=>{
    if(el.dataset.tipBound==='1') return;
    el.dataset.tipBound='1';
    el.addEventListener('change', ()=>{
      if(el.classList.contains('map-check')) window.mappingSelectionScope='page';
      if(el.classList.contains('cache-check')) window.cacheSelectionScope='page';
      window.updateSelectionTips();
    });
  });
  window.updateSelectionTips();
};
window.addEventListener('DOMContentLoaded',()=>{ window.bindMappingPanel(); });

/* Delegated handlers replacing former inline onclick attributes. */
document.addEventListener('click', function(e){
  var el=e.target.closest('[data-map-action]');
  if(!el) return;
  var action=el.getAttribute('data-map-action');
  if(action==='select-filtered'){ window.selectAllFiltered(); }
  else if(action==='select-cache-filtered'){ window.selectAllCacheFiltered(); }
  else if(action==='select-page'){ window.selectAllCurrentPage(el.getAttribute('data-map-check')); }
  else if(action==='clear'){ window.clearSelection(el.getAttribute('data-map-check')); }
  else if(action==='invert'){ window.invertCurrentPage(el.getAttribute('data-map-check')); }
  else if(action==='bulk'){ window.submitBulkSelection(el.getAttribute('data-form'), el.getAttribute('data-check'), el.getAttribute('data-field'), el.getAttribute('data-confirm')); }
  else if(action==='retry'){ window.submitBulkRetry(el.getAttribute('data-mode')); }
});
document.addEventListener('change', function(e){
  var el=e.target.closest('[data-toggle-class]');
  if(el) window.toggleAllByClass(el.getAttribute('data-toggle-class'), el.checked);
});
