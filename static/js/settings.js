/* Extracted from templates; keep behavior identical to the previous inline scripts. */
(function(){
  var tabs=[].slice.call(document.querySelectorAll('[data-settings-tab]'));
  var panes=[].slice.call(document.querySelectorAll('[data-settings-pane]'));
  if(!tabs.length || !panes.length) return;
  var alias={ 'settings-general':'basic', 'settings-log':'basic', 'settings-delete':'linkage', 'settings-source':'linkage', 'settings-network':'automation', 'settings-backfill':'automation', 'settings-backup':'backup', 'settings-snapshot':'backup' };
  function show(name){
    if(!panes.some(function(p){return p.dataset.settingsPane===name;})) name=tabs[0].dataset.settingsTab;
    tabs.forEach(function(t){ var on=t.dataset.settingsTab===name; t.classList.toggle('active',on); t.setAttribute('aria-selected', on?'true':'false'); t.tabIndex=on?0:-1; });
    panes.forEach(function(p){ p.classList.toggle('d-none', p.dataset.settingsPane!==name); });
    try{ history.replaceState(null,'','#settings-'+name); }catch(_){}
  }
  tabs.forEach(function(t){ t.addEventListener('click', function(){ show(t.dataset.settingsTab); }); });
  tabs.forEach(function(t){
    t.addEventListener('keydown', function(ev){
      var i=tabs.indexOf(t);
      var next=null;
      if(ev.key==='ArrowRight') next=tabs[(i+1)%tabs.length];
      else if(ev.key==='ArrowLeft') next=tabs[(i-1+tabs.length)%tabs.length];
      else if(ev.key==='Home') next=tabs[0];
      else if(ev.key==='End') next=tabs[tabs.length-1];
      if(next){ ev.preventDefault(); show(next.dataset.settingsTab); next.focus(); }
    });
  });
  function tabFromHash(){
    var hash=(location.hash||'').replace('#','');
    return alias[hash] || (hash.indexOf('settings-')===0 ? hash.slice('settings-'.length) : '');
  }
  show(tabFromHash() || tabs[0].dataset.settingsTab);
  window.addEventListener('hashchange', function(){ show(tabFromHash() || tabs[0].dataset.settingsTab); });
})();
