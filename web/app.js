import {draw,bbox,length,rooms,items,openings,fmt,escape as esc} from './plan.js'
import {openRoute} from './route.js'
import {openDesign} from './design.js'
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
const toolNames={select:'Seç ve taşı (V)',pan:'Kaydır (H)',walls:'Duvar (D)',rooms:'Oda (O)',openings:'Kapı / pencere (K)',items:'Mobilya (M)',ruler:'Mesafe ölç (R)'}
const hints={walls:'Duvar çizmek için sürükle',rooms:'Odanın iki köşesi arasında sürükle',openings:'Açıklık eklemek için bir duvara tıkla',items:'Mobilyayı yerleştirmek için plana tıkla',ruler:'Ölçmek için sürükle'}
$('tools').innerHTML=Object.keys(toolNames).map(t=>(['walls','ruler'].includes(t)?'<hr>':'')+`<button data-tool="${t}" title="${toolNames[t]}"><i>${icon(t)}</i></button>`).join('')
document.querySelectorAll('button[title]').forEach(b=>b.setAttribute('aria-label',b.title))
const viewNames={iso:'İzometrik',top:'Üstten',interior:'İç mekân'}
const scenes={
  iso:'M4 25 32 10 60 25 32 40zM4 25V15l28-14 28 14v10M32 1v9m-17 9 14 8v9m-14-17v9m29-13-8 5v9m8-14v9l-8 5-9-5M4 15l13 7m43-7-8 5v9',
  top:'M8 4h48v34H8zM8 22h17m5 0h4V4m0 15h10m5 0h7M14 9h12v8H14zM40 23h11v11H40zM14 28h12v5H14z',
  interior:'M5 4h54v35H5zM5 4l15 9v15L5 39m54-35-15 9v15l15 11M20 13h24M20 28h24m-18-12h12v8H26zm6 0v8M9 13l7 4v10l-7 5zM35 34v-6l4-3h9l4 4v5z'
}
$('views').innerHTML=Object.keys(scenes).map(k=>`<button data-view="${k}"><svg viewBox="0 0 64 44" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" fill="none"><path d="${scenes[k]}"/></svg>${viewNames[k]}</button>`).join('')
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
const mediaNames={still:'Render',clip:'Kamera klibi',assembly:'Kurulum animasyonu',tour:'Villa turu',showcase:'Sunum turu',explore:'Keşif turu',walk:'Yürüyüş',exterior:'Bahçe çekimi'}
const movieLabels={clip:'Kamera hareketi',assembly:'Kurulum animasyonu',tour:'15 saniyelik villa turu',showcase:'25 saniyelik sunum turu',explore:'Keşif turu',walk:'Plandan başlayan kesintisiz yürüyüş',exterior:'5 saniyelik bahçe çekimi'}
function checkPlan(value){
  // Only numeric geometry may enter SVG attributes. Text is escaped on display.
  const numeric=(list,count)=>Array.isArray(list)&&list.length===count&&list.every(Number.isFinite)
  function safe(obj){
    if(typeof obj==='string')return !/[<>]/.test(obj)
    if(obj&&typeof obj==='object')return Object.values(obj).every(safe)
    return true
  }
  if(!value?.floors?.length||!safe(value))throw new Error('Plan biçimini ve metin alanlarını kontrol et.')
  for(const f of value.floors){
    const invalid=f.walls.some(w=>!numeric(w,5))||
      f.rooms.some(r=>!numeric(r.rect,4)||typeof r.name!=='string')||
      f.items.some(i=>!numeric(i.rect,4)||!Number.isFinite(i.rotation??0))||
      f.openings.some(o=>!Number.isInteger(o.wall)||!f.walls[o.wall]||!numeric([o.width,o.offset],2))||
      (f.source_box&&!numeric(f.source_box,4))||(f.px_per_m&&!Number.isFinite(f.px_per_m))
    if(invalid)throw new Error('Geometri bilgileri geçersiz. Planı kontrol et.')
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
    if(!revision)throw new Error('Plan sürümü alınamadı. Sayfayı yenile.')
    opts.headers['If-Match']='"'+revision+'"'
  }
  const response=await fetch('/api/'+path,{...opts,signal})
  const value=await response.json()
  if(!response.ok)throw new Error(value.error||'İşlem başarısız.')
  return value
}
function showTextures(info){
  $('textures').hidden=!info
  if(!info)return
  const names={oak:'Meşe',veneer:'Ahşap kaplama',stone:'Taş',linen:'Keten',plaster:'Sıva',rug:'Halı'}
  const {active,complete,custom}=info
  $('textures').classList.toggle('ready',complete)
  $('textureStatus').textContent=complete?'Doku paketi etkin':active.length?'Doku paketi kısmen etkin':'Varsayılan malzemeler'
  $('textureList').textContent=active.length?'Yeni renderlarda kullanılabilecek dokular · '+active.map(k=>names[k]).join(', ')+(complete?'':'. Eksik dosyalar için varsayılan ayarlar kullanılır.'):'PlanFilm yüzeyleri yerel olarak oluşturur.'
  $('textureInstall').hidden=complete
  $('textureCustom').hidden=!custom
}
function status(){
  const fail=state.error,loading=busy()
  $('status').textContent=proposal?'Öneri incelemede':adviceStopping?'Yerel model bekleniyor…':loading?'İşlem sürüyor…':fail?'Uyarı var':dirty?'Kaydediliyor…':'Yerel kayıt güncel'
  $('status').className=fail?'bad':(loading||dirty)?'busy':''
  $('error').textContent=fail||''
  $('error').hidden=!fail
  $('start').disabled=loading||!state.blender
  const making=state.busy&&activeRender?.media
  $('start').querySelector('span').textContent=making==='still'?'Render hazırlanıyor…':'Render al'
  $('motion').disabled=loading||!state.blender||ui.view==='top'
  $('motion').querySelector('span').textContent=making==='clip'?'Klip hazırlanıyor…':ui.view==='top'?'Klip için izometrik veya iç mekân seç':'6 sn kamera hareketi'
  $('assembly').hidden=ui.view!=='iso'
  $('assembly').disabled=loading||!state.blender||ui.view!=='iso'
  $('assembly').querySelector('span').textContent=making==='assembly'?'Kurulum hazırlanıyor…':'6 sn kurulum animasyonu'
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
    (ui.quality==='cinema'?'Yürüyüş için Taslak veya Yüksek seç.':fmt(seconds)+' sn · '+(dirty?'Rota denetleniyor…':state.outputs?.some(o=>o.walk)?'Yürüyüş filmi hazır.':'Rota hazır. Filmi oluşturabilirsin.')):
    'Zemin katta giriş kapısını ve durakları seç.')
  $('routeHint').classList.toggle('danger',!!walkIssue)
  $('tour').textContent=making==='tour'?'Hazırlanıyor…':'15 sn villa turu'
  $('showcase').textContent=making==='showcase'?'Hazırlanıyor…':'25 sn sunum turu'
  $('exterior').textContent=making==='exterior'?'Hazırlanıyor…':'5 sn bahçe çekimi'
  $('explore').querySelector('span').textContent=making==='explore'?'Hazırlanıyor…':'Keşif turu'
  $('walk').querySelector('span').textContent=making==='walk'?'Yürüyüş hazırlanıyor…':'Plandan yürüyüşe'
  $('tourInfo').classList.toggle('danger',!!routeIssue)
  const tip=canTour('walk')?'Keşif turunda odaları seç. Yürüyüşte plandan başlayıp rotayı kesintisiz izle.':
    'Keşif turunda katları, odaları ve dış alanları gez. Süre plana göre değişir.'
  $('tourInfo').textContent=routeIssue?routeIssue:ui.quality==='cinema'?'Tur ve bahçe çekimi için Taslak veya Yüksek seç.':
    (ui.quality==='draft'?'540p':'1080p')+' · '+tip+' Cephe ve peyzaj temsilidir.'
  $('engine').hidden=!!state.blender
  $('engine').textContent='Render için Blender kurulumunu kontrol et.'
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
  $('progress').textContent=state.busy?'Çalışıyor':''
  $('badge').hidden=!state.outputs?.length
  document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('ready',!!output(b.dataset.view)))
  $('cinemaInfo').hidden=ui.quality!=='cinema'
  $('cinemaInfo').textContent='2304 × 1440 · Klip 720p / 24 kare/sn. '+(plan?.environment?'Seçtiğin 3B çevre kullanılır.':state.textures?.woodland?'4K orman manzarası temsilidir.':'Mobilya ve çevre bölümünden bahçe seçebilirsin.')
  $('agents').innerHTML=(state.agents||[]).map(a=>{
    const statusText={done:'Tamam',running:'Çalışıyor',waiting:'Bekliyor',error:'Hata'}[a.status]||a.status
    const cls=/done|ok|ready|hazır|bitti|tamam|başar/i.test(a.status)?'good':/error|fail|hata/i.test(a.status)?'bad':/run|işle|çalış/i.test(a.status)?'wait':''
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
        state.error='Plan başka bir sekmede değişti. Güncel plan için sayfayı yenile.'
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
          message(mediaNames[ui.media]+' hazır.')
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
  if(dirty)throw new Error(state.error||'Plan kaydedilemedi.')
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
const input=(title,key,value,type='number',attr='')=>`<label>${title}<input data-field="${key}" type="${type}" ${attr} ${type==='number'?'step="any"':''} value="${esc(value)}"></label>`
const select=(title,key,map,value)=>`<label class="wide">${title}<select data-field="${key}">${Object.keys(map).map(k=>`<option value="${k}" ${k==value?'selected':''}>${map[k]}</option>`).join('')}</select></label>`
function properties(){
  const f=floor(),s=ui.selected
  let title='Kat bilgileri',body='',extra=''
  if(!s){
    const area=f.rooms.reduce((sum,r)=>sum+r.rect[2]*r.rect[3],0)
    const stats=[[fmt(area)+' m²','Toplam alan'],[new Set(f.rooms.map(r=>r.name)).size,'Oda'],[f.walls.length,'Duvar'],[f.items.length,'Eşya']]
    extra='<div class="stats">'+stats.map(([n,label])=>`<div><strong>${n}</strong><small>${label}</small></div>`).join('')+'</div>'
    body=input('Kat adı','name',f.name,'text')+input('Yükseklik (m)','height',f.height)
  }else{
    const v=f[s.type][s.index]
    title={walls:'Duvar',rooms:'Oda',openings:'Açıklık',items:'Mobilya'}[s.type]
    if(v.rect){
      if(s.type==='rooms')body+=input('Oda adı','name',v.name,'text')
      else body+=select('Yön','rotation',{0:'0°',90:'90°',180:'180°',270:'270°'},v.rotation||0)
      body+=select('Tür','kind',s.type==='rooms'?rooms:items,v.kind)
      body+=['X (m)','Y (m)','En (m)','Boy (m)'].map((k,i)=>input(k,i,v.rect[i])).join('')
    }else if(s.type==='walls'){
      body=['X₁ (m)','Y₁ (m)','X₂ (m)','Y₂ (m)','Kalınlık (m)'].map((k,i)=>input(k,i,v[i])).join('')+`<span class="label">Uzunluk<strong>${fmt(length(v))} m</strong></span>`
      body+=select('Yapı elemanı','parapet',{0:'Duvar',1:'Korkuluk'},f.parapets?.includes(s.index)?1:0)
    }else{
      body=select('Tür','kind',openings,v.kind)+input('Merkez (m)','offset',v.offset)+input('Genişlik (m)','width',v.width)+input('Eşik (m)','sill',v.sill??(v.kind==='window'?.86:0))+input('Yükseklik (m)','height',v.height??(v.kind==='window'?1.38:2.18))
    }
    body+='<button id="remove" class="plain danger wide"><i>'+icon('delete')+'</i>Seçimi sil</button>'
  }
  const notes=Array.isArray(plan.notes)&&plan.notes.length?`<details ${ui.source?'open':''}><summary>Plan notları (${plan.notes.length})</summary>${plan.notes.map(n=>'<p>'+esc(n)+'</p>').join('')}</details>`:''
  $('properties').innerHTML=`<h2>${title}${s?'<button id="clear" title="Seçimi kaldır"><i>'+icon('close')+'</i></button>':''}</h2>${extra}<div class="fields">${body}</div>${s?'':notes}`
  if(s){
    $('remove').onclick=remove
    $('clear').onclick=()=>{ui.selected=null;refresh()}
  }
}
// The comparison is scoped to this dialog. The selected file never enters
// application state, a form submission, the project JSON or the HTTP API.
let photoURL='',photoRequest=0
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
  $('photoZoom').title=zoom===4?'Tam kareye dön':(zoom*2)+' kat büyüt'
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
$('photoBase').onerror=()=>{$('photoHint').textContent='Blender görüntüsü açılamadı.'}
function splitPhoto(){
  const split=$('photoSplit')
  $('photoFrame').style.setProperty('--split',split.value+'%')
  const legend=$('photoLegend')
  split.setAttribute('aria-valuetext',`${legend.firstElementChild.textContent} %${split.value}, ${legend.lastElementChild.textContent} %${100-split.value}`)
}
$('photoSplit').oninput=splitPhoto
async function comparePhoto(src,before=false){
  const request=++photoRequest,image=new Image()
  $('photoHint').textContent='Görsel açılıyor…'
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
    const note=before?'İki kare de aynı planın Blender çıktısı.':'Fotoğraf temsilidir, plandan farklı olabilir.'
    $('photoHint').textContent='Sürükle veya ok tuşlarını kullan. '+note+(crop?' Karşılaştırma için kenarlar kırpıldı.':'')
  }catch{
    if(request===photoRequest)$('photoHint').textContent='Görsel açılamadı. Bir JPEG veya PNG dosyası seç.'
  }finally{
    if(src.startsWith('blob:')&&src!==photoURL)URL.revokeObjectURL(src)
  }
}
function openPhoto(out,before=false){
  showDetail(1)
  $('photoZoomHint').hidden=true
  const legend=$('photoLegend')
  $('photoOverlay').hidden=legend.hidden=true
  $('photoTitle').textContent=before?'Işık ve doku karşılaştırması':'Fotoğraf denemesi'
  $('photoPick').hidden=before
  legend.firstElementChild.textContent=before?'Önce':'3B · Blender'
  legend.lastElementChild.textContent=before?'Sonra':'Fotoğraf · Temsili'
  $('photoSplit').setAttribute('aria-label',before?'Önceki görüntünün payı':'Blender görüntüsünün payı')
  $('photoBase').alt=before?'Önceki render':'Blender iç mekân renderı'
  $('photoSample').alt=before?'Yeni render':'Temsili fotoğraf denemesi'
  $('photoBase').src=before?out.before:out.url
  $('photoHint').textContent='Blender görüntüsüyle karşılaştırmak için JPEG veya PNG seç. Dosya tarayıcında kalır.'
  $('photoDialog').showModal()
  fitPhoto()
  if(before)return comparePhoto(out.url,true)
  if(typeof out.photo==='string'&&/^\/files\/[^/\\?#]+\.(png|jpe?g)$/i.test(out.photo))comparePhoto(out.photo)
}
$('photoPick').onclick=()=>$('photoFile').click()
$('photoFile').onchange=e=>{
  const file=e.target.files[0]
  e.target.value=''
  if(!file)return
  if(!['image/jpeg','image/png'].includes(file.type)){
    $('photoHint').textContent='JPEG veya PNG dosyası seç.'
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
  open.innerHTML=icon('layers')+'Plandan seç'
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
  menu.setAttribute('aria-label',title+' bölümü')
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
  const previous=step(-1,'Önceki bölüm'),next=step(1,'Sonraki bölüm')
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
  const title={explore:'Keşif',walk:'Yürüyüş',showcase:'Sunum'}[kind]
  const strip=document.createElement('nav')
  strip.className='chapters'
  strip.setAttribute('aria-label',title+' bölümleri')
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
    const names={plan:'Plan',structure:'Katlar',roof:'Çatı',garden:'Bahçe',approach:'Yaklaşma',
                 entrance:'Giriş',placement:'Yerleşim',living:'Salon'}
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
  download.textContent='Zaman çizelgesi'
  box.querySelector('.downloads').append(download)
}

function preview(){
  const out=output(),box=$('preview')
  box.classList.remove('full')
  $('renderedQuality').textContent=''
  if(out){
    const choices=[
      {id:'still',label:'Görsel',url:out.url,blend:out.blend},
      {id:'detail',label:'Detay',url:out.detail},
      {id:'clip',label:out.assembly?'Kamera':'Klip',url:out.movie,blend:out.motionBlend},
      {id:'tour',label:'Tur',url:out.tour},
      {id:'showcase',label:'Sunum',url:out.showcase,events:out.showcaseEvents},
      {id:'explore',label:'Keşif',url:out.explore,events:out.exploreEvents},
      {id:'walk',label:'Yürüyüş',url:out.walk,events:out.walkEvents},
      {id:'exterior',label:'Bahçe',url:out.exterior},
      {id:'assembly',label:'Kurulum',url:out.assembly,blend:out.assemblyBlend}
    ].filter(item=>item.url)
    const selected=choices.find(item=>item.id===ui.media)||choices[0]
    const movie=movieLabels[selected.id]
    const quality=out[selected.id+'Quality']||out.quality
    const label={draft:'Taslak',final:'Yüksek',cinema:'Sinematik'}[quality]||(/^\d{3,4}p$/.test(quality)?quality:'')
    $('renderedQuality').textContent=selected.id==='detail'?'Detay · Yakın plan':label?selected.label+' · '+label:''
    const tabs=choices.length>1?`<div class="seg media-select" role="group" aria-label="Render çıktıları">${choices.map(item=>`<button data-media="${item.id}">${item.label}</button>`).join('')}</div>`:''
    const media=movie?`<video src="${esc(selected.url)}" aria-label="${movie}" controls playsinline preload="metadata"></video>`:`<img alt="${viewNames[ui.view]} render" src="${esc(selected.url)}" title="Büyüt">`
    const links=[[movie?'MP4':'PNG',selected.url],['BLEND',selected.blend],['GLB',selected.id==='detail'||tourModes.includes(selected.id)?null:out.glb]].filter(p=>p[1])
    box.innerHTML=`${tabs}${media}<div class="downloads"><button data-back>Plana dön</button>${links.map(([n,url])=>`<a href="${esc(url)}" download><i>${icon('download')}</i>${n}</a>`).join('')}</div>`
    if(selected.events?.length)addChapters(box,selected.events,selected.id)
    if(selected.id==='still'&&out.url&&ui.view==='interior'){
      for(const before of out.before?[false,true]:[false]){
        const button=document.createElement('button')
        button.id=before?'renderCompare':'photoCompare'
        button.innerHTML='<i>'+icon('split')+'</i>'+(before?'Önce / sonra':'Fotoğraf denemesi')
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
    const waiting=mediaNames[activeRender?.media||'still']+' hazırlanıyor…'
    box.innerHTML=`<div class="empty"><i>${icon('cube')}</i><h3>${state.busy?waiting:'Bu açı için render yok'}</h3><p>${state.busy?'Bu işlem birkaç dakika sürebilir. Bu sırada kat planına göz atabilirsin.':'Kamera açısını ve kaliteyi seçip “Render al” düğmesine bas.'}</p><button data-back>Kat planına dön</button></div>`
  }
  box.querySelector('[data-back]').onclick=()=>mode('plan')
}
function refresh(){
  if(!plan)return
  const rendering=ui.mode==='render'
  $('name').value=plan.name
  $('floors').innerHTML=plan.floors.map((f,i)=>`<button data-floor="${i}">${esc(f.name)}</button>`).join('')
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
    const detail=camera?'Kamera · '+(next.rooms[camera.room]?.name||'İç mekân')+' — '+camera.reason+' ':''
    $('changes').textContent='Bu katta eşya sayısı '+old.items.length+' → '+next.items.length+'. '+(changedNames?changedNames+' oda güncellendi. ':'')+detail+'Kabul edersen öneri tüm katlara uygulanır.'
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
  let val=['name','kind'].includes(key)?el.value.trim():Number(el.value)
  if(typeof val==='string'&&/[<>]/.test(val)){properties();return message('Açılı parantez kullanma.')}
  if(!el.value||val===''){properties();return}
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
    if(tool==='openings'&&hit?.type!=='walls')return message('Duvar çizgisini seç.')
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
    drag.obj={name:'Oda '+(floor().rooms.length+1),kind:'other',rect:[Math.min(x,p[0]),Math.min(y,p[1]),Math.abs(dx),Math.abs(dy)]}
    ui.sketch=`<rect x="${drag.obj.rect[0]}" y="${drag.obj.rect[1]}" width="${Math.abs(dx)}" height="${Math.abs(dy)}"/>`
    $('hint').textContent=fmt(Math.abs(dx))+' × '+fmt(Math.abs(dy))+' m'
  }else{
    const a=tool==='ruler'||Math.abs(dx)>Math.abs(dy)?p[0]:x,b=tool==='ruler'||Math.abs(dy)>=Math.abs(dx)?p[1]:y
    drag.obj=[x,y,a,b,.16]
    ui.sketch=`<path d="M${x} ${y}L${a} ${b}"/>`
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
  if(plan.floors.length>=12)return message('En fazla 12 kat eklenebilir.')
  const before=snapshot()
  const previous=floor()
  const next=copy(previous)
  next.name=plan.floors.length+'. Kat'
  next.items=[]
  delete next.source_box;delete next.px_per_m;delete next.camera
  plan.floors.push(next)
  ui.floor=plan.floors.length-1
  ui.selected=null
  fit();changed(before)
  $('floors').lastElementChild.scrollIntoView({block:'nearest'})
  message('Duvar ve oda düzeni yeni kata kopyalandı.')
}
$('undo').onclick=()=>undo(history,future)
$('redo').onclick=()=>undo(future,history)
$('fit').onclick=$('percent').onclick=fit
$('plus').onclick=()=>zoom(1.2)
$('minus').onclick=()=>zoom(1/1.2)
for(const k of ['source','dims','labels','lower'])$(k).onclick=()=>{ui[k]=!ui[k];refresh()}
$('name').onchange=e=>{
  if(/[<>]/.test(e.target.value)){e.target.value=plan.name;return message('Açılı parantez kullanma.')}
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
const importFile=()=>$('file').files[0]
const importJSON=file=>!!file&&/\.json$/i.test(file.name)
let matchingImport=null, readingImport=null, savedImport=null, importReview=null, writingImport=false

function importText(id,text=''){
  $(id).textContent=text
  $(id).hidden=!text
}
function syncImporter(){
  const file=importFile(), json=importJSON(file), waiting=!!matchingImport||!!readingImport
  $('filename').textContent=file?.name||'Dosya seç veya buraya sürükle'
  $('file').disabled=writingImport
  $('width').disabled=json||writingImport||!!matchingImport
  $('width').readOnly=!!savedImport&&$('importReuse').checked
  $('importMatch').hidden=!savedImport||!!importReview
  $('drop').hidden=!!importReview
  $('scale').hidden=json||!!importReview
  $('importBack').hidden=!importReview
  $('importBack').disabled=writingImport
  $('importTitle').textContent=importReview?(importReview.reused?'Kayıtlı proje':'Çizimden çıkan taslak'):'Plan yükle'
  $('importReuse').disabled=writingImport
  $('importSuggestions').disabled=writingImport
  $('importWindows').disabled=writingImport
  $('importWindowOptions').hidden=!importReview?.windowProposals?.some(floor=>floor.length)
  $('submit').hidden=!!importReview
  $('submit').disabled=!file||waiting||writingImport
  $('submit').textContent=json?'Planı aç':readingImport?'Çizim okunuyor…':'Planı önizle'
  $('importPreview').hidden=!importReview
  $('importOptions').hidden=!importReview||importReview.reused||!importReview.suggested
  $('applyImport').hidden=!importReview
  $('applyImport').disabled=writingImport
  $('applyImport').textContent=writingImport?'Plan uygulanıyor…':'Planı uygula'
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
  importText('importError')
  importText('importFeedback')
}

async function fileChanged(){
  matchingImport?.abort()
  matchingImport=null
  clearImportReview()
  savedImport=null
  $('importReuse').checked=false
  $('width').value=''
  const file=importFile()
  if(!file||importJSON(file)){syncImporter();return}
  const request=new AbortController()
  matchingImport=request
  importText('importFeedback','Yerel kayıt aranıyor…')
  syncImporter()
  try{
    const match=await api('match',file,request.signal)
    if(matchingImport!==request)return
    if(match.found){
      savedImport=match
      $('width').value=match.width
      $('importReuse').checked=true
      $('importMatchNote').textContent=`“${match.name}” bu bilgisayarda kayıtlı. Seçiliyse kayıtlı plan aynen geri açılır. Çizimi yeniden okumak için işareti kaldır.`
    }
    importText('importFeedback')
  }catch(e){
    if(matchingImport!==request)return
    importText('importFeedback','Yerel kayıt kontrol edilemedi. Çizimi yeniden okuyabilirsin.')
  }finally{
    if(matchingImport===request){matchingImport=null;syncImporter()}
  }
}

function drawImportFloor(){
  if(!importReview)return
  const index=+$('importFloor').value
  const current=importReview.barePlan&&!$('importSuggestions').checked?importReview.barePlan:importReview.plan
  const floor=current.floors[index]
  $('importRoute').hidden=!$('importSuggestions').checked||!$('importRoute').textContent
  const additions=$('importWindows').checked?importReview.windowProposals[index]||[]:[]
  const stats=$('importCounts').querySelectorAll('dd')
  const opened=current.floors.reduce((n,f)=>n+f.openings.length,0)
  const extra=$('importWindows').checked?importReview.windowProposals.flat().length:0
  stats[2].textContent=extra?opened+' + '+extra:opened
  stats[3].textContent=current.floors.reduce((n,f)=>n+f.items.length,0)
  $('importSourceField').hidden=!floor.source_box||!floor.px_per_m
  const compare=$('importSource').checked&&!$('importSourceField').hidden
  draw($('importDrawing'),{...floor,items:compare?[]:floor.items,openings:[...floor.openings,...additions]},{
    width:560,height:250,bounds:bbox(floor),zoom:1,dx:0,dy:0,labels:!compare,compact:true,patternPrefix:'import-',
    source:compare,url:importReview.url,
  })
  const unknown=[...new Set(floor.rooms.filter(r=>r.kind==='other').map(r=>r.name))]
  importText('importCheck',unknown.length?'İşlevi belirsiz alanlar · '+unknown.join(', '):'')
  const names=[...new Set(floor.rooms.map(room=>room.name))]
  $('importRooms').textContent=names.length?names.join(' · '):'Bu katta oda alanı bulunamadı.'
}
function showImportReview(result){
  const floors=result.plan.floors
  const tally=key=>floors.reduce((sum,floor)=>sum+floor[key].length,0)
  $('importCounts').replaceChildren(...[
    ['Kat',floors.length],['Duvar',tally('walls')],['Açıklık',tally('openings')],['Eşya',tally('items')],
  ].map(([name,count])=>{
    const cell=document.createElement('div'), term=document.createElement('dt'), value=document.createElement('dd')
    term.textContent=name;value.textContent=count;cell.append(term,value)
    return cell
  }))
  const route=!!result.plan.tour?.walk?.length
  const additions=route?'Mobilyalar ve yürüyüş rotası öneridir.':'Yerleşim bir öneridir.'
  $('importOverview').textContent=result.reused
    ?'Yerel kayıt bulundu. Plan, ölçek ve düzenlemeler aynen geri açılır.'
    :'Çizimden çıkarılan duvar ve açıklıkları kontrol et.'+(result.suggested?` ${additions}`:'')
  const stops=result.plan.tour?.walk?.filter(s=>Number.isInteger(s.room)&&s.label).map(s=>s.label)||[]
  importText('importRoute',!result.reused&&stops.length?'Yürüyüş · '+stops.join(' → '):'')
  $('importSource').checked=false
  $('importWindows').checked=false
  $('importWindowLabel').textContent=`Cepheye ${result.windowProposals.flat().length} pencere ekle`
  $('importFloor').replaceChildren(...floors.map((floor,i)=>new Option(floor.name,i)))
  $('importFloorField').hidden=floors.length<2
  $('importSuggestions').checked=true
  $('importSuggestionsLabel').textContent=route?'Mobilya ve rota önerisini ekle':'Yerleşim önerisini ekle'
  drawImportFloor()
}

async function readImport(){
  const file=importFile()
  if(!file||matchingImport||readingImport||writingImport||busy())return
  if(importJSON(file)){replacePlan(false);return}
  if(importReview)return
  const width=$('width').value, reuse=!!savedImport&&$('importReuse').checked
  const request=new AbortController()
  readingImport=request
  importText('importError')
  importText('importFeedback','Çizim okunuyor…')
  syncImporter()
  try{
    await flushSave()
    if(readingImport!==request)return
    const revision=state.revision
    const query=new URLSearchParams({width,reuse:reuse?'1':'0'})
    const result=await api('preview?'+query,file,request.signal,revision)
    if(readingImport!==request)return
    if(!result.token)throw new Error('Önizleme alınamadı. Tekrar dene.')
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
        $('importer').scrollTop=0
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
        throw new Error('Plan veya dosya değişti. Çizimi yeniden önizle.')
      }
      const bare=!review.reused&&review.suggested&&!$('importSuggestions').checked
      const query=new URLSearchParams({width:review.width,token:review.token,bare:bare?'1':'0',windows:$('importWindows').checked?'1':'0'})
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
  if($('importReuse').checked&&savedImport)$('width').value=savedImport.width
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
$('importSuggestions').onchange=drawImportFloor
$('importWindows').onchange=drawImportFloor
$('importForm').onsubmit=e=>{e.preventDefault();readImport()}
$('applyImport').onclick=()=>{if(importReview)replacePlan(false,importReview)}
$('example').onclick=()=>replacePlan(true)
$('rememberDrawing').onclick=async()=>{
  if(!state.source||busy()||writingImport||matchingImport||readingImport)return
  writingImport=locked=true
  status();syncImporter();importText('importRememberStatus','Yerel kayıt hazırlanıyor…')
  try{
    await flushSave()
    const result=await api('remember',{})
    importText('importRememberStatus',`“${result.name}” bu çizim için yerelde saklandı.`)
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
  $('aiStatus').textContent='Bu özellik için Ollama çalışıyor olmalı ve bilgisayarında en az bir yerel model kurulu olmalı.'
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
  $('aiStatus').textContent=model+' yerleşimi inceliyor. Bu işlem birkaç dakika sürebilir.'
  try{
    await flushSave()
    const result=await api('advise',{plan:copy(plan),model},request.signal)
    if(result.parent!==state.revision)throw new Error('Öneri bu plan sürümüne ait değil.')
    const candidate=checkPlan(result.proposal)
    if(candidate.floors.length!==plan.floors.length)throw new Error('Önerideki kat sayısı değişti. Plan korunuyor.')
    if(JSON.stringify(candidate)===JSON.stringify(plan))throw new Error('Model mevcut yerleşimde bir değişiklik önermedi.')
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
    message('Öneri uygulandı. Geri alabilirsin.')
  }catch(e){state.error=e.message;message(e.message)}
  finally{locked=false;status()}
}
$('reject').onclick=()=>{
  proposal=null;proposalRevision=null
  refresh()
  message('Öneri atıldı. Mevcut plan korundu.')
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
  const data={plan,floor:ui.floor,view:ui.view,quality:ui.quality}
  if(media==='assembly')data.assembly=true
  if(tour)data.tour=true
  if(tour&&media!=='tour')data[media]=true
  try{
    await flushSave()
    state=await api(motion?'motion':'render',data)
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
// Open a reviewed view without modifying the plan or launching a render.
function openSavedView(){
  if($('tourMap').open)$('tourMap').close()
  if(!plan||busy()||dirty)return
  const match=/^#(\d+)\/(interior|iso|top)(?:\/(clip|assembly|tour|showcase|explore|walk|exterior|photo|compare|detail))?$/.exec(location.hash)
  if(!match)return
  const [,number,view,media]=match
  const index=Number(number)-1
  const row=state.outputs?.find(o=>o.floor===index&&o.view===view)
  if(tourModes.includes(media)&&!row?.[media]){
    if($('photoDialog').open)$('photoDialog').close()
    if(plan.floors[index]){ui.floor=index;ui.view=view;fit()}
    mode('plan')
    message(mediaNames[media]+' bu plan ve görünüm için kaydedilmemiş.')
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
    const catalog=await api('catalog')
    openDesign({catalog,api,plan,revision:state.revision,floor:ui.floor,
      room:ui.selected?.type==='rooms'?ui.selected.index:0,
      apply:async(candidate,parent)=>{
        checkPlan(candidate)
        const saved=await api('plan',candidate,undefined,parent)
        remember(snapshot())
        plan=candidate;state=saved;ui.source=false
        fit();mode('plan')
        message('Seçimler kaydedildi. Yeni görünüm için render alabilirsin.')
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
        message('Öneri reddedildi. Plan korundu.')
      },
      apply:async({proposal,parent})=>{
        const updated=checkPlan(proposal)
        const saved=await api('plan',updated,undefined,parent)
        remember(snapshot())
        state=saved;plan=updated
        ui.floor=0;ui.view='interior';ui.media='still'
        if(ui.quality==='cinema')ui.quality='draft'
        fit();mode('plan')
        message('Rota kaydedildi. “Plandan yürüyüşe” ile filmi başlatabilirsin.')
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
  $('connect').textContent=c.enabled?'Ajan · Açık':'Ajan bağla'
  $('pendingRoute').hidden=!c.pending
  $('pendingRoute').disabled=busy()
  $('connect').classList.toggle('active',!!c.enabled)
  if(!agentDialog.open)return
  $('agentSwitch').textContent=c.enabled?'Erişimi kapat':'Erişimi aç'
  $('agentReview').hidden=!c.pending
  $('agentApprove').hidden=!c.enabled||c.pending
  $('agentApprove').textContent=c.approved?'Render iznini kaldır':'Bir rendera izin ver'
  $('agentFeedback').textContent=!c.enabled?'Erişim kapalı.':c.pending?'Yeni rota önerisi var. Kaydetmeden önce haritada incele.':
    c.busy?'Studio çalışıyor…':c.approved?'Bu sürüm için bir render izni verildi.':
    'Ajan planı okuyabilir ve rota önerebilir. Render izni bekleniyor.'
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
          try{await navigator.clipboard.writeText(text);$(id).textContent='Kopyalandı'}
          catch{$('agentFeedback').textContent='Yukarıdaki ayarları seçip kopyala.'}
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
  if(!plan||dirty&&!saveTimer&&state.error)return message('Önce plandaki kayıt hatasını düzelt.')
  $('copyConfig').textContent='MCP ayarını kopyala'
  $('copyCommand').textContent='Komutu kopyala'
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
