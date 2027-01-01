import {t,tn,labels,onLanguage,requestHeaders,localized} from './lang.js'
import {px,groundRoute,paintRoute,importBounds} from './overlay.js'
import {draw,bbox,length,rooms,items,openings,fmt,escape as esc,mediaURL,decimal,typed,roomName,
  floorName,
  straightened,straightenedLabel} from './plan.js'
import {openRoute} from './route.js'
import {openDesign,dressed,plain} from './design.js'
const $=id=>document.getElementById(id), svg=$('drawing')
const paths={
  split:'M12 3v18M8 8l-4 4 4 4m8-8 4 4-4 4',
  motion:'M2 5h14v14H2zM16 10l6-4v12l-6-4z',
  compass:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM17 7l-3 7-7 3 3-7z',
  walk:'M15 4a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM5 13l2-4 5-2 4 5 4 1M12 7l-2 7 5 3 1 5m-6-8-2 5-4 2',
  previous:'M14 6l-6 6 6 6',next:'M10 6l6 6-6 6',
  upload:'M4 15v5h16v-5M12 16V3m-5 5 5-5 5 5',download:'M4 15v5h16v-5M12 3v13m-5-5 5 5 5-5',
  edit:'M14 6l4 4M3 21l5-1L21 7l-4-4L4 16z',cube:'M12 2 21 7v10l-9 5-9-5V7zM3 7l9 5 9-5m-9 5v10',
  plan:'M10 21H3V3h18v18h-6M3 10h6m3 0h3m0-7v12m0-5h6',layers:'m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  plus:'M5 12h14M12 5v14',minus:'M5 12h14',fit:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  undo:'m8 5-5 5 5 5M3 10h11a6 6 0 0 1 6 6v3',redo:'m16 5 5 5-5 5m5-5H10a6 6 0 0 0-6 6v3',
  image:'M3 3h18v18H3zM3 17l5-5 4 4 5-6 4 4M8 7h1v1H8z',text:'M4 7V4h16v3M12 4v16m-4 0h8',
  ruler:'M2 16 16 2l6 6L8 22zM6 12l3 3m1-7 2 2m2-6 3 3',external:'M6 18 18 6M7 6h11v11',
  close:'M5 5l14 14M5 19 19 5',select:'M4 3l16 9-8 1-4 8z',pan:'M9 12V5a1.5 1.5 0 0 0-3 0v8l-2-2q-3-1-2 2l5 7q2 2 7 2 7 0 7-7V9a1.5 1.5 0 0 0-3 0v3-7a1.5 1.5 0 0 0-3 0v6-8a1.5 1.5 0 0 0-3 0v8-7a1.5 1.5 0 0 0-3 0',
  walls:'M2 5h20v14H2zM2 12h20M8 5v7m8-7v7m-4 0v7',rooms:'M3 3h18v18H3zM8 12h8m-4-4v8',
  openings:'M2 21h20M5 21V3h14v18M14 13h1',items:'M5 10V7q0-3 3-3h8q3 0 3 3v3M3 18v-6a2 2 0 0 1 4 0v2h10v-2a2 2 0 0 1 4 0v6H3zm2 0v2m14-2v2',
  delete:'M4 6h16M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',check:'M4 12l5 5L20 6',
  agent:'m12 2 2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6z'
}
const icon=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon))
const toolNames=labels({select:'app.select.and.move.v',pan:'app.pan.h',walls:'app.wall.d',rooms:
  'app.room.o',openings:'app.door.window.k',items:'app.furniture.m',ruler:'app.measure.distance.r'})
const hints=labels({walls:'app.drag.to.draw.a',rooms:'app.drag.between.two.corners',openings:
  'app.click.a.wall.to',items:'app.click.the.plan.to',ruler:'app.drag.to.measure'})
function toolsPaint(){
  $('tools').innerHTML=Object.keys(toolNames).map(t=>(['walls','ruler'].includes(t)?'<hr>':
    '')+`<button data-tool="${t}" title="${toolNames[t]}"><i>${icon(t)}</i></button>`).join('')
  $('tools').querySelectorAll('button[title]').forEach(b=>b.setAttribute('aria-label',b.title))
}
toolsPaint()
function paintButtonTitles(){
  document.querySelectorAll('button[title]:not([data-t-aria-label])').forEach(b=>
    b.setAttribute('aria-label',b.title))
}
paintButtonTitles()
const viewNames=labels({iso:'app.isometric',top:'app.top.view',interior:'app.interior'})
const scenes={
  iso:'M4 25 32 10 60 25 32 40zM4 25V15l28-14 28 14v10M32 1v9m-17 9 14 8v9m-14-17v9m29-13-8 5v9m8-14v9l-8 5-9-5M4 15l13 7m43-7-8 5v9',
  top:'M8 4h48v34H8zM8 22h17m5 0h4V4m0 15h10m5 0h7M14 9h12v8H14zM40 23h11v11H40zM14 28h12v5H14z',
  interior:'M5 4h54v35H5zM5 4l15 9v15L5 39m54-35-15 9v15l15 11M20 13h24M20 28h24m-18-12h12v8H26zm6 0v8M9 13l7 4v10l-7 5zM35 34v-6l4-3h9l4 4v5z'
}
function viewsPaint(){
  $('views').innerHTML=Object.keys(scenes).map(k=>`<button data-view="${k}">`+
    '<svg viewBox="0 0 64 44" stroke="currentColor" stroke-width="1.5" '+
    `stroke-linejoin="round" fill="none"><path d="${scenes[k]}"/></svg>`+
    `${viewNames[k]}</button>`).join('')
}
viewsPaint()
const ui={floor:0,view:'iso',quality:'draft',mode:'plan',tool:'select',zoom:1,dx:0,dy:0,dims:true,labels:true,source:false,selected:null}
let state={},plan,history=[],future=[],drag,toastTimer,saveTimer,pollTimer,dirty=false,locked=false,saveJob=Promise.resolve(),generation=0
let proposal=null, proposalRevision=null, compare='after', adviceRequest=null, activeRender=null, adviceStopping=false
const floor=()=>((proposal&&compare==='after'?proposal:plan).floors[ui.floor])
const output=(v=ui.view)=>{
  const rows=state.outputs?.filter(o=>o.floor===ui.floor&&o.view===v)
  if(!rows?.length)return null
  return Object.assign({},...rows.slice().reverse().map(o=>Object.fromEntries(Object.entries(o).filter(([,v])=>v!=null))))
}
const snap=n=>Math.round(n*20)/20
const copy=o=>JSON.parse(JSON.stringify(o))
const snapshot=()=>({plan:copy(plan),floor:ui.floor})
const busy=()=>locked||state.busy||!!proposal
const canTour=mode=>ui.floor===0&&ui.view==='interior'&&!!plan?.tour&&
  (mode!=='walk'||(Array.isArray(plan.tour.walk)&&plan.tour.walk.length>0))
const tourModes=['tour','showcase','explore','walk','exterior']
const mediaNames=labels({still:'app.render',clip:'app.camera.clip',assembly:
  'app.assembly.animation',tour:'app.villa.tour',showcase:'app.showcase.tour',explore:
  'app.exploration.tour',walk:'app.walkthrough',exterior:'app.garden.shot'})
const movieLabels=labels({clip:'app.camera.move',assembly:'app.assembly.animation',tour:
  'app.15.second.villa.tour',showcase:'app.25.second.showcase.tour',explore:'app.exploration.tour',
  walk:'app.continuous.walkthrough.starting.from',exterior:'app.5.second.garden.shot'})
function checkPlan(value){
  // Only numeric geometry may enter SVG attributes. Text is escaped on display.
  const numeric=(list,count)=>Array.isArray(list)&&list.length===count&&list.every(Number.isFinite)
  function safe(obj){
    if(typeof obj==='string')return !/[<>]/.test(obj)
    if(obj&&typeof obj==='object')return Object.values(obj).every(safe)
    return true
  }
  if(!value?.floors?.length||!safe(value))throw new Error(t('app.check.the.plan.format'))
  for(const f of value.floors){
    const invalid=f.walls.some(w=>!numeric(w,5))||
      f.rooms.some(r=>!numeric(r.rect,4)||typeof r.name!=='string')||
      f.items.some(i=>!numeric(i.rect,4)||!Number.isFinite(i.rotation??0))||
      f.openings.some(o=>!Number.isInteger(o.wall)||!f.walls[o.wall]||!numeric([o.width,o.offset],2))||
      (f.source_box&&!numeric(f.source_box,4))||(f.px_per_m&&!Number.isFinite(f.px_per_m))
    if(invalid)throw new Error(t('app.the.geometry.is.invalid'))
  }
  return value
}
const updateToggle=(key,v)=>document.querySelectorAll('[data-'+key+']').forEach(b=>{
  b.classList.toggle('on',b.dataset[key]===v)
  b.setAttribute('aria-pressed',b.dataset[key]===v)
})
function message(text){
  $('toast').textContent=text
  $('toast').hidden=false
  clearTimeout(toastTimer)
  toastTimer=setTimeout(()=>$('toast').hidden=true,3600)
}
async function api(path,body,signal,revision=state.revision){
  const opts=body ? {method:'POST',headers:{'Content-Type':body instanceof File?body.type:'application/json'},body:body instanceof File?body:JSON.stringify(body)}:{cache:'no-store'}
  if(body){
    if(!revision)throw new Error(t('app.could.not.get.the'))
    opts.headers['If-Match']='"'+revision+'"'
  }
  const response=await fetch('/api/'+path,{...opts,signal,headers:requestHeaders(opts.headers)})
  const value=localized(await response.json())
  if(!response.ok)throw new Error(value.error||t('app.the.operation.failed'))
  return value
}
function showTextures(info){
  $('textures').hidden=!info
  if(!info)return
  const names={oak:t('app.oak'),veneer:t('app.wood.veneer'),stone:t('app.stone'),linen:
    t('app.linen'),plaster:t('app.plaster'),rug:t('app.rug')}
  const {active,complete,custom}=info
  $('textures').classList.toggle('ready',complete)
  $('textureStatus').textContent=complete?t('app.texture.pack.active'):active.length?
    t('app.texture.pack.partly.active'):t('app.default.materials')
  $('textureList').textContent=active.length?t('app.textures.available.for.new',{
    textures:active.map(k=>names[k]).join(', ')})+(complete?'':t('app.defaults.are.used.for')):
    t('app.planfilm.creates.surfaces.locally')
  $('textureInstall').hidden=complete
  $('textureCustom').hidden=!custom
}
function status(){
  const fail=state.error,loading=busy()
  $('status').textContent=proposal?t('app.reviewing.proposal'):adviceStopping?
    t('app.waiting.for.the.local'):loading?t('app.working'):fail?t('app.warnings'):dirty?
    t('app.saving'):t('app.saved.locally')
  $('status').className=fail?'bad':(loading||dirty)?'busy':''
  $('error').textContent=fail||''
  $('error').hidden=!fail
  $('start').disabled=loading||!state.blender
  const making=state.busy&&activeRender?.media
  $('start').querySelector('span').textContent=making==='still'?t('app.rendering'):t('app.render2')
  $('motion').disabled=loading||!state.blender||ui.view==='top'
  $('motion').querySelector('span').textContent=making==='clip'?t('app.preparing.clip'):
    ui.view==='top'?t('app.choose.an.isometric.or'):t('app.6.sec.camera.move')
  $('assembly').hidden=ui.view!=='iso'
  $('assembly').disabled=loading||!state.blender||ui.view!=='iso'
  $('assembly').querySelector('span').textContent=making==='assembly'?t('app.preparing.assembly'):
    t('app.6.sec.assembly.animation')
  $('tourChoices').hidden=$('tourInfo').hidden=!canTour()
  const hasWalk=Array.isArray(plan?.tour?.walk)&&!!plan.tour.walk.length
  $('walk').hidden=!hasWalk
  const routeIssue=dirty?null:state.routeIssue
  for(const k of tourModes)$(k).disabled=!!routeIssue||loading||!state.blender||!canTour(k)||ui.quality==='cinema'
  const walkIssue=routeIssue||(!dirty&&state.walkIssue)
  $('walk').disabled=!!walkIssue||loading||!state.blender||!hasWalk||ui.quality==='cinema'
  $('routeButton').disabled=$('design').disabled=loading||!plan
  $('connect').disabled=locked||!!proposal||!plan
  connectionStatus()
  const seconds=hasWalk&&!walkIssue?(684+plan.tour.walk.reduce((n,p)=>n+(Number(p?.frames)||0),0))/24:0
  $('routeHint').textContent=walkIssue||(hasWalk?
    (ui.quality==='cinema'?t('app.choose.draft.or.high'):fmt(seconds)+t('route.sec')+' · '+(dirty?
      t('app.checking.route'):state.outputs?.some(o=>o.walk)?t('app.the.walkthrough.is.ready'):
      t('app.the.route.is.ready'))):
    t('app.pick.the.entrance.and'))
  $('routeHint').classList.toggle('danger',!!walkIssue)
  $('tour').textContent=making==='tour'?t('app.preparing'):t('app.15.sec.villa.tour')
  $('showcase').textContent=making==='showcase'?t('app.preparing'):t('app.25.sec.showcase.tour')
  $('exterior').textContent=making==='exterior'?t('app.preparing'):t('app.5.sec.garden.shot')
  $('explore').querySelector('span').textContent=making==='explore'?t('app.preparing'):
    t('app.exploration.tour')
  $('walk').querySelector('span').textContent=making==='walk'?t('app.preparing.walkthrough'):
    t('app.from.plan.to.walkthrough')
  $('tourInfo').classList.toggle('danger',!!routeIssue)
  const tip=canTour('walk')?t('app.pick.rooms.for.the'):
    t('app.explore.floors.rooms.and')
  $('tourInfo').textContent=routeIssue?routeIssue:ui.quality==='cinema'?
    t('app.choose.draft.or.high2'):
    (ui.quality==='draft'?'540p':'1080p')+' · '+tip+t('app.facade.and.landscaping.are')
  // Room-name reading as a whole (Windows reader or Tesseract); shown only when the user can act.
  const ocr = $('ocrStatus')
  if (ocr) {
    const reader = state.ocr && state.ocr.reader, turkish = state.ocr && state.ocr.turkish
    ocr.textContent = reader === 'none' ? t('app.room.names.could.not')
      : turkish !== false ? ''
      : reader === 'windows' ? t('app.turkish.letters.in.room')
      : t('app.turkish.letters.in.room2')
    ocr.hidden = !ocr.textContent
  }
  $('engine').hidden=!!state.blender
  $('engine').textContent=t('app.check.your.blender.installation')
  showTextures(state.textures)
  for(const k of ['load','name','addFloor','example','suggest'])$(k).disabled=loading
  $('review').hidden=!proposal
  $('accept').disabled=$('reject').disabled=locked
  $('assistant').hidden=!!proposal
  document.querySelector('[data-mode="render"]').disabled=!!proposal
  document.querySelectorAll('[data-view],[data-tool]').forEach(el=>el.disabled=!!proposal)
  $('undo').disabled=loading||!history.length
  $('redo').disabled=loading||!future.length
  $('properties').querySelectorAll('input,select,button').forEach(el=>el.disabled=loading)
  $('progress').textContent=state.busy?t('app.running'):''
  $('badge').hidden=!state.outputs?.length
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('ready',!!output(b.dataset.view)))
  $('cinemaInfo').hidden=ui.quality!=='cinema'
  $('cinemaInfo').textContent=t('app.2304.1440.clip.720p')+(plan?.environment?
    t('app.uses.your.chosen.3d'):state.textures?.woodland?t('app.the.4k.forest.view'):
    t('app.choose.a.garden.under'))
  $('agents').innerHTML=(state.agents||[]).map(a=>{
    const statusText={done:t('app.done'),running:t('app.running'),waiting:t('app.waiting'),error:
      t('app.error')}[a.status]||a.status
    const cls={done:'good',error:'bad',running:'wait'}[a.status]||''
    return `<div class="agent ${cls}"><i>${icon(cls==='good'?'check':'agent')}</i><span>${esc(a.name)}<small>${esc(a.detail)}</small></span><b>${esc(statusText)}</b></div>`
  }).join('')
}
function poll(){
  clearTimeout(pollTimer)
  if(!state.busy)return
  pollTimer=setTimeout(async()=>{
    try{
      const previous=state.outputs
      const next=await api('state')
      if(next.revision!==state.revision){
        // A different tab replaced the project before the final poll. Never use
        // its revision for the current editor's plan.
        activeRender=null
        adviceStopping=false
        state.busy=false
        state.outputs=[]
        state.error=t('app.the.plan.changed.in')
        refresh()
        message(state.error)
        return
      }
      state=next
      if(!state.busy){
        if(!state.error&&!adviceStopping&&state.outputs?.length){
          const made=activeRender||state.outputs[0]
          ui.floor=made.floor
          ui.view=made.view
          // A reload during rendering loses activeRender. Find the new file in the merged row.
          const old=previous?.find(o=>o.floor===made.floor&&o.view===made.view)
          const fields={still:'url',clip:'movie',assembly:'assembly',...Object.fromEntries(tourModes.map(k=>[k,k]))}
          ui.media=made.media||Object.keys(fields).find(k=>made[fields[k]]&&made[fields[k]]!==old?.[fields[k]])||'still'
          ui.bounds=bbox(floor())
          ui.mode='render'
          message(t('app.is.ready',{output:mediaNames[ui.media]}))
        }
        activeRender=null
        adviceStopping=false
      }
      if(state.busy)status()
      else refresh()
    }catch(e){message(e.message)}
    poll()
  },1200)
}
function save(){
  clearTimeout(saveTimer)
  saveTimer=null
  const rev=generation, data=copy(plan)
  saveJob=saveJob.then(()=>api('plan',data)).then(s=>{
    // Later edits may already be queued. Chain them to this successful write
    // without replacing newer local changes with the earlier response.
    state.revision=s.revision
    if(generation===rev){state=s;dirty=false;status()}
  }).catch(e=>{
    if(generation===rev){state.error=e.message;status();message(e.message)}
  })
}
async function flushSave(){
  if(dirty&&saveTimer)save()
  await saveJob
  if(dirty)throw new Error(state.error||t('app.the.plan.could.not'))
}
function remember(before){
  history.push(before)
  if(history.length>80)history.shift()
  future=[]
}
function changed(before){
  if(JSON.stringify(before.plan)===JSON.stringify(plan))return
  remember(before)
  pending()
}
function pending(){
  dirty=true
  state.outputs=[]
  state.error=null
  ++generation
  clearTimeout(saveTimer)
  saveTimer=setTimeout(save,470)
  refresh()
}
function undo(stack,other){
  if(!stack.length||busy())return
  other.push(snapshot())
  const v=stack.pop()
  plan=v.plan
  if(ui.floor!==v.floor){ui.floor=v.floor;fit()}
  ui.selected=null
  ui.mode='plan'
  pending()
}
function fit(){
  ui.bounds=bbox(floor())
  ui.zoom=1;ui.dx=0;ui.dy=0
  paint()
}
function paint(){
  if(!plan||ui.mode!=='plan')return
  ui.underlay=plan.floors[ui.floor-1]
  draw(svg,floor(),ui)
  $('percent').textContent=Math.round(ui.zoom*100)+'%'
}
function zoom(mult,x=svg.clientWidth/2,y=svg.clientHeight/2){
  const prev=ui.zoom,{tx,ty,scale}=ui.camera
  ui.zoom=Math.min(8,Math.max(.18,ui.zoom*mult))
  const [a,b,w,h]=ui.bounds
  ui.dx+=(x-tx-(a+w/2)*scale)*(1-ui.zoom/prev)
  ui.dy+=(y-ty-(b+h/2)*scale)*(1-ui.zoom/prev)
  paint()
}
const input=(title,key,value,type='number',attr='')=>`<label>${title}<input data-field="${key}" type="text" ${attr} ${type==='number'?'inputmode="decimal" autocomplete="off"':''} value="${esc(type==='number'?typed(value):value)}"></label>`
const select=(title,key,map,value)=>`<label class="wide">${title}<select data-field="${key}">${Object.keys(map).map(k=>`<option value="${k}" ${k==value?'selected':''}>${map[k]}</option>`).join('')}</select></label>`
function properties(){
  const f=floor(),s=ui.selected
  let title=t('app.floor.details'),body='',extra=''
  if(!s){
    const area=f.rooms.reduce((sum,r)=>sum+r.rect[2]*r.rect[3],0)
    const stats=[[fmt(area)+' m²',t('app.total.area')],[new Set(f.rooms.map(r=>r.name)).size,
      t('app.stats.rooms')],[f.walls.length,t('app.stats.walls')],
      [f.items.length,t('app.stats.items')]]
    extra='<div class="stats">'+stats.map(([n,label])=>`<div><strong>${n}</strong><small>${label}</small></div>`).join('')+'</div>'
    body=input(t('app.floor.name'),'name',floorName(f.name),'text')+
      input(t('app.height.m'),'height',f.height)
  }else{
    const v=f[s.type][s.index]
    title={walls:t('app.wall'),rooms:t('app.room'),openings:t('app.opening'),items:
      t('app.furniture')}[s.type]
    if(v.rect){
      if(s.type==='rooms')body+=input(t('app.room.name'),'name',roomName(v),'text')
      else body+=select(t('app.orientation'),'rotation',{0:'0°',90:'90°',180:'180°',270:'270°'},
        v.rotation||0)
      body+=select(t('app.type'),'kind',s.type==='rooms'?rooms:items,v.kind)
      body+=['X (m)','Y (m)',t('app.width.m'),t('app.length.m')].map((k,i)=>input(k,i,v.rect[
        i])).join('')
    }else if(s.type==='walls'){
      body=['X₁ (m)','Y₁ (m)','X₂ (m)','Y₂ (m)',t('app.thickness.m')].map((k,i)=>input(k,i,v[
        i])).join('')+`<span class="label">${t('app.wall.length')}<strong>${
        fmt(length(v))} m</strong></span>`
      body+=select(t('app.building.element'),'parapet',{0:t('app.wall'),1:t('app.railing')},
        f.parapets?.includes(s.index)?1:0)
    }else{
      body=select(t('app.type'),'kind',openings,v.kind)+input(t('app.centre.m'),'offset',
        v.offset)+input(t('app.width.m2'),'width',v.width)+input(t('app.sill.m'),'sill',
        v.sill??(v.kind==='window'?.86:0))+input(t('app.height.m'),'height',
        v.height??(v.kind==='window'?1.38:2.18))
    }
    body+=`<button id="remove" class="plain danger wide"><i>${icon('delete')}</i>`+
      t('app.delete.selection')+'</button>'
  }
  const planNotes=state.planNotes??plan.notes
  const notes=Array.isArray(planNotes)&&planNotes.length
    ?`<details ${ui.source?'open':''}><summary>${t('app.plan.notes',{count:planNotes.length})}`+
      `</summary>${planNotes.map(n=>'<p>'+esc(n)+'</p>').join('')}</details>`
    :''
  const clear=s?`<button id="clear" title="${t('app.clear.selection')}"><i>`+
    icon('close')+'</i></button>':''
  $('properties').innerHTML=`<h2>${title}${clear}</h2>${extra}`+
    `<div class="fields">${body}</div>${s?'':notes}`
  if(s){
    $('remove').onclick=remove
    $('clear').onclick=()=>{ui.selected=null;refresh()}
  }
}
// The comparison is scoped to this dialog. The selected file never enters
// application state, a form submission, the project JSON or the HTTP API.
let photoURL='',photoRequest=0,photoBefore=false
let photoHint=()=>t('app.choose.a.jpeg.or')
function showPhotoHint(id){
  photoHint=()=>t(id)
  $('photoHint').textContent=photoHint()
}
const detailView={zoom:1,x:0,y:0}
let dragDetail=null
function showDetail(zoom){
  const frame=$('photoFrame'),limit=50*(zoom-1)
  detailView.zoom=zoom
  frame.classList.toggle('magnified',zoom>1)
  frame.style.setProperty('--mag',zoom)
  for(const key of ['x','y']){
    detailView[key]=Math.max(-limit,Math.min(limit,detailView[key]))
    frame.style.setProperty('--pan'+key.toUpperCase(),detailView[key]+'%')
  }
  $('photoZoom').textContent=zoom+'×'
  $('photoZoom').classList.toggle('on',zoom>1)
  $('photoZoom').title=zoom===4?t('app.fit.full.frame'):t('app.zoom',{factor:zoom*2})
  $('photoZoom').setAttribute('aria-label',$('photoZoom').title)
}
$('photoZoom').onclick=()=>{
  showDetail(detailView.zoom===4?1:detailView.zoom*2)
  $('photoZoomHint').hidden=detailView.zoom===1
}
$('photoFrame').onpointerdown=e=>{
  if(detailView.zoom===1||!e.isPrimary||e.button!==0)return
  const frame=e.currentTarget,box=frame.getBoundingClientRect()
  const split=Number($('photoSplit').value)
  const divider=!$('photoOverlay').hidden&&Math.abs(e.clientX-box.left-box.width*split/100)<24
  dragDetail={id:e.pointerId,divider,box,x:e.clientX,y:e.clientY,dx:detailView.x,dy:detailView.y}
  frame.setPointerCapture(e.pointerId)
}
$('photoFrame').onpointermove=e=>{
  const d=dragDetail
  if(!d||e.pointerId!==d.id)return
  if(d.divider){
    $('photoSplit').value=(e.clientX-d.box.left)*100/d.box.width
    splitPhoto()
  }else{
    detailView.x=d.dx+(e.clientX-d.x)*100/d.box.width
    detailView.y=d.dy+(e.clientY-d.y)*100/d.box.height
    showDetail(detailView.zoom)
  }
}
$('photoFrame').onlostpointercapture=()=>{dragDetail=null}
function fitPhoto(){
  const base=$('photoBase'),stage=$('photoStage')
  if(!$('photoDialog').open||!base.naturalWidth)return
  const scale=Math.min(stage.clientWidth/base.naturalWidth,stage.clientHeight/base.naturalHeight)
  $('photoFrame').style.width=base.naturalWidth*scale+'px'
  $('photoFrame').style.height=base.naturalHeight*scale+'px'
}
new ResizeObserver(fitPhoto).observe($('photoStage'))
$('photoBase').onload=fitPhoto
$('photoBase').onerror=()=>{showPhotoHint('app.could.not.open.the')}
function splitPhoto(){
  const split=$('photoSplit')
  $('photoFrame').style.setProperty('--split',split.value+'%')
  const legend=$('photoLegend')
  split.setAttribute('aria-valuetext',`${legend.firstElementChild.textContent} %${split.value}, ${legend.lastElementChild.textContent} %${100-split.value}`)
}
$('photoSplit').oninput=splitPhoto
async function comparePhoto(src,before=false){
  const request=++photoRequest,image=new Image()
  src=mediaURL(src)
  if(!src){showPhotoHint('app.could.not.open.the2');return}
  showPhotoHint('app.opening.image')
  image.src=src
  try{
    await image.decode()
    if(request!==photoRequest)return
    if(photoURL)URL.revokeObjectURL(photoURL)
    photoURL=src.startsWith('blob:')?src:''
    $('photoSample').src=src
    $('photoOverlay').hidden=$('photoLegend').hidden=false
    $('photoSplit').value=50
    splitPhoto()
    $('photoSplit').focus({preventScroll:true})
    const base=$('photoBase')
    const crop=base.naturalWidth&&Math.abs(image.naturalWidth/image.naturalHeight-base.naturalWidth/base.naturalHeight)>.01
    photoHint=()=>t('app.drag.or.use.the')+
      (before?t('app.both.frames.are.blender'):t('app.the.photo.is.for'))+
      (crop?t('app.the.edges.were.cropped'):'')
    $('photoHint').textContent=photoHint()
  }catch{
    if(request===photoRequest)showPhotoHint('app.could.not.open.the2')
  }finally{
    if(src.startsWith('blob:')&&src!==photoURL)URL.revokeObjectURL(src)
  }
}
function photoLabels(){
  const before=photoBefore,legend=$('photoLegend')
  $('photoTitle').textContent=before?t('app.compare.lighting.and.textures'):
    t('app.photo.comparison')
  $('photoPick').hidden=before
  legend.firstElementChild.textContent=before?t('app.before'):t('app.3d.blender')
  legend.lastElementChild.textContent=before?t('app.after'):t('app.photo.reference')
  $('photoSplit').setAttribute('aria-label',before?t('app.share.of.the.previous'):
    t('app.share.of.the.blender'))
  $('photoBase').alt=before?t('app.previous.render'):t('app.blender.interior.render')
  $('photoSample').alt=before?t('app.new.render'):t('app.reference.photo')
  $('photoHint').textContent=photoHint()
  splitPhoto()
}
function openPhoto(out,before=false){
  photoBefore=before
  showDetail(1)
  $('photoZoomHint').hidden=true
  $('photoOverlay').hidden=$('photoLegend').hidden=true
  showPhotoHint('app.choose.a.jpeg.or')
  photoLabels()
  const base=mediaURL(before?out.before:out.url)
  if(base)$('photoBase').src=base;else $('photoBase').removeAttribute('src')
  showPhotoHint('app.choose.a.jpeg.or')
  $('photoDialog').showModal()
  fitPhoto()
  if(before)return comparePhoto(out.url,true)
  const photo=mediaURL(out.photo)
  if(/\.(png|jpe?g)$/i.test(photo))comparePhoto(photo)
}
$('photoPick').onclick=()=>$('photoFile').click()
$('photoFile').onchange=e=>{
  const file=e.target.files[0]
  e.target.value=''
  if(!file)return
  if(!['image/jpeg','image/png'].includes(file.type)){
    showPhotoHint('app.choose.a.jpeg.or2')
    return
  }
  comparePhoto(URL.createObjectURL(file))
}
$('photoClose').onclick=()=>$('photoDialog').close()
$('photoDialog').onclose=()=>{
  if($('photoDialog').open)return
  ++photoRequest
  $('photoOverlay').hidden=$('photoLegend').hidden=true
  $('photoBase').removeAttribute('src')
  $('photoSample').removeAttribute('src')
  if(photoURL)URL.revokeObjectURL(photoURL)
  photoURL=''
}
function chapterTime(shot){
  const seconds=Math.floor((shot.start-1)/24)
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
}
function chapterMap(box,shots,video,seek){
  const marked=shots.map((shot,i)=>({shot,i})).filter(({shot:s})=>
    Number.isInteger(s.floor)&&Number.isInteger(s.room)&&plan.floors[s.floor]?.rooms[s.room])
  if(!marked.length)return
  const dialog=$('tourMap'),map=$('tourDrawing'),levels=$('tourLevels'),links=$('tourLinks')
  const open=document.createElement('button')
  open.innerHTML=icon('layers')+t('app.pick.from.the.plan')
  open.setAttribute('aria-haspopup','dialog')
  box.querySelector('.downloads').prepend(open)
  open.onclick=()=>{
    video.pause()
    const current=shots.findIndex(s=>s.end>video.currentTime*24)
    const floors=[...new Set(marked.map(m=>m.shot.floor))]
    let active=floors.includes(shots[current]?.floor)?shots[current].floor:floors[0]
    const go=i=>{
      dialog.close()
      seek(i)
      video.play().catch(()=>{})
    }
    function paintMap(){
      const level=plan.floors[active]
      const rows=marked.filter(({shot:s})=>s.floor===active)
      const opts={zoom:1,dx:0,dy:0,bounds:bbox(level),width:1000,height:660,patternPrefix:'map-'}
      // Use a fixed drawing viewport. Small phones can have less height than the editor margins.
      draw(map,level,opts)
      const {tx,ty,scale}=opts.camera
      const [x,y,w,h]=opts.bounds
      map.setAttribute('viewBox',[tx+(x-.5)*scale,ty+(y-.5)*scale,(w+1)*scale,(h+1)*scale].join(' '))
      links.replaceChildren()
      const centers=new Map()
      for(const {shot,i} of rows){
        const button=document.createElement('button')
        const number=String(i+1).padStart(2,'0')
        const name=shot.label||shot.name
        button.textContent=number+'  '+name
        button.title=chapterTime(shot)+' · '+name
        button.setAttribute('aria-current',current===i?'step':'false')
        button.onclick=()=>go(i)
        links.append(button)
        const [a,b,c,d]=level.rooms[shot.room].rect
        const here=centers.get(shot.room)||0
        centers.set(shot.room,here+1)
        const count=rows.filter(m=>m.shot.room===shot.room).length
        const nx=tx+(a+c*.5)*scale
        const ny=ty+(b+d*(here+1)/(count+1))*scale
        const ns=map.namespaceURI
        const dot=document.createElementNS(ns,'g')
        dot.setAttribute('transform','translate('+nx+' '+ny+')')
        dot.setAttribute('class','map-pin')
        dot.setAttribute('aria-current',current===i?'step':'false')
        const tip=document.createElementNS(ns,'title')
        tip.textContent=name
        const r=scale*Math.min(.51,c*.31,d/(count+1)*.44)
        const disc=document.createElementNS(ns,'circle')
        disc.setAttribute('r',r)
        const text=document.createElementNS(ns,'text')
        text.setAttribute('y',r*.31)
        text.setAttribute('font-size',r*.86)
        text.textContent=number
        dot.append(tip,disc,text)
        dot.onclick=()=>go(i)
        map.append(dot)
      }
      for(const b of levels.children)b.setAttribute('aria-pressed',Number(b.dataset.level)===active?'true':'false')
    }
    levels.replaceChildren()
    for(const i of floors){
      const button=document.createElement('button')
      button.textContent=plan.floors[i].name
      button.dataset.level=i
      button.onclick=()=>{active=i;paintMap()}
      levels.append(button)
    }
    dialog.showModal()
    paintMap()
  }
}
$('tourMapClose').onclick=()=>$('tourMap').close()
function chapterPicker(strip,shots,seek,title){
  strip.classList.add('explore-chapters')
  const menu=document.createElement('select')
  menu.setAttribute('aria-label',t('app.chapter',{title}))
  shots.forEach((shot,i)=>menu.add(new Option(chapterTime(shot)+' · '+(shot.label||shot.name),String(i))))
  const position=document.createElement('span')
  function step(amount,label){
    const button=document.createElement('button')
    button.innerHTML=icon(amount<0?'previous':'next')
    button.title=label
    button.setAttribute('aria-label',label)
    button.onclick=()=>seek(menu.selectedIndex+amount)
    return button
  }
  const previous=step(-1,t('app.previous.chapter')),next=step(1,t('app.next.chapter'))
  menu.onchange=()=>seek(menu.selectedIndex)
  strip.append(previous,menu,position,next)
  return index=>{
    menu.selectedIndex=index
    menu.title=menu.options[index].text
    position.textContent=(index+1)+' / '+shots.length
    previous.disabled=index===0
    next.disabled=index===shots.length-1
  }
}
function addChapters(box,events,kind){
  const video=box.querySelector('video')
  const shots=events.filter(e=>e.object==='shot'&&Number.isInteger(e.start)&&e.start>=1&&e.end>=e.start)
    .sort((a,b)=>a.start-b.start)
  if(!video||!shots.length)return
  const title={explore:t('app.explore'),walk:t('app.walkthrough'),showcase:t('app.showcase')}[kind]
  const strip=document.createElement('nav')
  strip.className='chapters'
  strip.setAttribute('aria-label',t('app.chapters',{title}))
  function seek(index){
    if(!shots[index])return
    video.currentTime=(shots[index].start-1)/24
    mark()
  }
  let select
  if(kind==='explore'||kind==='walk'){
    select=chapterPicker(strip,shots,seek,title)
    chapterMap(box,shots,video,seek)
  }
  else{
    const names={plan:t('app.plan'),structure:t('app.floors'),roof:t('app.roof'),garden:
      t('app.garden'),approach:t('app.approach'),
                 entrance:t('app.entrance'),placement:t('app.layout'),living:t('app.living.room')}
    shots.forEach((shot,i)=>{
      const button=document.createElement('button')
      button.textContent=names[shot.name]||shot.name
      button.title=chapterTime(shot)+' · '+button.textContent
      button.onclick=()=>seek(i)
      strip.append(button)
    })
    select=index=>shots.forEach((_,i)=>strip.children[i].setAttribute('aria-current',index===i?'step':'false'))
  }
  let current=-1
  function mark(){
    const frame=Math.min(shots.at(-1).end,1+Math.floor(video.currentTime*24+0.0001))
    const index=shots.findIndex(s=>frame>=s.start&&frame<=s.end)
    if(index>=0&&index!==current){
      current=index
      select(index)
    }
  }
  video.after(strip)
  video.addEventListener('timeupdate',mark)
  video.addEventListener('seeked',mark)
  mark()
  const download=document.createElement('a')
  const timings={fps:24,revision:state.revision,events}
  download.href='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(timings,null,2))
  download.download={explore:'kesif',walk:'yuruyus',showcase:'sunum'}[kind]+'-olaylari.json'
  download.textContent=t('app.timeline')
  box.querySelector('.downloads').append(download)
}

function preview(){
  const out=output(),box=$('preview')
  box.classList.remove('full')
  $('renderedQuality').textContent=''
  // Only outputs whose address passes mediaURL() are offered; an invalid one is left out.
  const choices=out?[
      {id:'still',label:t('app.image'),url:out.url,blend:out.blend},
      {id:'detail',label:t('app.detail'),url:out.detail},
      {id:'clip',label:out.assembly?t('app.camera'):t('app.clip'),url:out.movie,blend:
        out.motionBlend},
      {id:'tour',label:t('app.tour'),url:out.tour,blend:out.tourBlend},
      {id:'showcase',label:t('app.showcase'),url:out.showcase,blend:out.showcaseBlend,events:
        out.showcaseEvents},
      {id:'explore',label:t('app.explore'),url:out.explore,blend:out.exploreBlend,events:
        out.exploreEvents},
      {id:'walk',label:t('app.walkthrough'),url:out.walk,blend:out.walkBlend,events:out.walkEvents},
      {id:'exterior',label:t('app.garden'),url:out.exterior,blend:out.exteriorBlend},
      {id:'assembly',label:t('app.setup'),url:out.assembly,blend:out.assemblyBlend}
    ].map(item=>({...item,url:mediaURL(item.url),blend:mediaURL(item.blend)})).filter(item=>item.url):[]
  if(choices.length){
    const selected=choices.find(item=>item.id===ui.media)||choices[0]
    const movie=movieLabels[selected.id]
    const quality=out[selected.id+'Quality']||out.quality
    const label={draft:t('app.draft'),final:t('app.high'),cinema:t('app.cinematic')}[quality]||
      (/^(\d{3,4}p|4k)$/.test(quality)?quality:'')
    $('renderedQuality').textContent=selected.id==='detail'?t('app.detail.close.up'):label?
      selected.label+' · '+label:''
    const tabs=choices.length>1
      ?`<div class="seg media-select" role="group" aria-label="${t('app.render.outputs')}">`+
        choices.map(item=>`<button data-media="${item.id}">${
          item.label}</button>`).join('')+'</div>'
      :''
    const media=movie
      ?`<video src="${esc(selected.url)}" aria-label="${
        movie}" controls playsinline preload="metadata"></video>`
      :`<img alt="${t('app.view.render',{view:viewNames[ui.view]})}" src="${esc(selected.url)}"`+
        ` title="${t('app.enlarge')}">`
    const links=[[movie?'MP4':'PNG',selected.url],['BLEND',selected.blend],
      ['GLB',selected.id==='detail'||tourModes.includes(selected.id)?null:mediaURL(out.glb)]]
    const downloads=links.filter(([,url])=>url).map(([name,url])=>
      `<a href="${esc(url)}" download><i>${icon('download')}</i>${name}</a>`).join('')
    box.innerHTML=`${tabs}${media}<div class="downloads">`+
      `<button data-back>${t('app.back.to.plan')}</button>${downloads}</div>`
    if(selected.events?.length)addChapters(box,selected.events,selected.id)
    if(selected.id==='still'&&out.url&&ui.view==='interior'){
      for(const before of mediaURL(out.before)?[false,true]:[false]){
        const button=document.createElement('button')
        button.id=before?'renderCompare':'photoCompare'
        button.innerHTML='<i>'+icon('split')+'</i>'+(before?t('app.before.after'):
          t('app.photo.comparison'))
        button.setAttribute('aria-haspopup','dialog')
        button.onclick=()=>openPhoto(out,before)
        box.querySelector('[data-back]').after(button)
      }
    }
    if(!movie)box.querySelector('img').onclick=()=>box.classList.toggle('full')
    updateToggle('media',selected.id)
    box.querySelectorAll('[data-media]').forEach(b=>b.onclick=()=>{
      ui.media=b.dataset.media
      preview()
      box.querySelector('[data-media].on')?.focus()
    })
  }else{
    const waiting=t('app.in.progress',{output:mediaNames[activeRender?.media||'still']})
    const title=state.busy?waiting:t('app.no.render.for.this')
    const detail=state.busy?t('app.this.can.take.a'):t('app.pick.a.camera.view')
    box.innerHTML=`<div class="empty"><i>${icon('cube')}</i><h3>${title}</h3><p>${detail}</p>`+
      `<button data-back>${t('app.back.to.floor.plan')}</button></div>`
  }
  box.querySelector('[data-back]').onclick=()=>mode('plan')
}
function refresh(){
  if(!plan)return
  const rendering=ui.mode==='render'
  $('name').value=plan.name
  $('floors').innerHTML=plan.floors.map((f,i)=>
    `<button data-floor="${i}">${esc(floorName(f.name))}</button>`).join('')
  $('source').hidden=!(ui.url&&floor().source_box)
  $('lower').hidden=ui.floor<1
  $('addFloor').hidden=rendering
  document.querySelectorAll('.edit').forEach(el=>el.hidden=rendering)
  svg.toggleAttribute('hidden',rendering);$('preview').hidden=!rendering
  if(!rendering){
    $('preview').querySelector('video')?.pause()
    $('renderedQuality').textContent=''
  }
  document.querySelector('[data-quality="cinema"]').hidden=ui.view!=='interior'
  if(ui.quality==='cinema'&&ui.view!=='interior')ui.quality='final'
  for(const key of ['mode','view','floor','tool','quality'])updateToggle(key,String(ui[key]))
  for(const k of ['source','dims','labels','lower'])$(k).classList.toggle('on',!!ui[k])
  svg.setAttribute('class',ui.tool==='pan'?'pan':ui.tool==='select'?'':'draw')
  $('hint').hidden=rendering||!hints[ui.tool]
  $('hint').textContent=hints[ui.tool]||''
  if(proposal){
    updateToggle('compare',compare)
    const old=plan.floors[ui.floor],next=proposal.floors[ui.floor]
    const changedNames=old.rooms.filter((r,i)=>next.rooms[i]?.name!==r.name||next.rooms[i]?.kind!==r.kind).length
    const camera=proposal.camera_suggestions?.find?.(c=>c.floor===ui.floor)
    const detail=camera?t('app.camera2',{room:next.rooms[camera.room]?roomName(next.rooms[
      camera.room]):
      t('app.interior'),reason:camera.reason})+' ':''
    $('changes').textContent=
      t('app.furniture.on.this.floor',{before:old.items.length,after:next.items.length})+' '+
        (changedNames?
      tn('app.count.rooms.updated',changedNames)+' ':'')+detail+t('app.accept.to.apply.the')
  }
  if(rendering)preview()
  else paint()
  properties()
  status()
}
function mode(m){
  ui.mode=m;ui.selected=null;ui.tool='select';ui.sketch=''
  if(m==='render'&&!output())ui.view=state.outputs?.find(o=>o.floor===ui.floor)?.view||ui.view
  refresh()
}
function reset(s,show=true){
  plan=checkPlan(s.plan);state=s;history=[];future=[];dirty=false
  ui.floor=0
  ui.media='still'
  ui.url=s.source
  ui.source=!!s.source
  ui.view=state.outputs?.find(o=>o.floor===0)?.view||(plan.tour?.walk?.length?'interior':'iso')
  ui.mode='plan'
  fit()
  mode(show&&output()?'render':'plan')
  poll()
}

function remove(){
  const s=ui.selected
  if(!s||busy())return
  const before=snapshot(),f=floor()
  const entry=ui.floor===0&&plan.tour?f.openings[plan.tour.entry]:null
  f[s.type].splice(s.index,1)
  if(s.type==='rooms'&&Array.isArray(plan.tour?.walk)){
    for(const stop of plan.tour.walk){
      if(stop?.floor!==ui.floor)continue
      if(stop.room===s.index){delete stop.room;delete stop.floor}
      else if(stop.room>s.index)stop.room--
    }
  }
  if(s.type==='walls'){
    f.openings=f.openings.filter(o=>o.wall!==s.index)
    f.openings.forEach(o=>{if(o.wall>s.index)o.wall--})
    if(Array.isArray(f.parapets))f.parapets=f.parapets.filter(i=>i!==s.index).map(i=>i>s.index?i-1:i)
  }
  if(entry){
    const index=f.openings.indexOf(entry)
    if(index<0)delete plan.tour
    else plan.tour.entry=index
  }
  ui.selected=null
  changed(before)
}
$('properties').onchange=e=>{
  if(busy())return
  const el=e.target,key=el.dataset.field,s=ui.selected
  const before=snapshot(),v=s?floor()[s.type][s.index]:floor()
  let val=['name','kind'].includes(key)?el.value.trim():decimal(el.value)
  if(typeof val==='string'&&/[<>]/.test(val)){properties();
    return message(t('app.avoid.angle.brackets'))}
  if(val===''||Number.isNaN(val)){properties();return}
  if(key==='parapet'){
    floor().parapets=(floor().parapets||[]).filter(i=>i!==s.index)
    if(val)floor().parapets.push(s.index)
  }else if(/^\d$/.test(key)){
    if(v.rect)v.rect[key]=+key>1?Math.max(.1,val):val
    else{
      const parallel=v[0]===v[2]?0:1
      if(+key%2===parallel && +key<4)v[(+key+2)%4]=val
      v[key]=key==='4'?Math.max(.05,val):val
      if(length(v)<.1){plan=before.plan;properties();return}
    }
  }else{
    if(['width','height'].includes(key))val=Math.max(.1,val)
    if(!s&&key==='height')val=Math.min(12,Math.max(1.5,val))
    if(key==='sill')val=Math.max(0,val)
    v[key]=val
    if(key==='kind'&&s.type==='openings'){
      v.sill=val==='window'?.9:0;v.height=val==='window'?1.35:2.15
    }
  }
  if(s?.type==='openings')clampOpening(v)
  if(s?.type==='walls')for(const o of floor().openings)if(o.wall===s.index)clampOpening(o)
  changed(before)
}
function clampOpening(o){
  const len=length(floor().walls[o.wall])
  o.width=Math.min(len,o.width)
  o.offset=Math.min(len-o.width/2,Math.max(o.width/2,o.offset))
}
function wallPosition(i,[x,y]){
  const line=floor().walls[i],[a,b,c,d]=line
  return snap(((x-a)*(c-a)+(y-b)*(d-b))/length(line))
}
function choose(t){
  ui.selected=null;ui.sketch='';ui.tool=t
  refresh()
}
function point(e){
  const {tx,ty,scale}=ui.camera,{left,top}=svg.getBoundingClientRect()
  return [snap((e.clientX-left-tx)/scale),snap((e.clientY-top-ty)/scale)]
}
svg.onpointerdown=e=>{
  if(e.button===2||drag||!plan)return
  const p=point(e),target=e.target.closest('[data-index]')
  let tool=e.button===1||busy()?'pan':ui.tool
  const hit=target?{type:target.dataset.type,index:+target.dataset.index}:null
  if(tool==='select'){
    ui.selected=hit
    if(!hit)tool='pan'
  }
  if(tool==='openings'||tool==='items'){
    if(tool==='openings'&&hit?.type!=='walls')return message(t('app.select.a.wall.line'))
    const before=snapshot()
    const obj=tool==='items'?{rect:[snap(p[0]-1),snap(p[1]-.45),2,.9],kind:'sofa',rotation:0}
      :{kind:'door',width:.9,sill:0,height:2.15,wall:hit.index,offset:wallPosition(hit.index,p)}
    if(tool==='openings')clampOpening(obj)
    floor()[tool].push(obj)
    ui.selected={type:tool,index:floor()[tool].length-1}
    ui.tool='select'
    changed(before)
    return
  }
  svg.setPointerCapture(e.pointerId)
  drag={tool,p,id:e.pointerId,cx:e.clientX,cy:e.clientY,dx:ui.dx,dy:ui.dy,before:snapshot()}
  paint()
}
svg.onpointermove=e=>{
  if(!plan)return
  const p=point(e)
  $('cursor').textContent='X '+fmt(p[0])+' m   ·   Y '+fmt(p[1])+' m'
  if(!drag||drag.id!==e.pointerId)return
  const {tool,p:[x,y],before}=drag,dx=snap(p[0]-x),dy=snap(p[1]-y)
  if(tool==='pan'){
    ui.dx=drag.dx+e.clientX-drag.cx;ui.dy=drag.dy+e.clientY-drag.cy
  }else if(tool==='select'){
    if(!drag.moved&&Math.hypot(e.clientX-drag.cx,e.clientY-drag.cy)<4)return
    drag.moved=true
    const s=ui.selected,obj=floor()[s.type][s.index],orig=before.plan.floors[ui.floor][s.type][s.index]
    const shift=(n,d)=>Number((n+d).toFixed(6))
    if(obj.rect){obj.rect[0]=shift(orig.rect[0],dx);obj.rect[1]=shift(orig.rect[1],dy)}
    else if(s.type==='walls')for(let i=0;i<4;i++)obj[i]=shift(orig[i],i%2?dy:dx)
    else {obj.offset=shift(orig.offset,wallPosition(obj.wall,p)-wallPosition(obj.wall,[x,y]));clampOpening(obj)}
  }else if(tool==='rooms'){
    drag.obj={name:t('plan.room.number',{number:floor().rooms.length+1},'tr'),kind:'other',rect:[
      Math.min(x,p[0]),Math.min(y,p[1]),Math.abs(dx),Math.abs(dy)]}
    ui.sketch={rect:[drag.obj.rect[0],drag.obj.rect[1],Math.abs(dx),Math.abs(dy)]}
    $('hint').textContent=fmt(Math.abs(dx))+' × '+fmt(Math.abs(dy))+' m'
  }else{
    const a=tool==='ruler'||Math.abs(dx)>Math.abs(dy)?p[0]:x,b=tool==='ruler'||Math.abs(dy)>=Math.abs(dx)?p[1]:y
    drag.obj=[x,y,a,b,.16]
    ui.sketch={line:[x,y,a,b]}
    $('hint').textContent=fmt(length(drag.obj))+' m'
  }
  paint()
}
svg.onpointerup=e=>{
  if(!drag||drag.id!==e.pointerId)return
  const {tool,before,obj}=drag
  drag=null
  if(tool==='ruler')return
  ui.sketch=''
  if(obj && (tool==='rooms'?Math.min(...obj.rect.slice(2))>=.2:length(obj)>=.2)){
    floor()[tool].push(obj)
    ui.selected={type:tool,index:floor()[tool].length-1}
    ui.tool='select'
  }
  if(tool==='pan'||JSON.stringify(before.plan)===JSON.stringify(plan))refresh()
  else changed(before)
}
function cancelDrag(){
  if(drag){plan=drag.before.plan;drag=null}
  choose('select')
}
svg.onpointercancel=cancelDrag
svg.onwheel=e=>{e.preventDefault();if(plan&&!drag)zoom(e.deltaY<0?1.12:1/1.12,e.offsetX,e.offsetY)}
$('tools').onclick=e=>{const t=e.target.closest('[data-tool]');if(t)choose(t.dataset.tool)}
$('mode').onclick=e=>{const t=e.target.closest('[data-mode]');if(t&&plan)mode(t.dataset.mode)}
$('views').onclick=e=>{
  const t=e.target.closest('[data-view]')
  if(t){ui.view=t.dataset.view;ui.media='still';if(output())mode('render');else refresh()}
}
$('quality').onclick=e=>{if(e.target.dataset.quality){ui.quality=e.target.dataset.quality;updateToggle('quality',ui.quality);status()}}
$('floors').onclick=e=>{
  if(e.target.dataset.floor===undefined)return
  ui.floor=+e.target.dataset.floor
  ui.media='still'
  fit();mode(ui.mode)
}
$('addFloor').onclick=()=>{
  if(!plan||busy())return
  if(plan.floors.length>=12)return message(t('app.you.can.add.up'))
  const before=snapshot()
  const previous=floor()
  const next=copy(previous)
  next.name=t('plan.floor.number',{number:plan.floors.length},'tr')
  next.items=[]
  delete next.source_box;delete next.px_per_m;delete next.camera
  plan.floors.push(next)
  ui.floor=plan.floors.length-1
  ui.selected=null
  fit();changed(before)
  $('floors').lastElementChild.scrollIntoView({block:'nearest'})
  message(t('app.walls.and.rooms.were'))
}
$('undo').onclick=()=>undo(history,future)
$('redo').onclick=()=>undo(future,history)
$('fit').onclick=$('percent').onclick=fit
$('plus').onclick=()=>zoom(1.2)
$('minus').onclick=()=>zoom(1/1.2)
for(const k of ['source','dims','labels','lower'])$(k).onclick=()=>{ui[k]=!ui[k];refresh()}
$('name').onchange=e=>{
  if(/[<>]/.test(e.target.value)){e.target.value=plan.name;
    return message(t('app.avoid.angle.brackets'))}
  const before=snapshot()
  plan.name=e.target.value.trim()||plan.name
  changed(before)
}
document.addEventListener('keydown',e=>{
  if(!plan||document.querySelector('dialog[open]')||e.target.matches('input,select,textarea'))return
  const k=e.key.toLowerCase()
  if(k==='escape'){
    if($('preview').classList.contains('full'))$('preview').classList.remove('full')
    else if(ui.mode==='render')mode('plan')
    else cancelDrag()
  }
  if(drag||ui.mode!=='plan'||$('advisor').open||proposal)return
  if(e.ctrlKey||e.metaKey){
    if(k==='z'||k==='y'){e.preventDefault();(e.shiftKey||k==='y'?$('redo'):$('undo')).click()}
    return
  }
  if(k==='delete'||k==='backspace')remove()
  if(k==='f')fit()
  const tool={v:'select',h:'pan',o:'rooms',k:'openings',m:'items',d:'walls',r:'ruler'}[k]
  if(tool)choose(tool)
})
$('save').onclick=()=>{
  if(!plan)return
  const a=document.createElement('a')
  a.download=plan.name+'.json'
  a.href=URL.createObjectURL(new Blob([JSON.stringify(plan,null,2)],{type:'application/json'}))
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
// A crooked photo is read, shown and saved as the straightened picture the server made of it.
let straightImport=null
const importFile=()=>{
  const picked=$('file').files[0]
  return picked&&straightImport?.from===picked?straightImport.file:picked
}
const importJSON=file=>!!file&&/\.json$/i.test(file.name)
let matchingImport=null, readingImport=null, savedImport=null, importReview=null, writingImport=false
// Light table state: highlighted unresolved room group, plan whose chips are shown, last drawing camera.
const importView={active:null,source:null,camera:null,chips:[]}

function importText(id,text=''){
  $(id).textContent=text
  $(id).hidden=!text
}
function syncImporter(){
  const file=importFile(), json=importJSON(file), waiting=!!matchingImport||!!readingImport
  const wide=decimal($('width').value)
  $('width').setCustomValidity($('width').value&&!(wide>=1&&wide<=100)?t('app.enter.a.total.width'):
    '')
  $('filename').textContent=file?.name||t('app.choose.a.file.or')
  $('file').disabled=writingImport
  $('width').disabled=json||writingImport||!!matchingImport
  $('width').readOnly=!!savedImport&&$('importReuse').checked
  $('importMatch').hidden=!savedImport||!!importReview
  $('drop').hidden=!!importReview
  $('scale').hidden=json||!!importReview
  $('importBack').hidden=!importReview
  $('importBack').disabled=writingImport
  $('importTitle').textContent=importReview?(importReview.reused?t('app.saved.project'):
    t('app.draft.from.drawing')):t('app.upload.plan')
  $('importer').classList.toggle('reviewing',!!importReview)
  $('importKind').hidden=!importReview
  $('importKind').className='import-kind '+(importReview?.reused?'stored':'fresh')
  $('importKind').textContent=importReview?.reused?t('app.saved.opens.as.saved'):
    t('app.new.reading.review.before')
  $('importReuse').disabled=writingImport
  $('importSuggestions').disabled=writingImport
  $('importWindows').disabled=writingImport
  $('importAccess').disabled=writingImport
  $('importAccessOptions').hidden=!importReview||importReview.reused||!importReview.accessProposals?.some(f=>f.length)
  $('importSuggestBlock').hidden=!importReview||importReview.reused||!importReview.suggested
  $('importFloor').disabled=writingImport
  $('importSource').disabled=writingImport
  $('importPath').disabled=writingImport||+$('importFloor').value!==0
  for(const chip of $('importChips').querySelectorAll('button'))chip.disabled=writingImport
  // A stored project reopens exactly as saved, so concept windows are never offered for it.
  $('importWindowOptions').hidden=!importReview||importReview.reused||!importReview.windowProposals?.some(floor=>floor?.length)
  $('submit').hidden=!!importReview
  $('submit').disabled=!file||waiting||writingImport
  $('submit').textContent=json?t('app.open.plan'):readingImport?t('app.reading.drawing'):
    t('app.preview.plan')
  $('importPreview').hidden=!importReview
  $('importOptions').hidden=!importReview||importReview.reused||!importReview.suggested
  $('applyImport').hidden=!importReview
  $('applyImport').disabled=writingImport
  $('applyImport').textContent=writingImport?t('app.applying.plan'):t('app.apply.plan')
  $('example').hidden=!!importReview
  $('example').disabled=waiting||writingImport||busy()
  $('close').disabled=writingImport
  $('importRemember').hidden=!state.source||!!importReview
  $('rememberDrawing').disabled=waiting||writingImport||busy()
}
function clearImportReview(){
  readingImport?.abort()
  readingImport=null
  if(importReview?.url)URL.revokeObjectURL(importReview.url)
  importReview=null
  importView.active=importView.source=importView.camera=null
  importText('importError')
  importText('importFeedback')
}

// Puts the straightened picture in the place of the chosen one; answers what to tell the user.
async function straightenImport(picked,request){
  straightImport=null
  try{
    const file=straightened(await api('straight',picked,request.signal),picked)
    if(file===picked||matchingImport!==request)return ''
    straightImport={from:picked,file}
    return straightenedLabel()
  }catch{
    return t('app.could.not.check.the')
  }
}

async function fileChanged(){
  matchingImport?.abort()
  matchingImport=null
  clearImportReview()
  savedImport=null
  $('importReuse').checked=false
  $('width').value=''
  straightImport=null
  const picked=importFile()
  if(!picked||importJSON(picked)){syncImporter();return}
  const request=new AbortController()
  matchingImport=request
  importText('importFeedback',t('app.looking.for.a.saved'))
  syncImporter()
  let told=''
  try{
    told=await straightenImport(picked,request)
    if(matchingImport!==request)return
    const match=await api('match',importFile(),request.signal)
    if(matchingImport!==request)return
    if(match.found){
      savedImport=match
      $('width').value=typed(match.width)
      $('importReuse').checked=true
      $('importMatchNote').textContent=t('app.is.saved.on.this', {name: match.name})
    }
    importText('importFeedback',told)
  }catch(e){
    if(matchingImport!==request)return
    importText('importFeedback',(told+t('app.could.not.check.saved')).trim())
  }finally{
    if(matchingImport===request){matchingImport=null;syncImporter()}
  }
}

// Furniture, concept windows and access are independent choices.
const importBare=()=>!importReview.reused&&!!importReview.suggested&&!$('importSuggestions').checked
const importPlan=()=>importBare()&&importReview.barePlan?importReview.barePlan:importReview.plan
// Server proposals are not part of the checked plan, so only clean numeric windows reach the SVG.
const conceptWindows=(floor,list)=>(Array.isArray(list)?list:[]).filter(o=>
  Number.isInteger(o?.wall)&&floor.walls[o.wall]&&Number.isFinite(o.width)&&o.width>0&&Number.isFinite(o.offset)
).map(o=>({wall:o.wall,width:o.width,offset:o.offset,kind:'window',origin:'concept'}))

function buildImportChips(source){
  const box=$('importChips'),multi=source.floors.length>1
  importView.chips=[]
  box.replaceChildren()
  source.floors.forEach((floor,f)=>{
    const named=new Map()
    for(const room of floor.rooms){
      if(room.kind!=='other')continue
      const group=named.get(room.name)||{floor:f,name:room.name,area:0,cells:0}
      group.area+=room.rect[2]*room.rect[3];group.cells++
      named.set(room.name,group)
    }
    if(!named.size)return
    const row=document.createElement('div')
    row.className='import-chip-row'
    row.setAttribute('role','group')
    row.setAttribute('aria-label',t('app.unclear.room.functions',{floor:floorName(floor.name)}))
    if(multi){
      const head=document.createElement('p')
      head.textContent=floorName(floor.name)
      head.setAttribute('aria-hidden','true')
      row.append(head)
    }
    for(const group of named.values()){
      const chip=document.createElement('button'),name=document.createElement('span'),size=document.createElement('small')
      chip.type='button'
      chip.className='import-chip'
      chip.setAttribute('aria-controls','importDrawing')
      name.textContent=roomName({name:group.name,kind:'other'})||t('app.unnamed.area')
      size.textContent=fmt(group.area)+' m²'+(group.cells>1?' · '+tn('app.count.parts',
        group.cells):'')
      chip.append(name,size)
      chip.onclick=()=>pickUnresolved(group.floor,group.name)
      importView.chips.push({...group,node:chip})
      row.append(chip)
    }
    box.append(row)
  })
  importView.source=source
}
function pickUnresolved(f,name,fromPlan=false){
  if(!importReview||writingImport)return
  const active=importView.active
  importView.active=active&&active.floor===f&&active.name===name?null:{floor:f,name}
  if(+$('importFloor').value!==f)$('importFloor').value=String(f)
  drawImportFloor()
  const stacked=getComputedStyle($('importPreview')).display==='block'
  if(!fromPlan&&stacked&&importView.active)$('importPreview').scrollTop=0
  if(fromPlan&&!stacked&&importView.active)importView.chips.find(c=>c.floor===f&&c.name===name)?.node.scrollIntoView({block:'nearest'})
}
function importLegend(floor,{scale,additions,flagged,marked,compare,route}){
  const entries=[]
  const add=(kind,text)=>{
    const li=document.createElement('li'),mark=document.createElement('span')
    mark.className='swatch '+kind
    mark.setAttribute('aria-hidden','true')
    li.append(mark,text)
    entries.push(li)
  }
  if(floor.walls.length){
    let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity
    for(const [a,b,c,d,t] of floor.walls){
      x0=Math.min(x0,a-t/2,c-t/2);y0=Math.min(y0,b-t/2,d-t/2)
      x1=Math.max(x1,a+t/2,c+t/2);y1=Math.max(y1,b+t/2,d+t/2)
    }
    const size=document.createElement('li')
    size.className='import-size'
    size.textContent=floor.source_box&&floor.px_per_m
      ?t('app.drawing.area',{width:fmt(floor.source_box[2]/floor.px_per_m),
        height:fmt(floor.source_box[3]/floor.px_per_m)})
      :t('app.outer.dimensions',{width:fmt(x1-x0),height:fmt(y1-y0)})
    entries.push(size)
  }
  const step=[.5,1,2,5,10,20,50].find(n=>n*scale>=56)||50
  const bar=document.createElement('li'),rule=document.createElement('span')
  rule.className='import-rule'
  rule.style.width=px(step*scale)+'px'
  rule.setAttribute('aria-hidden','true')
  bar.append(rule,fmt(step)+' m')
  entries.push(bar)
  if(compare)add('source',t('app.source.drawing'))
  if(additions||floor.openings.some(o=>o.origin==='concept'))add('concept',t('app.design.proposal'))
  if(flagged)add('flag',t('app.unclear.function'))
  if(marked)add('mark',t('app.selected.area'))
  if(route)add('route',t('app.route.and.stops'))
  $('importLegend').replaceChildren(...entries)
}
function importOpenings(source){
  const count={door:0,window:0,passage:0}
  let concept=0,other=0
  for(const floor of source.floors)for(const o of floor.openings){
    if(o.origin==='concept')concept++
    else if(Object.hasOwn(count,o.kind))count[o.kind]++
    else other++
  }
  const rows=Object.entries(count).filter(([,n])=>n).map(([kind,n])=>[openings[kind],n,''])
  if(other)rows.push([t('app.other'),other,''])
  if(concept)rows.push([t('app.design.proposal'),concept,'concept'])
  $('importOpenings').replaceChildren(...(rows.length?rows:[[t('app.no.openings.found'),'',
    '']]).map(([name,n,kind])=>{
    const li=document.createElement('li'),label=document.createElement('span'),value=document.createElement('b')
    label.textContent=name;value.textContent=n
    if(kind)li.className=kind
    li.append(label,value)
    return li
  }))
}

function drawImportFloor(){
  if(!importReview)return
  const current=importPlan(),bare=importBare()
  const index=Math.min(Math.max(+$('importFloor').value||0,0),current.floors.length-1)
  const floor=current.floors[index]
  if(importView.source!==current){
    buildImportChips(current)
    const active=importView.active
    if(active&&!importView.chips.some(c=>c.floor===active.floor&&c.name===active.name))importView.active=null
  }
  const windowsOn=$('importWindows').checked&&!importReview.reused
  const proposals=Array.isArray(importReview.windowProposals)?importReview.windowProposals:[]
  const additions=windowsOn?conceptWindows(floor,proposals[index]):[]
  const changes=$('importAccess').checked&&!importReview.reused?importReview.accessProposals||[]:[]
  const shown=floor.openings.slice()
  for(const {replace,parts} of changes[index]||[]){
    if(replace==null)shown.push(...parts)
    else{shown[replace]=parts[0];shown.push(...parts.slice(1))}
  }
  const extra=(windowsOn?proposals.flat().length:0)+changes.flat().reduce((n,c)=>n+c.parts.length-(c.replace==null?0:1),0)
  const sum=key=>current.floors.reduce((n,f)=>n+f[key].length,0),opened=sum('openings')
  const values={floors:current.floors.length,walls:sum('walls'),rooms:sum('rooms'),openings:extra?opened+'+'+extra:opened,items:sum('items')}
  for(const value of $('importCounts').querySelectorAll('dd')){
    value.textContent=values[value.dataset.key]
    value.classList.toggle('extra',!!extra&&value.dataset.key==='openings')
  }
  $('importSourceField').hidden=!floor.source_box||!floor.px_per_m
  const compare=$('importSource').checked&&!$('importSourceField').hidden
  // Routes belong to the ground floor of the plan being applied; the bare draft carries none.
  const route=bare?null:groundRoute(current)
  $('importPathField').hidden=!route
  $('importPath').disabled=writingImport||index!==0
  importText('importPathNote',route&&index!==0?t('app.the.route.appears.only'):'')
  const showRoute=!!route&&index===0&&$('importPath').checked
  const target=$('importDrawing'),box=target.getBoundingClientRect()
  const width=box.width>80?Math.round(box.width):960,height=box.height>80?Math.round(box.height):600
  target.setAttribute('viewBox',`0 0 ${width} ${height}`)
  const flagged=[],marked=[],active=importView.active
  floor.rooms.forEach((room,i)=>{
    if(room.kind!=='other')return
    flagged.push(i)
    if(active?.floor===index&&active.name===room.name)marked.push(i)
  })
  const opts={width,height,bounds:importBounds(floor,index===0?route:null),zoom:1,dx:0,dy:0,labels:!compare,compact:true,
    patternPrefix:'import-',source:compare,url:importReview.url,flagged,marked}
  draw(target,{...floor,items:compare?[]:floor.items,openings:[...shown,...additions]},opts)
  importView.camera=opts.camera
  for(const cell of target.querySelectorAll('g[data-type="rooms"]'))cell.classList.toggle('import-flag',flagged.includes(+cell.dataset.index))
  if(showRoute)paintRoute(target,route,opts.camera)
  target.setAttribute('aria-label',t('app.drawing.areas.openings', {name: floorName(floor.name),
    length:
    floor.rooms.length, length3: shown.length+additions.length})+
    (flagged.length?t('app.unclear.areas', {length: flagged.length}):'')+(compare?
      t('app.source.drawing.underneath'):'')+(showRoute?t('app.route.visible'):''))
  for(const chip of importView.chips){
    chip.node.setAttribute('aria-pressed',!!active&&chip.floor===active.floor&&chip.name===active.name?'true':'false')
    chip.node.classList.toggle('elsewhere',chip.floor!==index)
    chip.node.disabled=writingImport
  }
  $('importUnresolved').hidden=!importView.chips.length
  $('importUnresolvedCount').textContent=importView.chips.length||''
  importText('importCheck',!importView.chips.length?'':flagged.length
    ?t('app.pick.an.area.or')
    :t('app.this.floor.has.no'))
  importLegend(floor,{scale:opts.camera.scale,additions:additions.length||changes[index]?.length,flagged:flagged.length,marked:marked.length,compare,route:showRoute})
  const names=[...new Set(floor.rooms.map(roomName))]
  $('importRooms').textContent=names.length?names.join(' · '):t('app.no.rooms.were.found')
  $('importRoute').hidden=bare||!$('importRoute').textContent
  $('importSuggestionCount').hidden=bare||!$('importSuggestionCount').textContent
  $('importSuggestionsNote').textContent=bare?t('app.furniture.and.walkthrough.route'):
    t('app.turn.this.off.to')
}
function showImportReview(result,keep=false){
  const floors=result.plan.floors
  $('importCounts').replaceChildren(...[['floors',t('app.floor')],['walls',t('app.wall')],['rooms',
    t('app.area')],['openings',t('app.opening')],['items',t('app.item')]].map(([key,name])=>{
    const cell=document.createElement('div'), term=document.createElement('dt'), value=document.createElement('dd')
    term.textContent=name;value.dataset.key=key;cell.append(term,value)
    return cell
  }))
  const route=!!result.plan.tour?.walk?.length
  const additions=route?t('app.the.furniture.and.walkthrough'):t('app.the.layout.is.a')
  $('importOverview').textContent=result.reused
    ?t('app.a.local.copy.was')
    :t('app.check.the.walls.and')+(result.suggested?` ${additions}`:'')
  const path=groundRoute(result.plan)
  const stops=path?.stops.map(s=>s.label)||[]
  const metres=path?.metres||0
  importText('importRoute',!result.reused&&stops.length?t('app.walkthrough2')+(metres?
    fmt(Math.round(metres*10)/10)+' m · ':'')+stops.join(' → '):'')
  // Detected openings come from the bare draft so suggested doors are never counted as read from the drawing.
  $('importOpeningsTitle').textContent=result.reused?t('app.openings.in.the.saved'):
    t('app.openings.found.in.the')
  importOpenings(!result.reused&&result.barePlan?result.barePlan:result.plan)
  const parts=[]
  if(!result.reused&&result.barePlan){
    const total=(p,key)=>p.floors.reduce((n,f)=>n+f[key].length,0)
    const furniture=total(result.plan,'items')-total(result.barePlan,'items')
    const doors=total(result.plan,'openings')-total(result.barePlan,'openings')
    let named=0
    result.plan.floors.forEach((f,i)=>{
      const b=result.barePlan.floors[i]
      if(b?.rooms.length===f.rooms.length)f.rooms.forEach((room,j)=>{if(room.kind!==b.rooms[j].kind)named++})
    })
    if(furniture>0)parts.push(tn('app.count.items',furniture))
    if(named)parts.push(tn('app.count.room.functions',named))
    if(doors>0)parts.push(tn('app.count.doors',doors))
  }
  if(!result.reused&&stops.length)parts.push(tn('app.count.walkthrough',stops.length))
  importText('importSuggestionCount',parts.length?t('app.proposed.additions',{
    items:parts.join(' · ')}):'')
  if(!keep)$('importSource').checked=false
  if(!keep)$('importWindows').checked=false
  if(!keep)$('importAccess').checked=false
  const changes=(result.accessProposals||[]).flatMap((edits,i)=>edits.map(e=>floors[i].name+' · '+e.room))
  $('importAccessLabel').textContent=t('app.add.suggested.passages', {length: changes.length})
  const hasGlass=(result.accessProposals||[]).flat().some(edit=>edit.replace!=null)
  $('importAccessNote').textContent=t('app.the.drawing.did.not',{changes:changes.join(', ')})+
    (hasGlass?
    t('app.the.glazing.is.split'):'')
  if(!keep)$('importPath').checked=true
  $('importWindowLabel').textContent=t('app.add.facade.windows', {length: (result.windowProposals||[
    ]).flat().length})
  const level=$('importFloor').value
  $('importFloor').replaceChildren(...floors.map((floor,i)=>new Option(floorName(floor.name),i)))
  if(keep)$('importFloor').value=level
  $('importFloorField').hidden=floors.length<2
  if(!keep)$('importSuggestions').checked=true
  $('importSuggestionsLabel').textContent=route?t('app.add.suggested.furniture.and'):
    t('app.add.suggested.layout')
  if(!keep)importView.active=importView.source=null
  $('importConfirm').querySelector('.import-note').textContent=state.outputs?.length
    ?t('app.applying.a.different.plan')
    :t('app.applying.the.plan.replaces')
  syncImporter()
  drawImportFloor()
}

async function readImport(){
  const file=importFile()
  if(!file||matchingImport||readingImport||writingImport||busy())return
  if(importJSON(file)){replacePlan(false);return}
  if(importReview)return
  const width=decimal($('width').value), reuse=!!savedImport&&$('importReuse').checked
  const request=new AbortController()
  readingImport=request
  importText('importError')
  importText('importFeedback',t('app.reading.drawing'))
  syncImporter()
  try{
    await flushSave()
    if(readingImport!==request)return
    const revision=state.revision
    const query=new URLSearchParams({width,reuse:reuse?'1':'0'})
    const result=await api('preview?'+query,file,request.signal,revision)
    if(readingImport!==request)return
    if(!result.token)throw new Error(t('app.could.not.load.the'))
    importReview={...result,plan:checkPlan(result.plan),barePlan:result.barePlan&&checkPlan(result.barePlan),file,width,revision,url:URL.createObjectURL(file)}
    showImportReview(importReview)
    importText('importFeedback')
  }catch(e){
    if(readingImport!==request)return
    if(importReview?.url)URL.revokeObjectURL(importReview.url)
    importReview=null
    importText('importFeedback')
    importText('importError',e.message)
  }finally{
    if(readingImport===request){
      readingImport=null
      syncImporter()
      if(importReview){
        const title=$('importPreviewTitle')
        title.focus({preventScroll:true})
        $('importer').scrollTop=$('importPreview').scrollTop=$('importPreview').querySelector('.import-side').scrollTop=0
      }
    }
  }
}

async function replacePlan(example,review=null){
  if(busy()||writingImport||matchingImport||readingImport)return
  const file=importFile()
  if(!example&&!importJSON(file)&&!review)return
  writingImport=locked=true
  status();syncImporter();importText('importError')
  try{
    await flushSave()
    let result
    if(review){
      if(review.revision!==state.revision||review!==importReview||file!==review.file){
        throw new Error(t('app.the.plan.or.file'))
      }
      const bare=!review.reused&&review.suggested&&!$('importSuggestions').checked
      const query=new URLSearchParams({width:review.width,token:review.token,bare:bare?'1':'0',windows:$('importWindows').checked?'1':'0',access:$('importAccess').checked?'1':'0'})
      result=await api('analyze?'+query,review.file,undefined,review.revision)
    }else{
      const data=example?await api('example'):JSON.parse(await file.text())
      result=await api('plan?reset=1',checkPlan(data))
    }
    reset(result,false)
    $('importer').close()
  }catch(e){
    if($('importer').open){
      if(review)clearImportReview()
      importText('importError',e.message)
    }else message(e.message)
  }finally{
    writingImport=locked=false
    status();syncImporter()
  }
}

$('load').onclick=()=>{
  $('importForm').reset()
  $('importConfirm').querySelector('.import-note').textContent=t('app.opening.the.plan.replaces')
  importText('importRememberStatus')
  $('importer').showModal()
  fileChanged()
}
$('close').onclick=()=>$('importer').close()
$('importer').oncancel=e=>{if(writingImport)e.preventDefault()}
$('importer').onclose=()=>{
  matchingImport?.abort()
  matchingImport=savedImport=null
  clearImportReview()
}
$('file').onchange=fileChanged
$('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('dragging')}
$('drop').ondragleave=()=>$('drop').classList.remove('dragging')
$('drop').ondrop=e=>{
  e.preventDefault();$('drop').classList.remove('dragging')
  if(writingImport||!e.dataTransfer.files.length)return
  const picked=new DataTransfer()
  picked.items.add(e.dataTransfer.files[0])
  $('file').files=picked.files
  fileChanged()
}
$('width').oninput=()=>{clearImportReview();syncImporter()}
$('importReuse').onchange=()=>{
  if($('importReuse').checked&&savedImport)$('width').value=typed(savedImport.width)
  clearImportReview();syncImporter()
}
$('importBack').onclick=()=>{
  if(writingImport)return
  clearImportReview();syncImporter()
  $('importer').scrollTop=0
  $('submit').focus({preventScroll:true})
}
$('importFloor').onchange=drawImportFloor
$('importSource').onchange=drawImportFloor
$('importPath').onchange=drawImportFloor
// Clicking an unresolved cell selects its group; clicking elsewhere clears the highlight.
$('importDrawing').onclick=e=>{
  const camera=importView.camera,matrix=$('importDrawing').getScreenCTM()
  if(!importReview||writingImport||!camera||!matrix)return
  const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse())
  const x=(point.x-camera.tx)/camera.scale,y=(point.y-camera.ty)/camera.scale
  const index=+$('importFloor').value||0
  const hit=(importPlan().floors[index]?.rooms||[])
    .filter(({kind,rect:[a,b,w,h]})=>kind==='other'&&x>=a&&x<=a+w&&y>=b&&y<=b+h)
    .sort((p,q)=>p.rect[2]*p.rect[3]-q.rect[2]*q.rect[3])[0]
  if(hit)pickUnresolved(index,hit.name,true)
  else if(importView.active){importView.active=null;drawImportFloor()}
}
let importFrame=0
new ResizeObserver(()=>{
  cancelAnimationFrame(importFrame)
  importFrame=requestAnimationFrame(()=>{if(importReview&&$('importer').open)drawImportFloor()})
}).observe($('importDrawing'))
$('importSuggestions').onchange=drawImportFloor
$('importWindows').onchange=drawImportFloor
$('importAccess').onchange=drawImportFloor
$('importForm').onsubmit=e=>{e.preventDefault();readImport()}
$('applyImport').onclick=()=>{if(importReview)replacePlan(false,importReview)}
$('example').onclick=()=>replacePlan(true)
$('rememberDrawing').onclick=async()=>{
  if(!state.source||busy()||writingImport||matchingImport||readingImport)return
  writingImport=locked=true
  status();syncImporter();importText('importRememberStatus',t('app.preparing.local.copy'))
  try{
    await flushSave()
    const result=await api('remember',{})
    importText('importRememberStatus',t('app.was.saved.locally.for', {name: result.name}))
  }catch(e){importText('importRememberStatus',e.message)}
  finally{writingImport=locked=false;status();syncImporter()}
}
$('suggest').onclick=()=>{
  if(!plan||busy())return
  const models=state.models||[]
  $('model').replaceChildren(...models.map(name=>new Option(name,name)))
  $('choice').hidden=$('ask').hidden=!models.length
  $('ask').disabled=false
  $('aiStatus').hidden=!!models.length
  $('aiStatus').textContent=t('app.this.needs.ollama.running')
  $('advisor').showModal()
}
$('closeAdvice').onclick=()=>$('advisor').close()
$('advisor').onclose=()=>adviceRequest?.abort()
$('adviceForm').onsubmit=async e=>{
  e.preventDefault()
  const model=$('model').value
  if(!plan||!model||busy())return
  locked=true;status()
  const request=adviceRequest=new AbortController()
  $('ask').disabled=true
  $('choice').hidden=true
  $('aiStatus').hidden=false
  $('aiStatus').textContent=t('app.is.reviewing.the.layout',{model})
  try{
    await flushSave()
    const result=await api('advise',{plan:copy(plan),model},request.signal)
    if(result.parent!==state.revision)throw new Error(t('app.the.proposal.belongs.to'))
    const candidate=checkPlan(result.proposal)
    if(candidate.floors.length!==plan.floors.length)
      throw new Error(t('app.the.proposal.changed.the'))
    if(JSON.stringify(candidate)===JSON.stringify(plan))
      throw new Error(t('app.the.model.suggested.no'))
    proposal=candidate;proposalRevision=result.parent;compare='after'
    $('advisor').close()
    mode('plan')
    if(window.innerWidth<=960)$('review').scrollIntoView({block:'nearest'})
  }catch(e){
    if(e.name==='AbortError'){
      // Closing the dialog discards the reply, but the local model may still be working.
      adviceStopping=true
      state.busy=true
      poll()
    }else{
      $('aiStatus').textContent=e.message
      $('choice').hidden=false
      $('ask').disabled=false
    }
  }finally{adviceRequest=null;locked=false;status()}
}
$('comparison').onclick=e=>{
  const v=e.target.dataset.compare
  if(!v)return
  compare=v;refresh()
}
$('accept').onclick=async()=>{
  if(!proposal||locked)return
  locked=true;status()
  try{
    const saved=await api('plan',proposal,undefined,proposalRevision)
    remember(snapshot())
    plan=proposal;proposal=null;proposalRevision=null
    state=saved
    refresh()
    message(t('app.proposal.applied.you.can'))
  }catch(e){state.error=e.message;message(e.message)}
  finally{locked=false;status()}
}
$('reject').onclick=()=>{
  proposal=null;proposalRevision=null
  refresh()
  message(t('app.proposal.discarded.your.plan'))
}
$('start').onclick=()=>produce('still')
$('motion').onclick=()=>produce('clip')
$('assembly').onclick=()=>produce('assembly')
for(const k of tourModes)$(k).onclick=()=>{
  if(k==='walk'){
    ui.floor=0;ui.view='interior';ui.bounds=bbox(floor());ui.selected=null
    refresh()
  }
  produce(k)
}
async function produce(media){
  const motion=media!=='still',tour=tourModes.includes(media)
  if(!plan||busy()||(motion&&ui.view==='top')||(media==='assembly'&&ui.view!=='iso'))return
  if(tour&&(!canTour(media)||ui.quality==='cinema'))return
  locked=true;status()
  const data={floor:ui.floor,view:ui.view,quality:ui.quality}
  if(media==='assembly')data.assembly=true
  if(tour)data.tour=true
  if(tour&&media!=='tour')data[media]=true
  try{
    await flushSave()
    // A plan nobody has chosen a look for is made with the usual ready-made look, like on the first page.
    data.plan=plan
    if(plain(plan)){
      const {choices:{film,...choices},usual}=await api('flow/film',{plan})
      data.plan=dressed(plan,{choices:{...choices,pack:usual}})
    }
    state=await api(motion?'motion':'render',data)
    if(data.plan!==plan){remember(snapshot());plan=data.plan}
    activeRender={floor:data.floor,view:data.view,media}
    ui.media=media
    dirty=false
    ui.mode='render';ui.selected=null;refresh()
    poll()
  }catch(e){state.error=e.message;message(e.message)}
  finally{locked=false;status()}
}
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true}})
new ResizeObserver(paint).observe($('stage'))
// Re-read the current workspace's local image only. A URL cannot supply
// another source, set approval flags or cause the preview to be applied.
async function previewCurrentDrawing(){
  if(document.querySelector('dialog[open]'))return
  const widths=plan.floors.filter(f=>f.source_box&&f.px_per_m>0).map(f=>f.source_box[2]/f.px_per_m)
  const width=Math.round(Math.max(...widths)*100)/100
  if(!/^\/files\/[^/?#]+\.(png|jpe?g)$/i.test(state.source)||!Number.isFinite(width)||width<1||width>100){
    $('load').click()
    return
  }
  $('load').click()
  const request=new AbortController()
  matchingImport=request
  importText('importFeedback',t('app.opening.source.drawing'))
  syncImporter()
  try{
    const response=await fetch(state.source,{
      signal:request.signal,cache:'no-store',headers:requestHeaders()
    })
    if(!response.ok)throw new Error(t('app.source.drawing.unavailable'))
    const blob=await response.blob()
    if(matchingImport!==request)return
    const files=new DataTransfer()
    files.items.add(new File([blob],blob.type==='image/png'?'plan.png':'plan.jpg',{type:blob.type}))
    $('file').files=files.files
    $('width').value=typed(width)
    await straightenImport(importFile(),request)
    if(matchingImport!==request)return
    matchingImport=null
    syncImporter()
    await readImport()
  }catch(e){
    if(matchingImport!==request)return
    matchingImport=null
    importText('importFeedback')
    importText('importError',e.message)
    syncImporter()
  }
}
// Open a reviewed view without modifying the plan or launching a render.
function openSavedView(){
  if($('tourMap').open)$('tourMap').close()
  if(!plan||busy()||dirty)return
  if(location.hash==='#review'){previewCurrentDrawing();return}
  const match=/^#(\d+)\/(interior|iso|top)(?:\/(clip|assembly|tour|showcase|explore|walk|exterior|photo|compare|detail))?$/.exec(location.hash)
  if(!match)return
  const [,number,view,media]=match
  const index=Number(number)-1
  const row=state.outputs?.find(o=>o.floor===index&&o.view===view)
  if(tourModes.includes(media)&&!row?.[media]){
    if($('photoDialog').open)$('photoDialog').close()
    if(plan.floors[index]){ui.floor=index;ui.view=view;fit()}
    mode('plan')
    message(t('app.is.unavailable.for.this',{output:mediaNames[media]}))
    return
  }
  if(!row||!plan.floors[index])return
  if($('photoDialog').open)$('photoDialog').close()
  ui.floor=index;ui.view=view;ui.media=['photo','compare'].includes(media)?'still':media||'still'
  const savedQuality=row[ui.media+'Quality']||row.quality
  ui.quality=['draft','final','cinema'].includes(savedQuality)?savedQuality:'draft'
  ui.bounds=bbox(floor());mode('render')
  if(media==='compare'&&row.before&&row.url)openPhoto(row,true)
  if(media==='photo'&&row.photo&&row.url)openPhoto(row)
}
window.addEventListener('hashchange',openSavedView)
api('state').then(s=>{reset(s);openSavedView()}).catch(e=>{state.error=e.message;status()})

$('design').onclick=async()=>{
  if(!plan||busy())return
  locked=true;status()
  try{
    await flushSave()
    const catalog=await api('catalog'),offer=await api('flow/film',{plan})
    openDesign({catalog,offer,api,plan,revision:state.revision,floor:ui.floor,
      room:ui.selected?.type==='rooms'?ui.selected.index:0,
      apply:async(candidate,parent,report)=>{
        checkPlan(candidate)
        const saved=await api('plan',candidate,undefined,parent)
        remember(snapshot())
        plan=candidate;state=saved;ui.source=false
        fit();mode('plan')
        message(report||t('app.choices.saved.render.to'))
      }
    })
  }catch(e){message(e.message)}
  finally{locked=false;status()}
}

async function editRoute(review=false){
  if(!plan||busy())return
  locked=true;status()
  try{
    await flushSave()
    const revision=state.revision
    const pending=review?await api('connection',{action:'review'}):null
    if(pending)checkPlan(pending.proposal)
    $('agentDialog').close()
    openRoute({plan,revision,api,pending,
      reject:async()=>{
        state.connection=await api('connection',{action:'reject'},undefined,revision)
        connectionStatus()
        message(t('app.proposal.rejected.your.plan'))
      },
      apply:async({proposal,parent})=>{
        const updated=checkPlan(proposal)
        const saved=await api('plan',updated,undefined,parent)
        remember(snapshot())
        state=saved;plan=updated
        ui.floor=0;ui.view='interior';ui.media='still'
        if(ui.quality==='cinema')ui.quality='draft'
        fit();mode('plan')
        message(t('app.route.saved.choose.from'))
      }
    })
  }catch(e){message(e.message)}
  finally{locked=false;status()}
}
$('routeButton').onclick=()=>editRoute()

const agentDialog=$('agentDialog')
let connecting=false
function connectionStatus(){
  const c=state.connection||{}
  $('connect').textContent=c.enabled?t('app.agent.on'):t('app.connect.agent')
  $('pendingRoute').hidden=!c.pending
  $('pendingRoute').disabled=busy()
  $('connect').classList.toggle('active',!!c.enabled)
  if(!agentDialog.open)return
  $('agentSwitch').textContent=c.enabled?t('app.disable.access'):t('app.enable.access')
  $('agentReview').hidden=!c.pending
  $('agentApprove').hidden=!c.enabled||c.pending
  $('agentApprove').textContent=c.approved?t('app.revoke.render.approval'):
    t('app.approve.one.render')
  $('agentFeedback').textContent=!c.enabled?t('app.access.is.off'):c.pending?
    t('app.a.new.route.was'):
    c.busy?t('app.studio.is.working'):c.approved?t('app.one.render.is.approved'):
    t('app.the.agent.can.read')
  for(const id of ['agentReview','agentApprove','agentSwitch'])
    $(id).disabled=connecting||(id!=='agentSwitch'&&(busy()||!state.blender&&id==='agentApprove'))
}
async function controlAgent(action){
  if(connecting)return
  connecting=true;connectionStatus()
  let error
  try{
    await flushSave()
    const result=await api('connection',{action})
    state.connection=result
    if(action==='setup'){
      const config=JSON.stringify({mcpServers:{planfilm:result.config}},null,2)
      const command=[result.config.command,...result.config.args].map(x=>JSON.stringify(x).replaceAll('\\\\','\\')).join(' ')
      $('agentSetup').hidden=false
      $('agentConfig').textContent=config
      $('agentInstall').hidden=result.ready
      $('agentSettings').open=!result.enabled&&result.ready
      for(const [id,text] of [['copyConfig',config],['copyCommand',command]]){
        $(id).onclick=async()=>{
          try{await navigator.clipboard.writeText(text);$(id).textContent=t('app.copied')}
          catch{$('agentFeedback').textContent=t('app.select.and.copy.the')}
        }
      }
    }
  }catch(e){error=e.message}
  finally{
    connecting=false;connectionStatus()
    if(error)$('agentFeedback').textContent=error
  }
}
$('connect').onclick=()=>{
  if(!plan||dirty&&!saveTimer&&state.error)return message(t('app.fix.the.plan.save'))
  $('copyConfig').textContent=t('app.copy.mcp.settings')
  $('copyCommand').textContent=t('app.copy.command')
  agentDialog.showModal()
  controlAgent('setup')
}
$('agentClose').onclick=()=>agentDialog.close()
$('agentSwitch').onclick=()=>controlAgent(state.connection.enabled?'disable':'enable')
$('agentApprove').onclick=()=>controlAgent(state.connection.approved?'revoke':'approve')
$('agentReview').onclick=()=>editRoute(true)
$('pendingRoute').onclick=()=>editRoute(true)

// Only observe the small status resource while the user has opted in.
// Never replace a plan under edit with one from another tab.
let watching=false
setInterval(async()=>{
  const idle=()=>!connecting&&!busy()&&!dirty&&!drag&&plan&&
    (agentDialog.open||state.connection?.enabled)&&!$('routeEditor').open
  if(watching||!idle())return
  watching=true
  try{
    const c=await api('connection')
    if(!idle())return
    const launched=state.connection?.approved&&!c.approved
    state.connection=c
    connectionStatus()
    if(c.busy||launched){
      const next=await api('state')
      if(!idle()||next.revision!==state.revision)return
      state=next
      if(next.busy){agentDialog.close();poll()}
      refresh()
    }
  }catch{ /* A disconnected Studio is retried on the next tick. */ }
  finally{watching=false}
},1400)

onLanguage(()=>{
  toolsPaint()
  viewsPaint()
  showTextures(state.textures)
  const photo=$('photoDialog').open
  const playback=$('preview').querySelector('video')
  const time=playback?.currentTime,playing=playback&&!playback.paused
  refresh()
  const video=$('preview').querySelector('video')
  if(video&&Number.isFinite(time)){
    video.currentTime=time
    if(playing)video.play().catch(()=>{})
  }
  if(photo){
    photoLabels()
    showDetail(detailView.zoom)
  }
  paintButtonTitles()
  if(agentDialog.open){
    $('copyConfig').textContent=t('app.copy.mcp.settings')
    $('copyCommand').textContent=t('app.copy.command')
  }
  if($('importer').open){
    if(importReview)showImportReview(importReview,true)
    else syncImporter()
  }
  connectionStatus()
})
