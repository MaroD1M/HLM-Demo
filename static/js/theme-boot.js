/* Extracted from templates; keep behavior identical to the previous inline scripts. */
(function(){try{var q=new URLSearchParams(location.search).get("theme");var t=(q==="dark"||q==="light")?q:localStorage.getItem("hlm-theme");if(t){document.documentElement.dataset.theme=t;if(q)localStorage.setItem("hlm-theme",t);}}catch(e){}})();
