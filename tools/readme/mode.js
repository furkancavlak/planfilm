// Shared page runner for the README panels. Load it last in <body>.
// The URL hash holds query-style parameters set by build.py:
//   lang=en|tr        strings file to load (strings.<lang>.js, written by build.py)
//   mode=film         base layer of an animated panel (no still in the hole, no .over items)
//   mode=mask         only the picture hole, filled white (alpha mask for the film)
//   mode=layer&sel=X  only the elements matching selector X
//   pick=X            show only [data-pick=X]
//   ts=0,0.083,...    frame times for pages that draw their own animation (init gets them)
(function(){
  const q=new URLSearchParams(decodeURIComponent(location.hash.slice(1)));
  window.Q=q;
  const lang=q.get('lang')||'tr';
  document.documentElement.lang=lang;
  const s=document.createElement('script');
  s.src='strings.'+lang+'.js';
  s.onload=()=>{
    document.querySelectorAll('[data-s]').forEach(e=>{
      const v=window.S[e.dataset.s];
      if(v==null){e.textContent='??'+e.dataset.s;e.style.color='red';return}
      if(e.hasAttribute('data-html'))e.innerHTML=v;else e.textContent=v;
    });
    if(window.init)window.init(window.S,q);
    const m=q.get('mode'),b=document.body;
    if(m==='mask'){b.classList.add('layer','mask');document.querySelectorAll('.hole').forEach(e=>e.classList.add('show'))}
    if(m==='layer'){b.classList.add('layer');document.querySelectorAll(q.get('sel')).forEach(e=>e.classList.add('show'))}
    if(m==='film')b.classList.add('film');
    const pick=q.get('pick');
    if(pick)document.querySelectorAll('[data-pick]').forEach(e=>e.hidden=e.dataset.pick!==pick);
    document.body.dataset.ready='1';
  };
  document.head.append(s);
})();
