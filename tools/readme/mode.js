// Shared page runner for the README panels. Load it last in <body>.
// The URL hash holds query-style parameters set by build.py:
//   lang=en|tr        strings file to load (strings.<lang>.js, written by build.py)
//   mode=film         base layer of an animated panel (no still in the hole, no .over items)
//   mode=mask         only the picture hole, filled white (alpha mask for the film)
//   mode=layer&sel=X  only the elements matching selector X
//   pick=X            show only [data-pick=X]
//   mobile=1          420px stacked layout for step cards
//   ts=0,0.083,...    frame times for pages that draw their own animation (init gets them)
(function(){
  const q=new URLSearchParams(decodeURIComponent(location.hash.slice(1)));
  window.Q=q;
  // Only the languages build.py writes (LANGS); anything else falls back to Turkish.
  const lang=['en','tr'].includes(q.get('lang'))?q.get('lang'):'tr';
  document.documentElement.lang=lang;
  if(q.get('mobile')==='1')document.body.classList.add('mobile');
  const s=document.createElement('script');
  s.src='strings.'+lang+'.js';
  s.onload=()=>{
    document.querySelectorAll('[data-s]').forEach(e=>{
      const v=window.S[e.dataset.s];
      if(v==null){e.textContent='??'+e.dataset.s;e.style.color='red';return}
      if(e.hasAttribute('data-html'))e.innerHTML=v;else e.textContent=v;
    });
    if(window.init)window.init(window.S,q);
    document.querySelectorAll('img[data-shot]').forEach(img=>{
      img.src='../../local/readme-kaynak/'+lang+'-'+img.dataset.shot+'.png';
    });
    const m=q.get('mode'),b=document.body;
    if(m==='mask'){
      b.classList.add('layer','mask');
      document.querySelectorAll('.hole').forEach(e=>e.classList.add('show'));
    }
    // sel is one or more class selectors such as ".s1 .act"; anything else shows nothing,
    // and ready is still set below so the build never waits on a bad value.
    const sel=q.get('sel')||'';
    if(m==='layer'){
      b.classList.add('layer');
      if(/^\.[A-Za-z_][\w-]*(?:\s+\.[A-Za-z_][\w-]*)*$/.test(sel)){
        try{document.querySelectorAll(sel).forEach(e=>e.classList.add('show'))}catch{}
      }
    }
    if(m==='film')b.classList.add('film');
    const pick=q.get('pick');
    if(pick)document.querySelectorAll('[data-pick]').forEach(e=>e.hidden=e.dataset.pick!==pick);
    document.body.dataset.ready='1';
  };
  document.head.append(s);
})();
