/* Extracted from templates; keep behavior identical to the previous inline scripts. */
function toggleLogMsg(targetId, btn, fullText, shortText){
  const el = document.querySelector('[data-msg-id="' + targetId + '"]');
  if(!el || !btn) return;
  const expanded = btn.dataset.expanded === '1';
  if(expanded){
    el.textContent = shortText + '...';
    btn.textContent = '展开';
    btn.dataset.expanded = '0';
  }else{
    el.textContent = fullText;
    btn.textContent = '收起';
    btn.dataset.expanded = '1';
  }
}

window.bindLogMsgToggles = function(){
  document.querySelectorAll('.js-log-toggle').forEach((btn)=>{
    if(btn.dataset.toggleBound === '1') return;
    btn.dataset.toggleBound = '1';
    btn.addEventListener('click', ()=>{
      toggleLogMsg(
        btn.dataset.targetId || '',
        btn,
        btn.dataset.fullText || '',
        btn.dataset.shortText || ''
      );
    });
  });
};

window.addEventListener('DOMContentLoaded', ()=>{
  if(window.bindLogMsgToggles) window.bindLogMsgToggles();
});
