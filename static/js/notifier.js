/* Extracted from templates; keep behavior identical to the previous inline scripts. */
window.HLMEnhanceNotifiers=function(root){
  (root||document).querySelectorAll('[data-notifier-type]').forEach(function(sel){
    if(sel.dataset.enhanced==='1') return;
    sel.dataset.enhanced='1';
    var scope=sel.closest('form')||document;
    var sync=function(){
      var isTg=sel.value==='telegram';
      scope.querySelectorAll('[data-notifier-field="chat"]').forEach(function(el){el.classList.toggle('d-none',!isTg);});
      var label=scope.querySelector('[data-notifier-key-label]');
      if(label) label.textContent=isTg?'机器人令牌':'Apprise URL';
      var key=scope.querySelector('[name="api_key"]');
      if(key) key.placeholder=isTg?'请输入机器人令牌':'请输入 Apprise URL';
    };
    sel.addEventListener('change',sync);
    sync();
  });
};
window.addEventListener('DOMContentLoaded',function(){ window.HLMEnhanceNotifiers&&window.HLMEnhanceNotifiers(); });
window.HLMAjax&&window.HLMAjax.bind();
