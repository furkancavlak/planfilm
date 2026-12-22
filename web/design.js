import {draw,bbox,escape as esc} from './plan.js'

const $=id=>document.getElementById(id)
const help={
  furnishing:'Kanepe, masa ve döşeme seçimi tüm katlarda geçerli. Plandaki eşya ölçüleri korunur. Boş odaya eşya eklemek için Oda takımı’nı aç.',
  environment:'Seçtiğin çevre turlarda, bahçe çekiminde ve iç mekânda pencerelerden görünür. Görseller Avlu örneğinden. Havuz yalnız Çevre adımında “Havuz ekle” seçilirse kurulur; önde yeterli alan gerekir.',
  groups:'Bu katta boş bir oda ve bir takım seç. Eşyaların konumunu planda incele. Yerleştirdikten sonra parçaları tek tek taşıyabilirsin.'
}

export function openDesign({catalog,api,plan,revision,floor,room,apply}){
  const dialog=$('designDialog'),list=$('catalog'),select=$('designRoom'),result=$('designResult')
  const styles={furnishing:plan.furnishing||'avlu',environment:plan.environment}
  let tab='furnishing',group=null,preview=null,request=0,saving=false,error=''
  const rooms=plan.floors[floor].rooms
  select.replaceChildren(...rooms.map((r,i)=>new Option((i+1)+' · '+r.name,i)))
  select.value=String(room)
  function summary(){
    return catalog.furnishing[styles.furnishing].name+' · '+(catalog.environment[styles.environment]?.name||'Varsayılan çevre')+
      (preview?' · '+catalog.groups[group].name:'')
  }
  function paint(){
    const current=tab==='groups'?group:styles[tab]
    for(const b of list.children)b.setAttribute('aria-pressed',b.dataset.choice===current)
    const pending=group&&!preview
    result.classList.toggle('danger',!!error)
    result.textContent=error||(pending?'Yerleşim denetleniyor…':summary()+' · Uyguladığında eski çıktılar listeden kalkar.')
    const changed=styles.furnishing!==(plan.furnishing||'avlu')||styles.environment!==plan.environment
    $('designApply').disabled=saving||!!pending||(!changed&&!preview)
    $('designCancel').disabled=$('designClose').disabled=saving
    if(tab!=='groups')return
    const svg=$('roomMap'),level=(preview||plan).floors[floor]
    const opts={zoom:1,dx:0,dy:0,bounds:bbox(level),width:1000,height:600,labels:true,
      selected:{type:'rooms',index:Number(select.value)},patternPrefix:'group-'}
    draw(svg,level,opts)
    const {tx,ty,scale:s}=opts.camera,[x,y,w,h]=opts.bounds
    svg.setAttribute('viewBox',[tx+x*s-20,ty+y*s-20,w*s+40,h*s+40].join(' '))
  }
  async function layout(key){
    const id=++request
    group=key;preview=null;error='';paint()
    if(!key)return
    try{
      const res=await api('room',{floor,room:Number(select.value),group:key},undefined,revision)
      if(request===id)preview=res.proposal
    }catch(e){if(request===id)error=e.message}
    if(id===request)paint()
  }
  function show(k){
    tab=k
    for(const b of $('designTabs').children){
      b.classList.toggle('on',b.dataset.category===k)
      b.setAttribute('aria-pressed',b.dataset.category===k)
    }
    $('designHelp').textContent=help[k]
    $('roomChoice').hidden=k!=='groups'
    list.innerHTML=Object.entries(catalog[k]).map(([key,v])=>{
      const pic=k==='groups'?'':'<img alt="" src="/catalog/'+esc(k+'-'+key)+'.webp">'
      const colors=v.colors?.map(c=>(/^#[0-9a-fA-F]{6}$/.test(c)?'<i style="background:'+c+'"></i>':'')).join('')||''
      return '<button data-choice="'+esc(key)+'">'+pic+'<b>'+esc(v.name)+'<span>'+colors+'</span></b><small>'+esc(v.description)+'</small></button>'
    }).join('')
    if(!rooms.length&&k==='groups')$('designHelp').textContent='Önce kat planı araçlarından Oda ile zemin alanını çiz.'
    paint()
  }
  $('designTabs').onclick=e=>{
    if(saving||!e.target.dataset.category)return
    if(error&&group)layout(null)
    show(e.target.dataset.category)
  }
  list.onclick=e=>{
    const key=e.target.closest('[data-choice]')?.dataset.choice
    if(!key||saving)return
    if(tab==='groups')return rooms.length&&layout(key===group?null:key)
    styles[tab]=key;paint()
  }
  select.onchange=()=>layout(group)
  $('roomMap').onclick=e=>{
    const node=e.target.closest('[data-type="rooms"]')
    if(node&&!saving){select.value=node.dataset.index;layout(group)}
  }
  $('designClose').onclick=$('designCancel').onclick=()=>dialog.close()
  dialog.oncancel=e=>{if(saving)e.preventDefault()}
  dialog.onclose=()=>{request++}
  $('designApply').onclick=async()=>{
    const next={...(preview||plan)}
    if(styles.furnishing!==(plan.furnishing||'avlu'))next.furnishing=styles.furnishing
    if(styles.environment)next.environment=styles.environment
    saving=true;paint()
    try{await apply(next,revision);dialog.close()}
    catch(e){error=e.message}
    finally{saving=false;paint()}
  }
  $('preview').querySelector('video')?.pause()
  show('furnishing')
  dialog.showModal()
}
