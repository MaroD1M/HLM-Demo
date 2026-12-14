/* Extracted from templates; keep behavior identical to the previous inline scripts. */
(function(){
  var form=document.getElementById('hardlinkForm');
  if(!form || form.dataset.wizardBound==='1') return;
  form.dataset.wizardBound='1';
  var steps=[].slice.call(form.querySelectorAll('[data-wizard-step]'));
  var indicators=[].slice.call(document.querySelectorAll('[data-wizard-indicator]'));
  var prevBtn=form.querySelector('[data-wizard-prev]');
  var nextBtn=form.querySelector('[data-wizard-next]');
  var submitBtn=form.querySelector('[data-wizard-submit]');
  var idx=0;
  function show(i){
    idx=Math.max(0,Math.min(i,steps.length-1));
    steps.forEach(function(el,n){el.classList.toggle('d-none',n!==idx);});
    indicators.forEach(function(el,n){el.classList.toggle('active',n===idx);el.classList.toggle('done',n<idx);});
    if(prevBtn) prevBtn.classList.toggle('d-none',idx===0);
    if(nextBtn) nextBtn.classList.toggle('d-none',idx===steps.length-1);
    if(submitBtn) submitBtn.classList.toggle('d-none',idx!==steps.length-1);
  }
  if(nextBtn) nextBtn.addEventListener('click',function(){
    var src=form.querySelector('[name="source_dir"]');
    var dst=form.querySelector('[name="dest_dir"]');
    if(!src.value.trim() || !dst.value.trim()){
      if(window.HLMNotice) window.HLMNotice('请先填写源目录和目标目录','warning');
      return;
    }
    show(idx+1);
  });
  if(prevBtn) prevBtn.addEventListener('click',function(){ show(idx-1); });

  var src=form.querySelector('[name="source_dir"]');
  var dst=form.querySelector('[name="dest_dir"]');
  var nameInput=form.querySelector('[name="name"]');
  if(src && dst){
    src.addEventListener('blur',function(){
      var value=src.value.trim().replace(/\/+$/,'');
      if(value && !dst.value.trim()) dst.value=value+'-l';
      if(value && nameInput && !nameInput.value.trim()){
        var parts=value.split('/').filter(Boolean);
        if(parts.length) nameInput.value=parts[parts.length-1];
      }
    });
  }

  var structure=form.querySelector('[name="structure_mode"]');
  var createFolder=form.querySelector('[name="create_folder"]');
  if(structure && createFolder){
    var syncStructure=function(){ createFolder.value = structure.value==='folder' ? 'on' : ''; };
    structure.addEventListener('change',syncStructure);
    syncStructure();
  }

  var mode=form.querySelector('[name="delete_mode"]');
  var ms=form.querySelector('[name="monitor_source_delete"]');
  var md=form.querySelector('[name="monitor_dest_delete"]');
  var dry=form.querySelector('[name="delete_dry_run"]');
  var notifyWrap=document.getElementById('deleteNotifyWrap');
  if(mode && ms && md && dry){
    var syncMode=function(){
      var off=mode.value==='off';
      ms.checked=!off; md.checked=!off; dry.checked=(mode.value==='dry');
      if(notifyWrap) notifyWrap.classList.toggle('d-none',off);
    };
    mode.addEventListener('change',syncMode);
    syncMode();
  }

  form.addEventListener('keydown',function(e){
    if(e.key==='Enter' && idx<steps.length-1){ e.preventDefault(); }
  });

  show(0);
})();
