import {t,labels,onLanguage} from './lang.js'
import {draw,bbox,roomName,escape as esc} from './plan.js'
import {gardenState,gardenSite,gardenText,paintGarden} from './garden.js'
import {plotState,plotSite,plotText,paintPlot,follow} from './plot.js'
import {applyMap} from './osm.js'

const $=id=>document.getElementById(id)
// Only the ready-made looks are offered for now; the furnishing and garden cards stay in the page,
// hidden (index.html). A saved plan that uses one keeps it.
const help=labels({
  look:'design.stone.house.combines.furniture',
  garden:'design.choose.what.goes.in',
  plot:'design.plot.help',
  furnishing:'design.sofa.table.and.upholstery',
  environment:'design.the.surroundings.appear.in',
  groups:'design.pick.an.empty.room'
})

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
  // One offer for every ready-made look; an older Studio has only the one.
  const offers=offer.offers||{[offer.style]:offer},ready=!!catalog.film[plan.film]
  // The look the plan has; a plan without one gets the ready-made one.
  let look=ready||!offer.kept.length?offer.style:''
  let garden=newGarden()
  const plot=plotState(plan.site,plan.floors[0],offer.front)
  let tab='look',group=null,preview=null,request=0,saving=false,error=''
  const rooms=plan.floors[floor].rooms
  const roomOptions=()=>select.replaceChildren(
    ...rooms.map((r,i)=>new Option((i+1)+' · '+roomName(r),i)))
  roomOptions()
  select.value=String(room)
  function newGarden(){
    return gardenState(plan.site,{planned:!!(look?offers[look].garden:offer.own?.garden),ready:!!look})
  }
  const lookChanged=()=>!!look&&plan.film!==look
  function summary(){
    return (look?catalog.film[look].label:
      t('design.current.plan.look'))+' · '+t('design.garden',{garden:gardenText(garden,
        catalog.garden)})+
      (plot.ring||plot.changed?' · '+t('design.plot.name',{plot:plotText(plot)}):'')+
      (preview?' · '+catalog.groups[group].name:'')
  }
  function paint(){
    const current=tab==='groups'?group:tab==='look'?look:styles[tab]
    for(const b of list.children)b.setAttribute('aria-pressed',b.dataset.choice===current)
    const pending=group&&!preview
    result.classList.toggle('danger',!!error)
    result.textContent=error||(pending?t('design.checking.layout'):
      summary()+t('design.applying.this.clears.previous'))
    const changed=lookChanged()||garden.changed||plot.changed||plot.map||styles.furnishing!==(plan.furnishing||'avlu')||styles.environment!==plan.environment
    $('designApply').textContent=plot.map||plot.removeMap?t('design.osm.apply'):t('index.apply.choice')
    $('designApply').disabled=saving||plot.busy||!!pending||(!changed&&!preview)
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
    list.hidden=k==='garden'||k==='plot'
    $('designPlot').hidden=k!=='plot'
    $('designGarden').hidden=k!=='garden'
    const stays=k==='look'&&offer.kept.length&&(!look||plan.film===look)
    $('designKept').hidden=!stays
    $('designKept').textContent=stays?t('design.this.plan.keeps.its',{choices:offer.kept.map(v=>
      v.name+': '+v.value).join(' · ')}):''
    if(k==='garden'){
      paintGarden($('designGarden'),garden,catalog.garden,paint,()=>saving)
      list.replaceChildren()
      return paint()
    }
    if(k==='plot'){
      paintPlot($('designPlot'),plot,{changed:()=>{error='';paint()},disabled:()=>saving,
        readMap:file=>api('osm',file,undefined,revision),
        upload:(file,unit)=>api('plot'+(unit?'?unit='+unit:''),file,undefined,revision)})
      list.replaceChildren()
      return paint()
    }
    if(k==='look'){
      const card=(id,name,text,photo)=>'<button data-choice="'+esc(id)+'">'+(photo?'<img alt="" src="'+photo+'">':'')+
        '<b>'+esc(name)+'</b><small>'+esc(text)+'</small></button>'
      const photo=id=>catalog.previews.includes('film-'+id)?'/catalog/preview/film-'+id+'.webp':''
      list.innerHTML=Object.keys(offers).map(id=>card(id,catalog.film[id].label,catalog.film[id].detail,photo(id))).join('')+
        (offer.kept.length&&!ready?card('',t('design.current.plan.look'),t('design.keep.the.plan.as'),
          ''):'')
      return paint()
    }
    list.innerHTML=Object.entries(catalog[k]).map(([key,v])=>{
      const pic=k==='groups'?'':'<img alt="" src="/catalog/'+esc(k+'-'+key)+'.webp">'
      const colors=v.colors?.map(c=>(/^#[0-9a-fA-F]{6}$/.test(c)?'<i style="background:'+c+'"></i>':'')).join('')||''
      return '<button data-choice="'+esc(key)+'">'+pic+'<b>'+esc(v.name)+'<span>'+colors+'</span></b><small>'+esc(v.description)+'</small></button>'
    }).join('')
    if(!rooms.length&&k==='groups')$('designHelp').textContent=t('design.use.the.room.tool')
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
  const repaint=()=>{
    const selected=select.value
    roomOptions()
    select.value=selected
    show(tab)
  }
  onLanguage(repaint)
  dialog.onclose=()=>{
    request++
    document.removeEventListener('planfilm-language',repaint)
  }
  $('designApply').onclick=async()=>{
    let next={...(preview||plan)}
    if(lookChanged())next=dressed(next,offers[look])
    // The garden switches and the plot share the plan's site; each keeps what the other wrote.
    if(garden.changed)next.site={...gardenSite(garden),...(next.site?.plot&&{plot:next.site.plot}),...(next.site?.around&&{around:next.site.around})}
    if(plot.changed||plot.map){
      const {plot:before,around,...site}=next.site||{},own=plotSite(plot),near=follow(around,before?.corners,own?.corners)
      next.site={...site,...(own&&{plot:own}),...(near&&{around:near})}
    }
    if(styles.furnishing!==(plan.furnishing||'avlu'))next.furnishing=styles.furnishing
    if(styles.environment&&!lookChanged())next.environment=styles.environment
    saving=true;paint()
    try{
      const report=plot.map||plot.removeMap?
        await applyMap(next.site,plot,body=>api('osm/place',body,undefined,revision)):null
      await apply(next,revision,report);dialog.close()
    }
    catch(e){error=e.message}
    finally{saving=false;paint()}
  }
  $('preview').querySelector('video')?.pause()
  show('look')
  dialog.showModal()
}
