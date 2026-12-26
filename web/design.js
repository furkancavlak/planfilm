import {draw,bbox,escape as esc} from './plan.js'
import {gardenState,gardenSite,gardenText,paintGarden} from './garden.js'

const $=id=>document.getElementById(id)
// Only the stone house is offered for now; the furnishing and garden cards stay in the page,
// hidden (index.html). A saved plan that uses one keeps it.
const help={
  look:'Taş ev mobilyayı, cepheyi, zemini ve ışığı birlikte seçer. Plandaki duvar ve odalar değişmez.',
  garden:'Kurgu filminde evin önünde ne olacağını seç. İstemediğini kapat.',
  furnishing:'Kanepe, masa ve döşeme seçimi tüm katlarda geçerli. Plandaki eşya ölçüleri korunur. Boş odaya eşya eklemek için Oda takımı’nı aç.',
  environment:'Seçtiğin çevre turlarda, bahçe çekiminde ve iç mekânda pencerelerden görünür. Görseller Avlu örneğinden. Havuz yalnız Çevre adımında “Havuz ekle” seçilirse kurulur; önde yeterli alan gerekir.',
  groups:'Bu katta boş bir oda ve bir takım seç. Eşyaların konumunu planda incele. Yerleştirdikten sonra parçaları tek tek taşıyabilirsin.'
}

// What the ready-made look writes into a plan. A set or garden of the plan's own goes with it.
export function dressed(plan,offer){
  const {environment,furnishing,...rest}=plan
  return {...rest,...offer.choices,site:{pool:true,...plan.site}}
}
// True for a plan nobody has chosen a look for yet.
export const plain=plan=>!['film','look','pack','furnishing','environment'].some(k=>k in plan)

export function openDesign({catalog,api,plan,revision,floor,room,apply,offer}){
  const dialog=$('designDialog'),list=$('catalog'),select=$('designRoom'),result=$('designResult')
  const styles={furnishing:plan.furnishing||'avlu',environment:plan.environment}
  const style=offer.style,own=plan.film===style||!!offer.kept.length
  // The look the plan has; a plan without one gets the ready-made one.
  let look=plan.film===style||!offer.kept.length?style:''
  let garden=newGarden()
  let tab='look',group=null,preview=null,request=0,saving=false,error=''
  const rooms=plan.floors[floor].rooms
  select.replaceChildren(...rooms.map((r,i)=>new Option((i+1)+' · '+r.name,i)))
  select.value=String(room)
  function newGarden(){
    return gardenState(plan.site,{planned:!!(look?offer.garden:offer.own?.garden),ready:!!look})
  }
  const lookChanged=()=>!!look&&plan.film!==style
  function summary(){
    return (look?catalog.film[style].label:'Planın kendi görünümü')+' · Bahçe: '+gardenText(garden,catalog.garden)+
      (preview?' · '+catalog.groups[group].name:'')
  }
  function paint(){
    const current=tab==='groups'?group:tab==='look'?look:styles[tab]
    for(const b of list.children)b.setAttribute('aria-pressed',b.dataset.choice===current)
    const pending=group&&!preview
    result.classList.toggle('danger',!!error)
    result.textContent=error||(pending?'Yerleşim denetleniyor…':summary()+' · Uyguladığında eski çıktılar listeden kalkar.')
    const changed=lookChanged()||garden.changed||styles.furnishing!==(plan.furnishing||'avlu')||styles.environment!==plan.environment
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
    list.hidden=k==='garden'
    $('designGarden').hidden=k!=='garden'
    const stays=k==='look'&&offer.kept.length&&(!look||plan.film===style)
    $('designKept').hidden=!stays
    $('designKept').textContent=stays?'Bu plan kayıtlı seçimlerini koruyor: '+offer.kept.map(v=>v.name+': '+v.value).join(' · ')+'.':''
    if(k==='garden'){
      paintGarden($('designGarden'),garden,catalog.garden,paint,()=>saving)
      list.replaceChildren()
      return paint()
    }
    if(k==='look'){
      const card=(id,name,text,photo)=>'<button data-choice="'+esc(id)+'">'+(photo?'<img alt="" src="'+photo+'">':'')+
        '<b>'+esc(name)+'</b><small>'+esc(text)+'</small></button>'
      list.innerHTML=card(style,catalog.film[style].label,catalog.film[style].detail,
        catalog.previews.includes('facade-ege')?'/catalog/preview/facade-ege.webp':'')+
        (own&&plan.film!==style?card('','Planın kendi görünümü','Plan nasıl kaydedildiyse öyle kalır.',''):'')
      return paint()
    }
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
    if(tab==='look'&&key!=null&&!saving){
      if(look!==key){look=key;garden=newGarden();show('look')}
      return
    }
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
    let next={...(preview||plan)}
    if(lookChanged())next=dressed(next,offer)
    if(garden.changed)next.site=gardenSite(garden)
    if(styles.furnishing!==(plan.furnishing||'avlu'))next.furnishing=styles.furnishing
    if(styles.environment&&!lookChanged())next.environment=styles.environment
    saving=true;paint()
    try{await apply(next,revision);dialog.close()}
    catch(e){error=e.message}
    finally{saving=false;paint()}
  }
  $('preview').querySelector('video')?.pause()
  show('look')
  dialog.showModal()
}
