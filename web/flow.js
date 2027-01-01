import {t,tn,labels,onLanguage,requestHeaders,localized,format,decimalText,
  language} from './lang.js'
import {scenePicker} from './scene.js'
import {draw,mediaURL,pngData,decimal,typed,roomName,floorName,straightened,
  straightenedLabel} from './plan.js'
import {groundRoute, paintRoute, importBounds} from './overlay.js'

const $=id=>document.getElementById(id)
const node=(tag,text,cls)=>{
  const el=document.createElement(tag)
  if(text!=null)el.textContent=text
  if(cls)el.className=cls
  return el
}
const kinds=labels({walk:'flow.from.plan.to.walkthrough',edit:'flow.edited.film',showcase:
  'flow.showcase.film',explore:'flow.room.by.room.exploration',tour:'flow.architectural.tour',
  exterior:'flow.garden.shot',assembly:'flow.assembly.animation',orbit:'flow.isometric.clip',clip:
  'flow.interior.clip',interior:'flow.interior.image',iso:'flow.isometric.image',top:
  'flow.top.view'})
const qualities=labels({draft:'flow.draft',final:'flow.high',cinema:'flow.cinematic'})
// Sizes of the edited film (film_style.SIZES), smallest first.
const sizes=labels({'360p':'flow.360p.draft','720p':'flow.720p','1080p':'flow.1080p','4k':
  'flow.4k'})
// Only the ready-made looks are offered for now. The other facades, sets, gardens and lights keep
// their questions and code: true shows them again. A saved plan that uses one keeps it.
const ownStyles=false
const prompts=[
  'flow.japandi.furniture.aegean.garden','flow.create.a.high.quality',
  'flow.create.a.6.second','flow.make.a.25.second'
]
let promptChoice=null
const briefText=()=>promptChoice?t(promptChoice,{},'tr'):$('prompt').value
let scene
const pages=['plan','request','review','result']
let state,catalog,step=1,locked=false,file,url,source,base,upload,draft,images=[],floor=0
let matchingWidth=null, active=null, critique=null, resultItem=null, stagePaint=null
let fileStraightened=false,matchedAgentNotice=false
// Request wizard: one question per screen. Only the display changes; the preview request is the same.
let wiz=1
// The ready-made film offered for the open plan (null: not asked, or an older Studio) and the pack.
let filmOffer=null,filmPack=null,filmOn=''
// The house of a photo: {stage, file, url, job, message, result}; its offer is filmOffer.photo.
let house=null,houseOn=false
// The same on the first page, for someone without a plan: {url, job, message}.
let started=null
// The offer of one ready-made film; an older Studio has only the one.
const filmOf=(id,photo=false)=>{
  const own=photo?filmOffer?.photo:filmOffer?.offers?.[id]
  return own?{...own,offers:filmOffer.offers,photo:filmOffer.photo}:filmOffer
}
let setupState=null,setupStarting=false,setupPolling=false,setupError=''
// The stage gallery that belongs to each question; the plan otherwise.
const wizTabs={1:'plan',2:'plan',3:'plan',4:'plan',5:'environment',6:'plan',7:'plan',8:'plan'}
// Questions answered with a sample photo above the plan (renders of the Avlu example).
const wizPhotos={2:'pack',3:'room',4:'facade',6:'light',8:'garden'}
// Optional model agents. Labels name the exact model; the server never substitutes another one.
const AI=labels({claude:'flow.claude.code.opus.5',codex:'flow.codex.astra.6.3',fable:
  'flow.claude.code.fable.5'})
// Short model names for the director panel title.
const aiModel=labels({claude:'flow.opus.5.5',codex:'flow.astra.6.3',fable:'flow.fable.5.2'})
const aiStages=labels({architecture:'flow.architectural.analysis',width:'flow.scale',design:
  'flow.design',draft:'flow.blender.draft',critic:'flow.critic',revision:'flow.revision'})
const aiOrder=Object.keys(aiStages)
const aiEnd=labels({done:'flow.ready',error:'flow.error',cancelled:'flow.stopped'})
const aiGuides={
  claude:['flow.claude.code.was.not',
    'https://code.claude.com/docs/en/setup','flow.claude.code.setup.guide'],
  codex:['flow.codex.was.not.found',
    'https://github.com/openai/codex','flow.codex.setup.guide']
}
// Fable runs through Claude Code, so it shares the Claude Code setup guidance.
aiGuides.fable=aiGuides.claude
const aiKey='planfilm-ai'
// Model previews, director and draft frames are only ever shown as inline PNG data (pngData);
// files the Studio serves only as /files/<name> (mediaURL). Both live in plan.js.
const frameImages=list=>Array.isArray(list)?list.filter(i=>i&&typeof i==='object'&&pngData(i.src)):[]
// pending: the one automatic start a file selection earns (consent given before choosing it).
// Every later start for the same drawing is an explicit button press.
const ai={provider:'local',consent:false,status:null,statusError:null,loginNote:null,loginCommand:null,job:null,
  pending:null,manual:null,checked:null,watch:0,request:0}
// Back → Devam with the same drawing and width keeps the preview an agent is bound to
// (the server keeps previews 15 minutes), so navigation never re-sends the drawing.
const UPLOAD_KEEP=10*60*1000
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const downloadPoll=700
const downloadMB=n=>Math.round(n/1e6)+' MB'
const aiDone=stage=>Object.hasOwn(aiEnd,stage)
const aiLive=()=>!!ai.job&&!aiDone(ai.job.stage)
const aiHolds=()=>step===2&&aiLive()&&ai.job.bound
const icons={
  external:'M7 17 17 7M7 7h10v10',
  right:'M4 12h16m-7-7 7 7-7 7',
  upload:'M12 16V3m-5 5 5-5 5 5M4 14v5q0 2 2 2h12q2 0 2-2v-5',
  lock:'M7 10V7a5 5 0 0 1 10 0v3M5 10h14v11H5zM12 14v3'
}
for(const i of document.querySelectorAll('[data-icon]')){
  i.innerHTML=`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${icons[i.dataset.icon]}"/></svg>`
}

async function api(path,data){
  const config=data===undefined?{}:{method:'POST',body:data instanceof Blob?data:JSON.stringify(data),
    headers:{'If-Match':'"'+state.revision+'"'}}
  config.headers=requestHeaders(config.headers)
  const res=await fetch('/api/'+path,config)
  const value=localized(await res.json())
  if(!res.ok){
    const e=Error(value.error||t('flow.the.operation.could.not'))
    e.status=res.status
    throw e
  }
  return value
}
function note(id,msg){
  if(typeof msg==='function')msg=msg()
  $(id).hidden=!msg
  $(id).textContent=msg||''
}
function controls(){
  document.querySelectorAll('[data-step]').forEach(b=>{
    const n=Number(b.dataset.step)
    b.disabled=locked||n>=step||step===4
    if(n===step)b.setAttribute('aria-current','step')
    else b.removeAttribute('aria-current')
    b.querySelector('b').textContent=n<step?'✓':n
  })
  document.querySelectorAll('.panel button,.panel input,.panel textarea,.panel select').forEach(b=>b.disabled=locked)
  // A bound model run holds the preview until it ends or the user stops it explicitly.
  $('preview').disabled=locked||aiHolds()
  $('preview').title=aiHolds()?t('flow.waiting.for.an.agent'):''
  // While the model directs (or its run ended without a result) nothing is approved yet.
  $('finish').disabled=locked||dirBlocking()||!state?.blender||!!draft?.issue||(!$('reviewGate').hidden&&!$('ack').checked)
  $('edit').disabled=locked||dirBlocking()
  if(!locked&&step===2)scene?.gardenSwitches()
}
const stepStatus=labels({done:'flow.done',review:'flow.review',error:'flow.error',skipped:
  'flow.skipped'})
const candidateStatus=labels({eligible:'flow.eligible',selected:'flow.suggested',rejected:
  'flow.rejected',skipped:'flow.not.scored'})
const findCandidate=(report,id)=>report.candidates.find(c=>c.id===id)
function variantName(report){
  if(report.variant==='bare')return t('flow.empty.plan')
  if(!report.candidates.length)return t('flow.plan.as.read.no')
  const c=findCandidate(report,report.variant)
  return report.variant===report.selected
    ?t('flow.suggested.layout.name',{name:c?.label||t('flow.baseline.layout')})
    :c?.label||t('flow.baseline.layout')
}
// Item counts only; raw comparison scores stay in the collapsed diagnostics.
function measure(c){
  return c?.metrics?.items!=null?tn('flow.count.items',c.metrics.items):null
}
const unique=items=>[...new Set(items.filter(Boolean))]
const VISIBLE=3
// Long lists keep the first lines visible; the rest open from an accessible <details>.
function more(rest,label,make){
  const d=node('details',null,'more'),s=node('summary',label(rest.length))
  d.ontoggle=()=>{s.textContent=d.open?t('flow.show.less'):label(rest.length)}
  d.append(s,make(rest))
  return d
}
function shortList(items,label,cls){
  const list=lines=>{const ul=node('ul',null,cls);ul.append(...lines.map(i=>node('li',i)));return ul}
  if(items.length<=VISIBLE)return [list(items)]
  return [list(items.slice(0,VISIBLE)),more(items.slice(VISIBLE),label,list)]
}
// Before/after of the layout only; never a visual quality claim.
function beforeAfter(report,id){
  const box=node('div',null,'before-after'),base=findCandidate(report,'baseline')
  const side=(tag,name,text,cls)=>{
    const d=node('div',null,cls)
    d.append(node('em',tag),node('b',name),node('span',text))
    return d
  }
  if(!base)return box
  if(id==='baseline')box.append(side(t('flow.layout'),t('flow.baseline.layout.unchanged'),
    measure(base),'after'))
  else{
    const after=id==='bare'?null:findCandidate(report,id)
    box.append(side(t('flow.before'),base.label,measure(base)),node('i','→'),
      side(t('flow.after'),id==='bare'?t('flow.empty.plan'):after?.label||id,id==='bare'?
        t('flow.unfurnished'):measure(after),'after'))
  }
  return box
}
function fold(title,lines){
  const d=node('details'),list=node('ul',null,'direction-issues')
  list.append(...lines.map(i=>node('li',i)))
  d.append(node('summary',title),list)
  return d
}
// Says which layout is really used when the user's pick differs from the automatic one.
function layoutSummary(report,key){
  if(!key||key===report.selected)return report.summary
  const name=k=>k==='bare'?t('flow.empty.plan.unfurnished'):(findCandidate(report,k)?.label||
    t('flow.baseline.layout'))
  const auto=report.selected==='baseline'?t('flow.the.baseline.layout.was'):
    t('flow.automatic.suggestion',{name:name(report.selected)})
  const tail=report.confidence?.blocking?' '+t('flow.inferred.room.functions') : ''
  return t('flow.your.chosen.layout.will',{name:name(key),suggestion:auto})+tail
}
// origin: model provider id when the report came from a real model, otherwise local heuristics.
// choice: variant to preselect (the user's earlier manual pick wins over any proposal).
function directionPanel(el,report,{pick=false,suggested=false,gated=false,origin=null,choice=null}={}){
  el.replaceChildren()
  el.hidden=!report
  if(!report)return
  const head=node('div',null,'direction-head'),title=node('span',null,'direction-title')
  const model=Object.hasOwn(AI,origin??'')
  title.append(node('strong',t('flow.art.direction')),node('span',model?AI[origin]:t('flow.local'),
    'source '+(model?'model':'local')))
  head.append(title,node('span',report.review?t('flow.review.needed'):t('flow.no.blockers.found'),
    'badge '+(report.review?'review':'done')))
  el.append(head)
  const many=report.candidates.length>0
  const keys=pick&&many?[...report.order.filter(k=>findCandidate(report,k)),...(suggested?['bare']:[])]:[]
  const chosen=choice!=null&&keys.includes(choice)?choice:null
  let compare=many?beforeAfter(report,chosen||report.variant||report.selected):null
  if(pick&&many){
    // Any safe, scored variant can be previewed; the server refuses everything else.
    const label=node('label',t('flow.layout')),select=node('select')
    select.id='variant'
    for(const key of report.order){
      const c=findCandidate(report,key)
      if(c)select.add(new Option([c.label,key===report.selected?t('flow.suggested'):
        null].filter(Boolean).join(' · '),key))
    }
    if(suggested)select.add(new Option(t('flow.empty.plan.unfurnished2'),'bare'))
    select.value=chosen||report.selected
    select.onchange=()=>{
      ai.manual=select.value
      const next=beforeAfter(report,select.value);compare.replaceWith(next);compare=next
      summary.textContent=layoutSummary(report,select.value)
      overview()
    }
    label.append(select)
    el.append(label)
  }
  if(compare)el.append(compare)
  const summary=node('p',layoutSummary(report,pick&&many?(chosen||report.variant||report.selected):report.variant),'direction-summary')
  el.append(summary)
  if(!gated&&
    report.reasons.length){
    const label=tn('flow.count.review.reasons',report.reasons.length)
    el.append(fold(label,report.reasons))
  }
  if(report.issues.length)el.append(fold(tn('flow.count.notes',report.issues.length),report.issues))
  const details=node('details')
  details.append(node('summary',tn('flow.count.agent.steps',report.steps.length)))
  const steps=node('ol',null,'steps')
  for(const s of report.steps){
    const li=node('li',null,s.status)
    li.append(node('b',s.name),node('span',stepStatus[s.status]||s.status,'badge '+s.status),node('p',s.detail))
    for(const line of [...s.evidence,...s.changes])li.append(node('span',line,'evidence'))
    steps.append(li)
  }
  details.append(steps)
  if(report.candidates.length>1)details.append(node('p',
    t('flow.plan.comparison.scores')+report.candidates.map(c=>
    c.label+': '+(c.score!=null?c.score+'/100 · ':'')+candidateStatus[c.status]).join(' · '),'facts'))
  const b=report.budget
  details.append(node('p',t('flow.budget.proposals.comparisons.revisions', {proposals: b.proposals,
    assessments: b.assessments, corrections: b.corrections, replace: String(b.seconds).replace('.',
    ',')}),'facts'),
    node('p',t('flow.scores.compare.the.plans')+report.visual.detail,'facts'))
  el.append(details)
}
// Every reason stays in the gate; only the display is shortened. Approval is still required.
function gate(){
  const reasons=unique([...(draft?.direction?.reasons||[]),
    ...(critique?.review?critique.issues.map(i=>t('flow.draft.frame',{issue:i})):[])])
  $('gateTitle').textContent=t('flow.review.before.producing')+(reasons.length>1?
    ' · '+tn('flow.count.gate.reasons',reasons.length):'')
  $('gateReasons').replaceChildren(...shortList(reasons,n=>
    tn('flow.count.more.reasons',n)))
  $('reviewGate').hidden=!reasons.length
  $('ack').checked=false
  controls()
}
const hasBefore=()=>step===3&&!!draft?.direction?.candidates?.length&&draft.direction.variant!=='baseline'
// What the user still has to check. The frame check is automatic, never a final verdict.
function remaining(){
  const lines=[]
  if(state.blender&&!draft.issue){
    if(!critique)lines.push(images.length&&director.job?.stage==='done'?
      t('flow.the.model.checked.this'):t('flow.waiting.for.draft.frames'))
    // The director reviewed sample frames of the film, never every frame.
    if(director.job?.stage==='done'&&
      director.job.result?.film)lines.push(t('flow.the.model.checked.sample'))
    else lines.push(t('flow.review.the.frames.yourself'))
  }
  if(hasBefore())lines.push(t('flow.compare.layouts.using.the'))
  lines.push(t('flow.the.plan.is.saved'))
  const box=node('div',null,'remaining'),list=node('ul')
  list.append(...lines.map(l=>node('li',l)))
  box.append(node('strong',t('flow.remaining.checks')),list)
  return box
}
let critiqueResponse=null
function showCritique(res){
  critiqueResponse=res
  critique=res?.critique||null
  const box=$('critique')
  box.replaceChildren()
  if(critique){
    const passed=critique.status==='passed',unavailable=critique.status==='unavailable'
    const issues=unique(critique.issues||[])
    const verdict=node('div',null,'verdict '+(passed?'passed':'problem'))
    // Findings only. Review findings are listed once, in the approval gate above.
    let line
    if(unavailable)line=critique.detail||t('flow.the.check.failed.review')
    else if(critique.review)line=issues.length?tn('flow.count.review.findings',issues.length):
      t('flow.review.the.frames.yourself2')
    else line=issues.length?t('flow.no.blockers.minor.findings'):t('flow.no.clear.issues.found')
    verdict.append(node('strong',t('flow.lighting.and.framing.check')),node('span',line))
    if(!critique.review&&issues.length)verdict.append(...shortList(issues,n=>
      tn('flow.count.more.findings',n)))
    const m=critique.metrics||{},diag=[]
    if(critique.score!=null)diag.push(t('flow.raw.measurement.score',{score:critique.score}))
    for(const [i,r] of (Array.isArray(m.frames)?m.frames:[]).entries())
      if(r?.score!=null)diag.push((r.frame!=null?t('flow.frame',{number:r.frame}):
        t('flow.image',{number:i+1}))+' · '+r.score+'/100')
    if(m.repeated)diag.push(t('flow.repeated.frame',{frames:m.repeated}))
    if(m.skipped)diag.push(t('flow.unreadable.image',{frames:m.skipped}))
    if(diag.length){
      const d=node('details',null,'diagnostics')
      d.append(node('summary',t('flow.diagnostics')),node('p',
        t('flow.measures.lighting.framing.and'),'facts'))
      const ul=node('ul')
      ul.append(...diag.map(t=>node('li',t)))
      d.append(ul)
      verdict.append(d)
    }
    box.append(verdict)
  }
  if(res?.retry)box.append(node('p',res.retry.detail,res.retry.status==='better'?'hint':'warning'))
  if(res?.alternative){
    const alt=res.alternative,card=node('div',null,'candidate')
    card.append(node('strong',t('flow.second.candidate')),
      node('span',variantName(alt.direction||{variant:'',candidates:[
        ]})+t('flow.the.plan.changes.when')),
      button(t('flow.review.second.candidate'),()=>compare(alt,draft)))
    box.append(card)
  }
  box.append(remaining())
  gate()
}
function showDraft(d){
  draft=d
  review()
  const r=d.frameResult
  if(!r)return
  images=frameImages(r.images)
  if(images.length)frame(0)
  showCritique(r)
}
function compare(alt,original){
  alt.frameResult={images:alt.images,critique:alt.critique}
  showDraft(alt)
  const card=node('div',null,'candidate')
  card.append(node('span',t('flow.you.are.reviewing.the')),
    button(t('flow.return.to.first.scene'),()=>showDraft(original)))
  $('critique').append(card)
}
async function run(task,msg){
  if(locked)return
  locked=true
  controls()
  note('error')
  note('status',msg)
  try{await task()}
  catch(e){note('error',e.message)}
  finally{locked=false;note('status');controls()}
}
function show(n){
  if(n!==2){scene?.close();wizStage()}
  // Leaving the preview step stops a running director; its results are not applied.
  if(n!==3&&dirLive())dirCancel(t('flow.stopped.the.plan.is'))
  step=n
  pages.forEach((p,i)=>$(p).hidden=i+1!==n)
  document.body.dataset.page=n
  note('error')
  note('status')
  controls()
  aiRender()
  $(pages[n-1]).querySelector('h1').focus({preventScroll:true})
  window.scrollTo(0,0)
}
function button(text,fn,on=false){
  const b=node('button',text,on?'active':'')
  b.onclick=fn
  return b
}
// Toggle-style stage tab; aria-pressed exposes the selected comparison side.
function tab(text,fn,on){
  const b=button(text,fn,on)
  b.setAttribute('aria-pressed',String(on))
  return b
}
function picture(src,alt,cls){
  const img=node('img',null,cls)
  img.alt=alt
  img.src=src
  return img
}
function visual(child,caption,title){
  $('visual').replaceChildren(child)
  $('caption').hidden=!caption
  $('caption').replaceChildren(node('small',caption),node('strong',title))
}
function resetStage(){
  $('tabs').replaceChildren()
  $('frames').replaceChildren()
  note('loading')
}
function home(){
  show(1)
  resetStage()
  homeVisual()
  startPaint()
  if(ai.status===null)aiStatus()
}
function homeVisual(){
  if(url)visual(picture(url,t('flow.uploaded.drawing')),t('flow.source.drawing'),file.name)
  else if(file)visual(picture('/example-iso.png',t('flow.avlu.example')),t('flow.example.project'),
    t('flow.avlu.isometric'))
  else visual(picture('/example-interior.png',t('flow.living.room.and.kitchen'),'cover'),
    t('flow.example.project'),t('flow.avlu.interior'))
  $('resume').hidden=!state.saved
  $('recent').hidden=!state.outputs.length
}
// Server plans for safe layouts only: ids the report lists with a candidate. The baseline and
// the bare trace always come from the preview itself, never from this map.
function variantPlans(map,report){
  const out=Object.create(null)
  if(!map||typeof map!=='object'||!report||!Array.isArray(report.order)||!Array.isArray(report.candidates))return out
  for(const id of report.order)
    if(typeof id==='string'&&id!=='baseline'&&id!=='bare'&&Object.hasOwn(map,id)&&findCandidate(report,id)&&
      map[id]&&typeof map[id]==='object')out[id]=map[id]
  return out
}
// Same floors as the traced baseline, so floor tabs and the scene picker stay valid.
function fits(plan){
  return !!plan&&Array.isArray(plan.floors)&&plan.floors.length===base?.floors?.length&&
    plan.floors.every(f=>f&&typeof f==='object'&&Array.isArray(f.rooms)&&Array.isArray(f.walls))
}
// Step 2 overview: the layout picked in the list (display only; the server applies it on preview).
function layoutKey(){
  if(step!==2||source!=='upload'||!upload)return null
  const select=$('variant')
  if(select)return select.value
  return $('layout')&&!$('layout').checked?'bare':null
}
function shown(){
  const key=layoutKey()
  if(!key||key==='baseline')return {plan:base,label:null}
  const plan=key==='bare'?upload.barePlan:upload.variants?.[key]
  const label=variantLabel(key)||t('flow.chosen.layout')
  return fits(plan)?{plan,label}:{plan:base,label,missing:true}
}
function overview(){
  if(step===2&&!$('lookbook').hidden&&$('lookbook').classList.contains('showPlan'))planView(floor)
}
function planView(index=0,withRoute=false,before=false){
  stagePaint=()=>planView(index,withRoute,before)
  before=before&&hasBefore()
  const view=step===2?shown():null
  const plan=step===3&&!before?draft.plan:view?view.plan:base
  if(!plan.floors[index])index=0
  const level=plan.floors[index]
  floor=index
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('role','img')
  svg.setAttribute('aria-label',t('flow.floor.plan',{floor:floorName(level.name)}))
  const route=withRoute&&index===0&&draft.settings.kind==='walk'?groundRoute(plan):null
  // The chosen floor and wall finish colour the plan: live while choosing, then the preview's.
  const finish=step===2?scene?.picked().look:step===3&&!before?draft?.settings?.look:null
  const opts={width:940,height:680,bounds:importBounds(level,route),zoom:1,dx:0,dy:0,labels:true,compact:true,
    flagged:level.rooms.flatMap((r,i)=>r.kind==='other'?[i]:[]),look:planLook(finish)}
  draw(svg,level,opts)
  if(route)paintRoute(svg,route,opts.camera)
  svg.setAttribute('viewBox','0 0 940 680')
  visual(svg)
  const tabs=plan.floors.map((f,i)=>button(floorName(f.name),()=>planView(i,withRoute,before),
    i===index))
  // Explicit after/before pair so the user can switch both ways.
  if(hasBefore())tabs.push(tab(t('flow.after.chosen'),()=>planView(index,withRoute,false),!before),
    tab(t('flow.before.baseline'),()=>planView(index,withRoute,true),before))
  if(step===3&&images.length)tabs.unshift(button(t('flow.draft'),()=>frame(0)))
  $('tabs').replaceChildren(...tabs)
  const summary=[tn('flow.count.areas',level.rooms.length),tn('flow.count.walls',
    level.walls.length)]
  if(hasBefore())summary.unshift(before?t('flow.before.baseline.layout'):
    t('flow.after.chosen.layout'))
  if(view?.label)summary.unshift(view.missing?
    t('flow.showing.baseline.layout',{name:view.label}):
    t('flow.layout2',{name:view.label}))
  if(route)summary.push(tn('flow.count.stops',route.stops.length))
  $('frames').replaceChildren(node('span',summary.join(' · '),'metrics'))
}
// Swatch colours of a look for the plan drawing; plain #rrggbb only.
function planLook(look){
  const swatches=catalog?.lookSwatches||{},hex=v=>typeof v==='string'&&/^#[0-9a-fA-F]{6}$/.test(v)?v:null
  const floor=Array.isArray(swatches.floor?.[look?.floor])?swatches.floor[look.floor].map(hex).filter(Boolean):[]
  return {floor:floor.length?floor:null,walls:hex(swatches.walls?.[look?.walls])}
}
function frame(i){
  stagePaint=()=>frame(i)
  visual(picture(images[i].src,t('flow.blender.draft.frame')))
  const tabs=[button(t('flow.draft'),()=>frame(i),true),button(t('flow.view.plan'),()=>
    planView(floor,true))]
  if(hasBefore())tabs.push(tab(t('flow.before.baseline'),()=>planView(floor,true,true),false))
  if(dirShots().length)tabs.push(button(t('flow.model.rounds'),()=>dirShow(dirShots().length-1)))
  $('tabs').replaceChildren(...tabs)
  if(images.length===1){$('frames').replaceChildren();return}
  const shots=images.map(({frame:n,src},idx)=>{
    const b=button('',()=>frame(idx),i===idx)
    b.append(picture(src,''),node('span',decimalText(((n-1)/24).toFixed(1))+t('flow.sec')))
    return b
  })
  $('frames').replaceChildren(...shots)
}
function choices(key,items,label=t('flow.use.brief2')){
  $(key).replaceChildren(new Option(label,''),...Object.entries(items).map(([k,v])=>new Option(v.name??v,k)))
}
function begin(origin,plan,analysis){
  // Model runs only ever belong to one uploaded drawing and its preview token.
  if(origin!=='upload')aiDrop()
  dirDrop()
  // Returning to the same kept preview keeps the user's layout pick.
  if(analysis!==upload||origin!=='upload')ai.manual=null
  source=origin
  base=plan
  upload=analysis
  draft=null
  wiz=1
  promptChoice=null
  $('prompt').value=''
  requestLabels(analysis)
  // A model run may have finished while the plan was still being traced.
  if(origin==='upload'&&ai.job?.token&&ai.job.token===analysis?.token)aiAdopt(ai.job)
  return requestPage(true)
}

function requestLabels(analysis,keep=false){
  const kept=keep?Object.fromEntries(
    [...$('extras').querySelectorAll('input')].map(box=>[box.id,box.checked])):{}
  const floorChoice=keep?$('floor').value:''
  $('extras').replaceChildren()
  choices('floor',base.floors.map(f=>floorName(f.name)))
  $('floor').value=floorChoice
  const summary=[base.name,tn('flow.count.floors',base.floors.length),tn('flow.count.areas',
    base.floors.reduce((n,f)=>n+f.rooms.length,0))]
  if(analysis?.reused)summary.push(t('flow.approved.copy'))
  $('summary').textContent=summary.join(' · ')
  const uncertain=base.floors.filter(f=>f.approximate).map(f=>floorName(f.name))
  const notice=$('outlineNotice')
  notice.hidden=!uncertain.length
  notice.textContent=uncertain.length
    ? t('flow.the.floor.outline.was',{floors:uncertain.join(', ')})
    : ''
  function option(id,name,enabled){
    const label=node('label'),input=node('input')
    input.type='checkbox'
    input.id=id
    input.checked=kept[id]??enabled
    label.append(input,name)
    $('extras').append(label)
    if(id==='layout')input.onchange=overview
  }
  roomNames(keep)
  unreadPlan()
  const report=analysis?.direction
  // The layout dropdown (recommendation preselected, bare plan included) replaces the
  // bare-plan checkbox when agents ran. Nothing is applied before the user approves.
  directionPanel($('direction'),report||null,{pick:true,suggested:!!analysis?.suggested,
    origin:analysis?.aiOrigin,choice:ai.manual})
  if(analysis?.suggested&&!report?.candidates?.length)option('layout',
    t('flow.use.suggested.furniture.and'),true)
  for(const [key,name,arr] of [['windows',t('flow.windows'),analysis?.windowProposals],['passages',
    t('flow.passage'),analysis?.accessProposals]]){
    const n=arr?.flat().length
    if(n)option(key,t('flow.add.suggested', {n, name}),false)
  }
}
// A drawing that was probably read wrong: nothing else is offered until the user decides.
function unreadPlan(){
  const signs=source==='upload'&&!upload?.accepted?upload?.doubts||[]:[]
  $('unreadPlan').hidden=!signs.length
  $('unreadSigns').replaceChildren(...signs.map(s=>node('li',s)))
  document.body.classList.toggle('plan-unread',!!signs.length)
}
$('unreadGo').onclick=()=>{
  upload.accepted=true
  unreadPlan()
  $('wizTitle').focus({preventScroll:true})
}
$('unreadOther').onclick=()=>run(home)
// What each room is and, when the drawing shows none, where the front door stands. The answers
// go back with the drawing; the server furnishes the same reading again.
function roomNames(keep=false){
  const el=$('roomNames'),found=source==='upload'&&upload?.rooms
  const previous=keep?[...el.querySelectorAll('select')].map(box=>box.value):[]
  const opened=el.open
  el.replaceChildren()
  el.hidden=!found
  if(!found)return
  const unread=found.floors.flatMap(f=>f.rooms).filter(r=>!r.known&&r.area>=3).length,door=found.entrance
  el.open=keep?opened:!!door||!!unread&&!upload.named
  const title=[door?t('flow.choose.the.entrance.door'):null,unread&&!upload.named?
    tn('flow.count.room.names',unread):null].filter(Boolean).join(', ')
  el.append(node('summary',title||t('flow.room.names')))
  if(unread)el.append(node('p',t('flow.these.room.names.could')))
  const rows=[]
  const select=(label,options,value)=>{
    const row=node('label',label),box=node('select')
    for(const [id,text] of options)box.add(new Option(text,id))
    box.value=previous.shift()??value
    row.append(box)
    el.append(row)
    return box
  }
  const size=n=>decimalText(n)+' m²'
  for(const [i,level] of found.floors.entries()){
    if(found.floors.length>1)el.append(node('strong',floorName(level.name)))
    for(const r of level.rooms)
      rows.push([i,r.room,select(roomName(r)+' · '+size(r.area),Object.entries(found.choices),
        r.kind)])
  }
  let entry=null
  if(door){
    const rooms=found.floors[0].rooms.filter(r=>door.includes(r.room))
    el.append(node('strong',t('flow.entrance.door')))
    el.append(node('p',rooms.length?t('flow.no.entrance.was.found'):
      t('flow.no.entrance.was.found2')))
    if(rooms.length)entry=select(t('flow.room.the.door.opens'),[['',t('flow.select')],
      ...rooms.map(r=>[r.room,roomName(r)+' · '+size(r.area)])],'')
  }
  const apply=button(t('flow.confirm.rooms'),()=>run(async()=>{
    const answers={rooms:rows.map(([f,room,box])=>[f,room,box.value]),entrance:entry?.value?Number(entry.value):null}
    const {width}=upload
    const analysis=await api('preview?width='+width+'&reuse=0&token='+encodeURIComponent(upload.token)+
      '&answers='+encodeURIComponent(JSON.stringify(answers)),file)
    aiDrop()
    Object.assign(analysis,{file,width,named:true,at:Date.now(),variants:variantPlans(analysis.variants,analysis.direction)})
    await begin('upload',analysis.plan,analysis)
  },t('flow.refurnishing.rooms')))
  apply.type='button'
  el.append(apply)
}
async function requestPage(fresh=false){
  show(2)
  resetStage()
  if(fresh){
    await filmLoad()
    await scene.begin(base,!!upload,filmOn,filmOffer)
  }
  else await scene.open()
  filmPaint()
  wizGo(wiz,false)
}
// ---- Ready-made film: one choice in place of the look questions. Own choices get the same film.
async function filmLoad(){
  filmOffer=null
  filmOn=''
  houseDrop()
  if(!catalog?.film)return
  if(!ownStyles){
    filmOffer=await api('flow/film',{plan:base})
    filmPack=await api('film-pack').catch(()=>null)
    filmOn=base.film===filmOffer.style||!filmOffer.kept.length?filmOffer.style:''
    if(filmOffer.photo){  // the plan was saved with the house of a photo
      houseOn=true
      filmOffer=filmOf('',true)
    }
    if(ai.status===null)aiStatus()
    return
  }
  try{
    filmOffer=await api('flow/film',{plan:base})
    filmPack=await api('film-pack')
  }catch{filmOffer=null;return}
  // The sample plan opens with it; a plan of your own opens with the questions.
  if(source==='example'||base.film===filmOffer.style)filmOn=filmOffer.style
}
const filmMinutes=n=>n<60?tn('flow.about.minutes',Math.max(5,Math.round(n/5)*5)):
  tn('flow.about.hours',Math.round(n/30)/2)
function filmPaint(){
  const box=$('filmStyle')
  const ready=filmOffer?Object.keys(filmOffer.offers||{[filmOffer.style]:1}).filter(id=>catalog.film?.[id]):[]
  box.hidden=!ready.length
  if(!ready.length)return
  const cards=ready.map(id=>[id,catalog.film[id].label,catalog.film[id].detail,t('flow.ready')])
  const kept=filmOffer.kept||[]
  const options=ownStyles?
    [...cards,['',t('flow.choose.manually'),
      t('flow.choose.the.furniture.facade'),null]]:
    [...cards,...kept.length&&!catalog.film[base.film]?
      [['',t('flow.current.plan.look'),t('flow.keep.the.plan.as'),t('flow.saved')]]:[]]
  box.replaceChildren(...ownStyles?[]:[houseCard()],...options.map(([id,label,detail,badge])=>{
    const on=filmOn===id&&!houseOn
    const b=button('',()=>!locked&&!on&&run(async()=>{
      filmOn=id
      houseOn=false
      if(house?.stage==='reading')house.passed=true
      filmOffer=filmOf(id)
      wiz=1
      await scene.film(id,filmOffer)
      filmPaint()
      wizGo(1,false)
    }),on)
    b.type='button'
    b.setAttribute('aria-pressed',String(on))
    const head=node('strong',label)
    if(badge)head.append(node('em',badge))
    const photo=id&&catalog.previews?.includes('film-'+id)?node('img',''):null
    if(photo){
      photo.src='/catalog/preview/film-'+id+'.webp'
      photo.alt=''
      b.append(photo)
    }
    b.append(head,node('span',detail))
    return b
  }))
  // The page names what a saved plan keeps although it is not on offer here.
  const stays=!ownStyles&&kept.length&&(!filmOn||base.film===filmOn),note=$('filmKept')
  note.dataset.on=stays?'1':''
  note.textContent=stays?t('flow.this.plan.keeps.its',{choices:kept.map(k=>k.name+': '+
    k.value).join(' · ')}):''
  filmPackPaint()
}
// ---- The house of a photo: a model reads its architecture, the parts go onto this plan.
// Pressing the button sends one photo to the named account; nothing is sent before that.
const housePick=()=>[ai.provider,...Object.keys(AI)].find(p=>p in AI&&ai.status?.[p]?.connected===true)
function houseCard(){
  const box=node('div',null,'house-photo'),busy=house?.stage==='reading',offer=filmOffer.photo
  box.classList.toggle('on',houseOn)
  if(offer&&!busy){
    const b=button('',()=>!locked&&!houseOn&&run(houseUse),houseOn)
    b.type='button'
    b.setAttribute('aria-pressed',String(houseOn))
    if(house?.url){
      const photo=node('img')
      photo.src=house.url
      photo.alt=t('flow.house.photo')
      b.append(photo)
    }
    b.append(node('strong',t('flow.house.of.the.photo')))
    if(house?.result?.summary)b.append(node('span',house.result.summary))
    const parts=node('ul')
    for(const row of offer.rows){
      const li=node('li',row.detail?row.label+': '+row.detail:row.label)
      if(row.colour){
        const dot=node('i')
        dot.style.background='#'+row.colour
        li.append(dot)
      }
      parts.append(li)
    }
    box.append(b,parts)
    if(house?.result?.missing?.length)box.append(node('p',t('flow.house.missing',{
      parts:house.result.missing.join(', ')})))
    box.append(node('p',t('flow.house.fits.your.plan')))
  }else{
    if(house?.url){
      const photo=node('img')
      photo.src=house.url
      photo.alt=t('flow.house.photo')
      box.append(photo)
    }
    box.append(node('strong',t('flow.house.like')),node('p',t('flow.house.like.detail')))
  }
  if(busy){
    const stop=button(t('flow.house.stop'),houseStop)
    stop.type='button'
    const wait=node('p',t('flow.house.reading'),'wait')
    wait.setAttribute('role','status')
    box.append(wait,stop)
    return box
  }
  if(house?.message){
    const problem=node('p',house.message,'problem')
    problem.setAttribute('role','alert')
    box.append(problem)
  }
  const provider=housePick()
  if(!provider){
    box.append(node('p',t(ai.status?'flow.house.needs.a.model':'flow.checking.status')))
    return box
  }
  const input=node('input')
  input.type='file'
  input.accept='image/png,image/jpeg'
  input.hidden=true
  input.onchange=()=>{if(input.files[0])houseRead(input.files[0],provider)}
  const pick=button(t(offer?'flow.house.another':'flow.house.choose'),()=>!locked&&input.click())
  pick.type='button'
  box.append(input,pick,node('small',t('flow.house.sends',{provider:AI[provider]})))
  return box
}
function houseDrop(){
  if(house?.job&&house.stage==='reading')api('ai/house/cancel',{job:house.job}).catch(()=>{})
  for(const url of [house?.url,house?.last?.url])if(url)URL.revokeObjectURL(url)
  house=null
  houseOn=false
}
// A reading that ends without a house leaves the one before it, with its own picture.
function houseBack(message=null){
  const {job,stage,url,last}=house
  if(job&&stage==='reading')api('ai/house/cancel',{job}).catch(()=>{})
  if(last||filmOffer?.photo){
    URL.revokeObjectURL(url)
    house={stage:'done',url:null,job:null,result:null,...last,message}
  }else if(message)Object.assign(house,{stage:'error',message})
  else{
    URL.revokeObjectURL(url)
    house=null
  }
  filmPaint()
}
const houseStop=()=>houseBack()
// The answer of the model, or nothing once `wanted` says that nobody waits for it.
async function houseAsk(mine,photo,provider,wanted,whole=false){
  mine.job=(await api('ai/house?provider='+encodeURIComponent(provider)+'&consent=1'+(whole?'&plan=1':''),photo)).job
  let state
  do{
    await sleep(1000)
    if(!wanted()){
      api('ai/house/cancel',{job:mine.job}).catch(()=>{})
      return null
    }
    state=await api('ai/house/poll',{job:mine.job})
  }while(state.stage==='reading')
  if(!wanted())return null
  if(state.stage!=='done')throw Error(state.message)
  return state.result
}
// No plan at all: the model measures the front as well and the rooms behind it are made up.
function startPaint(){
  const box=$('houseStart'),busy=started?.job!==undefined&&!started.message
  box.replaceChildren()
  if(started?.url){
    const photo=node('img')
    photo.src=started.url
    photo.alt=t('flow.house.photo')
    box.append(photo)
  }
  box.append(node('strong',t('flow.house.no.plan')),node('p',t('flow.house.no.plan.detail')))
  if(busy){
    const wait=node('p',t('flow.house.measuring'),'wait'),stop=button(t('flow.house.stop'),startDrop)
    wait.setAttribute('role','status')
    stop.type='button'
    box.append(wait,stop)
    return
  }
  if(started?.message){
    const problem=node('p',started.message,'problem')
    problem.setAttribute('role','alert')
    box.append(problem)
  }
  const provider=housePick()
  if(!provider){
    box.append(node('p',t(ai.status?'flow.house.needs.a.model.here':'flow.checking.status')))
    return
  }
  const input=node('input')
  input.type='file'
  input.accept='image/png,image/jpeg'
  input.hidden=true
  input.onchange=()=>{if(input.files[0])startRead(input.files[0],provider)}
  const pick=button(t('flow.house.choose'),()=>!locked&&input.click())
  pick.type='button'
  box.append(input,pick,node('small',t('flow.house.sends',{provider:AI[provider]})))
}
function startDrop(){
  if(started?.job&&!started.message)api('ai/house/cancel',{job:started.job}).catch(()=>{})
  if(started?.url)URL.revokeObjectURL(started.url)
  started=null
  startPaint()
}
async function startRead(photo,provider){
  startDrop()
  const mine=started={url:URL.createObjectURL(photo),job:null,message:null}
  startPaint()
  try{
    const result=await houseAsk(mine,photo,provider,()=>started===mine&&step===1,true)
    while(locked&&started===mine)await sleep(200)
    if(started!==mine)return
    startDrop()
    if(result&&step===1)await run(()=>begin('json',result.plan))
  }catch(e){
    if(started!==mine)return
    mine.message=e.message
    startPaint()
  }
}
async function houseRead(photo,provider){
  const last=house?.stage==='done'?house:house?.last
  if(house&&house!==last)houseBack()
  const mine=house={stage:'reading',url:URL.createObjectURL(photo),job:null,message:null,result:null,last}
  filmPaint()
  try{
    const result=await houseAsk(mine,photo,provider,()=>house===mine)
    if(!result)return
    const found=await api('flow/film',{plan:base,photo:result.look})
    // Not into a step that is still being prepared, and not behind the preview page.
    while((locked||step!==2)&&house===mine)await sleep(200)
    if(house!==mine)return
    if(last?.url)URL.revokeObjectURL(last.url)
    Object.assign(mine,{stage:'done',result,last:null})
    filmOffer={...filmOffer,photo:found.photo}
    // A ready-made look pressed while the photo was read stays; the house waits on its card.
    if(mine.passed)filmPaint()
    else await run(houseUse)
  }catch(e){
    if(house===mine)houseBack(e.message)
  }
}
async function houseUse(){
  const at=wiz
  houseOn=true
  filmOn=filmOffer.photo.style
  filmOffer=filmOf('',true)
  await scene.film(filmOn,filmOffer)
  filmPaint()
  wizGo(wizSteps().includes(at)?at:1,false)
}
// The names of the parts come from Studio in the language of the page.
async function houseLanguage(){
  const look=filmOffer?.photo?.look
  if(!look)return
  const {photo}=await api('flow/film',{plan:base,photo:look})
  if(filmOffer?.photo?.look!==look)return
  filmOffer.photo.rows=photo.rows
  filmPaint()
}
function downloadProgress(bar,job){
  bar.max=job.total||1
  if(job.total&&job.done<job.total)bar.value=job.done
  else bar.removeAttribute('value')
}
function filmPackPaint(){
  const box=$('filmPack'),p=filmPack
  box.hidden=!p||!ownStyles&&wiz!==1
  if(!p)return
  box.classList.toggle('ready',p.ready)
  if(p.running){
    const bar=node('progress')
    bar.setAttribute('aria-label',t('flow.film.pack.download.progress'))
    downloadProgress(bar,p)
    box.replaceChildren(node('p',t('flow.downloading.pack',{done:downloadMB(p.done),
      total:downloadMB(p.total||p.bytes)})),bar)
    return
  }
  if(p.ready){box.replaceChildren(node('p',t('flow.texture.and.furniture.pack')));return}
  const b=button(t('flow.download.pack',{size:downloadMB(p.bytes)}),filmPackGet)
  b.type='button'
  box.replaceChildren(node('p',t('flow.the.texture.and.furniture')))
  if(p.error)box.append(node('p',p.error,'problem'))
  box.append(b)
}
async function filmPackGet(){
  try{
    filmPack=await api('film-pack',{start:true})
    setupLoad()
    filmPackPaint()
    while(filmPack.running){
      await sleep(downloadPoll)
      filmPack=await api('film-pack')
      filmPackPaint()
    }
  }catch(e){
    filmPack={...filmPack,running:false,error:e.message}
    filmPackPaint()
  }
}
// Setup remains available below every step; only a POST from an install button starts work.
const setupLabels=labels({blender:'flow.blender',materials:'flow.material.pack','film-pack':
  'flow.film.pack'})
function setupUpdate(data){
  const previous=setupState
  setupState=data
  // Open by itself only while Blender is missing: the material pack is optional.
  if(!previous)$('setup').open=!data.blender.ready
  if(previous&&!previous.materials.ready&&data.materials.ready){
    api('state').then(({textures})=>{$('pack').hidden=textures.complete}).catch(()=>{})
  }
}
function setupPaint(){
  $('setup').hidden=false
  const data=setupState
  const ready=data?.blender.ready&&data.materials.ready
  $('setupSummary').textContent=ready?t('flow.setup.blender.and.material'):
    data?.active?t('flow.setup.downloading'):
    data?(data.blender.ready?t('flow.setup.blender.ready'):t('flow.setup.blender.missing')):
      t('flow.setup')
  const bar=$('setupProgress')
  bar.hidden=true
  $('setupRefresh').hidden=!setupError
  if(!data){
    note('setupMessage',setupError)
    return
  }
  const {blender,materials,active}=data
  note('setupBlender',blender.ready?t('flow.installed',{version:blender.version||
    t('flow.version.unavailable')}):
    blender.bytes?t('flow.blender.was.not.found'):t('flow.install.blender.from.blender'))
  note('setupPath',blender.path)
  note('setupMaterials',materials.ready?t('flow.installed2'):t('flow.missing'))
  const buttons=[
    ['installBlender',blender.ready||!blender.bytes,
      blender.bytes?t('flow.download.blender',{size:downloadMB(blender.bytes)}):''],
    ['installMaterials',materials.ready,t('flow.download.pack',{size:downloadMB(materials.bytes)})]
  ]
  for(const [id,hidden,label] of buttons){
    const b=$(id)
    if(hidden&&document.activeElement===b)$('setupSummary').focus()
    b.hidden=hidden
    b.setAttribute('aria-disabled',String(!!active||setupStarting))
    b.textContent=label
  }
  if(!blender.ready&&blender.disk){
    const disk=format(blender.disk/1e9)
    note('setupBlender',t('flow.blender.was.not.found2',{disk}))
  }
  let message=setupError
  if(!message&&active){
    const job=data[active]
    message=active==='film-pack'?t('flow.downloading.film.pack'):
      t(job.total&&job.done>=job.total?'flow.installing':'flow.downloading',{package:setupLabels[
        active]})
    if(job){
      bar.hidden=false
      downloadProgress(bar,job)
    }
  }
  if(!message){
    message=[blender,materials].map((job,i)=>job.error||
      (job.success?t('flow.installed3',{package:i?t('flow.material.pack'):t('flow.blender')}):
        '')).filter(Boolean).join(' ')
  }
  note('setupMessage',message)
  if(state.blender!==blender.ready){
    state.blender=blender.ready
    $('engine').textContent=state.blender?t('flow.blender.ready'):t('flow.blender.unavailable')
    $('engine').classList.toggle('online',state.blender)
    if(state.blender)$('setupNeeded').hidden=true
    controls()
  }
}
function setupPoll(){
  if(setupPolling||!setupState?.active)return
  setupPolling=true
  void (async()=>{
    try{
      while(setupState.active){
        await sleep(downloadPoll)
        setupUpdate(await api('setup'))
        setupPaint()
      }
    }catch{
      setupError=()=>t('flow.could.not.check.setup')
      setupPaint()
    }finally{setupPolling=false}
  })()
}
async function setupLoad(){
  try{
    setupUpdate(await api('setup'))
    setupError=''
    setupPoll()
  }catch{
    setupError=()=>t('flow.could.not.check.setup')
  }
  setupPaint()
}
async function setupGet(name){
  if(setupStarting||setupState.active)return
  setupStarting=true
  setupError=''
  setupPaint()
  try{
    setupUpdate(await api('setup',{package:name,token:setupState.token}))
    setupPoll()
  }catch(e){
    setupError=()=>e.status?e.message:t('flow.could.not.reach.studio')
  }finally{
    setupStarting=false
    setupPaint()
  }
}
$('installBlender').onclick=()=>setupGet('blender')
$('installMaterials').onclick=()=>setupGet('materials')
$('setupRefresh').onclick=setupLoad
$('setupNeeded').querySelector('a').onclick=()=>$('setup').open=true
// Time and quality line of the last question.
function filmTimePaint(quality,kind){
  const time=kind==='edit'&&filmOffer?.time?.[quality],el=$('filmTime')
  el.hidden=!time
  if(!time)return
  el.textContent=(quality==='final'?t('flow.high.final.output.1080p'):
    t('flow.draft.quick.preview.540p'))+
    t('flow.estimated.time',{time:filmMinutes(time.minutes)})+(time.measured?
      t('flow.measured.on.this.computer'):t('flow.based.on.an.rtx'))
}
const filmTimes=()=>(filmOn?filmOffer:filmOffer?.own||filmOffer)?.time
const timeBasis=labels({here:'flow.based.on.the.last',
  scaled:'flow.based.on.a.film',
  card:'flow.based.on.measurements.from'})
const sizeUse=labels({'360p':'flow.for.a.quick.look','720p':'flow.for.sharing.on.phones','1080p':
  'flow.for.presentations.and.video','4k':'flow.the.most.detailed.option'})
// The four sizes with the time each takes, all in view before anything starts.
function sizesPaint(quality,kind){
  const box=$('filmSizes'),times=filmTimes()
  box.hidden=ownStyles||kind!=='edit'
  $('qualityRow').hidden=!box.hidden
  if(box.hidden)return
  box.replaceChildren(node('span',t('flow.film.size'),'look-label'),...Object.entries(sizes).map(([
    id,label])=>{
    const on=quality===id,time=times?.[id]
    const b=button('',()=>!locked&&!on&&scene.size(id),on)
    b.type='button'
    b.disabled=locked
    b.dataset.size=id
    b.setAttribute('aria-pressed',String(on))
    b.append(node('strong',label),node('span',time?filmMinutes(time.minutes):
      t('flow.time.unknown')))
    return b
  }))
  const time=times?.[quality],el=$('filmTime')
  el.hidden=!time
  if(time)el.textContent=(sizeUse[quality]||
    '')+t('flow.estimated.time2',{time:filmMinutes(time.minutes),basis:timeBasis[time.basis]})
}
// Questions without catalogue entries (an older Studio) are skipped.
function wizSteps(){
  if(!ownStyles)return [1,8,7]
  const look=catalog?.look||{}
  // The ready-made film answers the look questions itself.
  if(filmOn)return [1,7]
  return [1,2,3,4,5,6,7].filter(n=>n===3?!!(look.floor||look.walls):n===4?!!look.facade:n===6?!!look.light:true)
}
function wizGo(n,focus=true){
  const steps=wizSteps()
  if(!steps.includes(n))n=steps.find(k=>k>n)??steps.at(-1)
  wiz=n
  const at=steps.indexOf(n),last=at===steps.length-1
  for(const el of document.querySelectorAll('.wiz-step'))el.hidden=Number(el.dataset.wiz)!==n
  const box=$('wizard'),current=box.querySelector(`.wiz-step[data-wiz="${n}"]`)
  box.dataset.at=n
  $('wizCount').textContent=(at+1)+' / '+steps.length
  $('wizName').textContent=current.dataset.title
  const bar=$('wizBar')
  bar.replaceChildren(...steps.map((k,i)=>node('li',null,i<at?'done':i===at?'now':'')))
  bar.style.gridTemplateColumns=`repeat(${steps.length},1fr)`
  $('wizBack').hidden=at===0
  $('wizNext').hidden=last
  $('preview').hidden=!last
  $('request').querySelector('[data-back="1"]').hidden=at!==0
  // The ready-made film answers the shot, look and garden questions: flow.css hides their controls.
  document.body.classList.toggle('film-on',!!filmOn||!ownStyles)
  $('filmStyle').hidden=at!==0||!filmOffer
  $('filmKept').hidden=at!==0||!$('filmKept').dataset.on
  filmPackPaint()
  scene.view(wizTabs[n])
  wizPreload(n)
  if(last)wizPaint()
  if(focus){
    $('wizTitle').focus({preventScroll:true})
    if(box.getBoundingClientRect().top<0)box.scrollIntoView({block:'start'})
  }
}
function wizMove(by){
  const steps=wizSteps(),at=steps.indexOf(wiz)
  const next=steps[Math.max(0,Math.min(steps.length-1,at+by))]
  if(!locked&&next!==wiz)wizGo(next)
}
$('wizNext').onclick=()=>wizMove(1)
$('wizBack').onclick=()=>wizMove(-1)
// Sample photo for the current question and answer, or null (no photo for it in this Studio).
function wizSample(){
  const kind=wizPhotos[wiz]
  if(step!==2||!kind||!scene)return null
  const {matched,look,garden,active,packName}=scene.picked()
  if(!matched)return null
  const has=n=>Array.isArray(catalog.previews)&&catalog.previews.includes(n)
  const file=n=>has(n)?'/catalog/preview/'+n+'.webp':null
  const room=t('flow.example.room.avlu')
  // A garden laid out for the house has no sample photo: the plan stays in view.
  if(kind==='garden')return filmOn&&!garden.planned?{src:file('env-ege-avlu'+(garden.pool?'-pool':
    '')),small:t('flow.example.house.avlu'),
    name:garden.pool?t('flow.with.pool'):t('flow.without.pool')}:null
  if(kind==='room')return {src:file(`room-${look.floor||'base'}-${look.walls||'base'}`),small:room,
    name:[look.floor?t('flow.flooring',{name:lookLabel('floor',
      look.floor)}):t('flow.current.flooring'),
      look.walls?t('flow.wall.finish',{name:lookLabel('walls',
        look.walls)}):t('flow.current.walls')].join(' · ')}
  if(kind==='light')return {src:file(look.light?'light-'+look.light:'room-base-base'),small:room,
    name:look.light?lookLabel('light',look.light):t('flow.current.light')}
  if(kind==='facade')return {src:file('facade-'+(look.facade||'base')),small:
    t('flow.example.house.avlu'),
    name:look.facade?lookLabel('facade',look.facade):t('flow.current.facade')}
  // No pack: the furniture style's own card, rendered with the same camera as the packs.
  const style=catalog.furnishing[matched.furnishing]
  return active?{src:file('pack-'+active),small:room,name:packName(active)}:
    {src:style?'/catalog/model-'+matched.furnishing+'.webp':null,small:room,name:style?
      t('flow.style',{name:style.name}):''}
}
// The stage while choosing: the sample photo above the plan, the plan in the chosen finish.
function wizStage(){
  const plan=step===2&&!$('lookbook').hidden&&$('lookbook').classList.contains('showPlan')
  const s=plan?wizSample():null,on=!!s?.src
  $('stageSample').hidden=!on
  $('stage').classList.toggle('with-sample',on)
  if(on){
    if($('sampleImg').getAttribute('src')!==s.src)$('sampleImg').src=s.src
    $('sampleImg').alt=s.small+' · '+s.name
    $('sampleSmall').textContent=s.small
    $('sampleName').textContent=s.name
  }
  if(plan)planView(floor)
}
// Every answer's photo of a question is fetched on arrival, so a click swaps it at once.
function wizPreload(n){
  // Çevre: every garden with the facade just confirmed.
  if(n===5&&Array.isArray(catalog.previews)){
    const facade='env-'+(scene.picked().look.facade||'base')+'-'
    for(const name of catalog.previews)if(name.startsWith(facade))new Image().src='/catalog/preview/'+name+'.webp'
    return
  }
  const kind=wizPhotos[n]
  if(!kind||!Array.isArray(catalog.previews))return
  for(const name of catalog.previews)if(name.startsWith(kind==='light'?'light-':kind+'-')||kind==='light'&&name==='room-base-base')
    new Image().src='/catalog/preview/'+name+'.webp'
}
function wizChanged(){
  const kind=scene?.picked().matched?.kind
  document.body.classList.toggle('edit-on',!ownStyles&&kind==='edit')
  // A set for whole rooms furnishes them again; the walls and openings of the plan stay.
  $('layoutNote').hidden=ownStyles||kind!=='edit'||!filmOn||filmOffer.choices.pack===filmOffer.usual||base.film===filmOn&&base.pack===filmOffer.usual
  wizPaint()
  wizStage()
}
// The six answers on the last screen; each line goes back to its question.
function wizPaint(){
  if(!scene||step!==2||wiz!==wizSteps().at(-1))return
  const {matched,look,garden,pool,active,packName,auto}=scene.picked()
  if(!matched)return
  if(ownStyles)filmTimePaint(matched.quality,matched.kind)
  else{
    $('filmTime').hidden=true
    sizesPaint(matched.quality,matched.kind)
  }
  const variant=$('variant'),layout=$('layout'),floorPick=$('floor').value
  let place=variant?variant.selectedOptions[0]?.textContent||t('flow.suggested.layout'):
    layout?(layout.checked?t('flow.furniture.and.route.proposal'):
      t('flow.empty.plan.unfurnished2')):t('flow.layout.from.the.plan')
  if(!$('layoutNote').hidden)place=t('flow.stone.house.set')
  if(floorPick!==''&&base.floors[floorPick])place+=' · '+floorName(base.floors[floorPick].name)
  const style=catalog.furnishing[matched.furnishing]?.name
  const finish=[look.floor?t('flow.flooring',{name:lookLabel('floor',look.floor)}):null,look.walls?
    t('flow.wall.finish',{name:lookLabel('walls',look.walls)}):null]
  const rows=[
    [1,t('flow.layout'),place],
    [2,t('flow.furniture'),active?packName(active):style?t('flow.style',{name:style}):auto],
    [3,t('flow.texture'),finish.filter(Boolean).join(' · ')||auto],
    [4,t('flow.facade'),lookLabel('facade',look.facade)||auto],
    [5,t('flow.surroundings'),matched.gardenActive?catalog.environment[matched.environment]?.name:
      t('flow.none.selected')],
    [5,t('flow.pool'),pool?t('flow.add.a.pool'):t('flow.no.pool')],
    [6,t('flow.light'),lookLabel('light',look.light)||auto],
  ].filter(([n])=>wizSteps().includes(n))
  if(filmOn)rows.unshift([1,t('flow.film'),houseOn?t('flow.house.of.the.photo'):catalog.film[filmOn].label])
  else if(!ownStyles)rows.unshift([1,t('flow.film'),t('flow.current.plan.look')])
  if(!ownStyles)rows.push([8,t('flow.garden'),garden.text])
  $('wizSummary').replaceChildren(...rows.map(([n,name,value])=>{
    const li=node('li'),b=button('',()=>wizGo(n))
    b.type='button'
    b.disabled=locked
    b.setAttribute('aria-label',t('flow.change.choice',{name,value}))
    const change=node('span',t('flow.change.label'),'change-label')
    change.setAttribute('aria-hidden','true')
    b.append(node('em',name),node('strong',value),change)
    li.append(b)
    return li
  }))
}
function paintPickedFile(){
  if(!file)return
  $('format').textContent=t('flow.choose.another.file')
  const lines=[]
  if(fileStraightened)lines.push(straightenedLabel())
  if(matchingWidth!=null)lines.push(t('flow.an.approved.plan.was'))
  if(matchedAgentNotice)lines.push(t('flow.agents.skip.approved.copies').trimStart())
  note('match',lines.join(' '))
}
function choose(f){
  run(async()=>{
    if(!f||!/\.(jpe?g|png|json)$/i.test(f.name))throw Error(t('flow.choose.a.jpg.png'))
    const json=/\.json$/i.test(f.name)
    if(!f.size||f.size>(json?2900000:24*1024*1024))throw Error(t('flow.images.can.be.up'))
    let fixed=false
    // A new file always stops the previous run; its late results are ignored.
    aiDrop()
    ai.checked=null
    // Consent given before choosing covers this new drawing: one automatic start, no more.
    ai.pending=!json&&ai.provider in AI&&ai.consent?{file:f,provider:ai.provider}:null
    if(!json){
      const better=straightened(await api('straight',f),f)
      if(better!==f){
        if(ai.pending)ai.pending.file=better
        f=better
        fixed=true
      }
    }
    if(url)URL.revokeObjectURL(url)
    file=f
    matchingWidth=null
    matchedAgentNotice=false
    fileStraightened=fixed
    url=json?null:URL.createObjectURL(f)
    $('scale').hidden=json
    $('next').hidden=false
    $('drop').classList.add('selected')
    $('filename').textContent=f.name
    $('width').value=''
    paintPickedFile()
    home()
    if(!json){
      const current=f
      const hit=await api('match',file)
      if(file!==current)return
      ai.checked=file
      if(hit.found){
        matchingWidth=hit.width
        $('width').value=typed(hit.width)
        // Approved records are reused as they are; models start only if the width changes.
        matchedAgentNotice=!!ai.pending
        paintPickedFile()
      }else aiAuto()
      aiRender()
    }
  })
}
$('drop').onclick=()=>$('file').click()
$('file').onchange=e=>{choose(e.target.files[0]);e.target.value=''}
for(const event of ['dragover','drop'])document.addEventListener(event,e=>e.preventDefault())
$('drop').ondragover=()=>$('drop').classList.add('drag')
$('drop').ondragleave=()=>$('drop').classList.remove('drag')
$('drop').ondrop=e=>{$('drop').ondragleave();choose(e.dataTransfer.files[0])}
$('next').onclick=()=>run(async()=>{
  if(!url){
    let plan
    try{plan=JSON.parse((await file.text()).replace(/^\uFEFF/,''))}
    catch{throw Error(t('flow.choose.a.valid.planfilm'))}
    const checked=await api('flow/preview',{source:'json',plan,
      prompt:t('flow.isometric.image',{},'tr')})
    await begin('json',checked.plan)
  }else{
    const width=decimal($('width').value)
    if(!(width>=1&&width<=100))throw Error(t('flow.enter.a.total.width'))
    const reused=width===matchingWidth
    // Same drawing and width as the preview an agent is bound to: keep it, nothing is re-sent.
    if(source==='upload'&&upload?.file===file&&upload.width===width&&Date.now()-upload.at<UPLOAD_KEEP&&
      ai.job?.token&&ai.job.token===upload.token){
      await begin('upload',upload.plan,upload)
      return
    }
    aiPrepare(reused)
    const analysis=await api('preview?width='+width+'&reuse='+(reused?1:0),file)
    Object.assign(analysis,{file,width,at:Date.now(),variants:variantPlans(analysis.variants,analysis.direction)})
    await aiBind(analysis)
    await begin('upload',analysis.plan,analysis)
  }
},t('flow.reading.drawing.and.finding'))
$('sample').onclick=()=>run(async()=>begin('example',await api('example')))
$('resume').onclick=()=>run(()=>begin('current',state.plan))
$('again').onclick=$('resume').onclick
$('prompt').addEventListener('input',()=>{promptChoice=null})
for(const [i,b] of [...$('suggestions').children].entries()){
  b.onclick=()=>{
    promptChoice=prompts[i]
    $('prompt').value=t(promptChoice)
    scene.refresh()
    $('prompt').focus()
  }
}
for(const b of document.querySelectorAll('[data-step],[data-back]')){
  b.onclick=()=>run(Number(b.dataset.step||b.dataset.back)===1?home:requestPage)
}

// "Kademeli inşa · Köşe kamerası" from an opening value ("classic", "staged" or {build,camera}).
function openingText(v){
  const cat=catalog.opening
  if(!cat||!cat.builds||v==null)return null
  const build=typeof v==='string'?v:v&&typeof v==='object'?(v.build??'staged'):null
  const name=cat.builds[build]?.label
  if(typeof name!=='string')return null
  const camera=typeof v==='object'&&typeof v.camera==='string'?v.camera:'auto'
  const lens=camera!=='auto'?cat.cameras?.[camera]?.label:null
  return build==='staged'&&typeof lens==='string'?t('flow.camera',{opening:name,camera:lens}):name
}
const lookLabel=(key,id)=>{const v=catalog.look?.[key]?.[id];return typeof v==='string'?v:typeof v?.label==='string'?v.label:null}
function review(enter=true){
  const s=draft.settings
  if(enter){
    show(3)
    resetStage()
    images=[]
    planView(s.floor,true)
  }
  $('description').textContent=$('prompt').value?t('flow.original.brief',{brief:$('prompt').value}):
    s.film&&s.look?.parts?t('flow.house.of.the.photo'):catalog.film?.[s.film]?.label??kinds[s.kind]
  $('styles').replaceChildren()
  for(const key of ['furnishing','environment']){
    if(s.film||key==='environment'&&!s.gardenActive)continue
    const el=node('div'),label=node('span')
    label.append(node('em',key==='furnishing'?t('flow.furniture'):t('flow.surroundings')),catalog[
      key][s[key]].name)
    el.append(picture(`/catalog/${key==='furnishing'?'model':key}-${s[key]}.webp`,''),label)
    $('styles').append(el)
  }
  $('specs').replaceChildren()
  function line(name,value){$('specs').append(node('dt',name),node('dd',value))}
  line(t('flow.shot'),kinds[s.kind])
  line(sizes[s.quality]?t('flow.size'):t('flow.quality'),(sizes[s.quality]||qualities[
    s.quality])+(s.width?' · '+s.width+' px':''))
  if(!['walk','edit','explore','showcase','tour','exterior'].includes(s.kind))
    line(t('flow.location'),[floorName(base.floors[s.floor].name),
      roomName(draft.plan.floors[s.floor].rooms.find(r=>r.name===s.room)??{
        name:s.room})].filter(Boolean).join(' · '))
  if(s.kind==='walk'){
    const stops=groundRoute(draft.plan)?.stops||[]
    if(stops.length)line(t('flow.stops2'),stops.map(p=>p.label).join(' → '))
  }
  const pack=typeof s.pack==='string'?catalog.pack?.[s.pack]?.label:null
  if(typeof pack==='string')line(t('flow.furniture.set'),catalog.pack[s.pack].downloaded===false?
    t('flow.using.built.in.furniture',{pack}):pack)
  const facade=s.film&&s.look?.parts?t('flow.house.of.the.photo'):lookLabel('facade',s.look?.facade)
  if(facade)line(t('flow.facade2'),facade)
  // The pool is built only in films that show the garden; say so either way.
  if(['walk','edit','explore','showcase','tour','exterior'].includes(s.kind))
    line(t('flow.pool'),s.garden?.planned?s.pool?t('flow.yes'):t('flow.no'):s.pool?
      t('flow.yes.next.to.the'):t('flow.no'))
  if(s.garden?.planned)line(t('flow.garden'),s.garden.off.length?
    t('flow.off',{items:s.garden.off.join(', ')}):t('flow.all.included'))
  const opening=openingText(s.opening)
  if(opening)line(t('flow.opening'),opening)
  if(s.film&&catalog.film?.[s.film])line(t('flow.preset'),s.look?.parts?t('flow.house.of.the.photo'):catalog.film[s.film].label)
  if(s.kind==='edit'&&s.time)line(t('flow.music.and.text'),t('flow.yes'))
  if(s.time?.[s.quality])line(t('flow.estimated.time3'),filmMinutes(s.time[s.quality].minutes))
  if(s.frames)line(t('flow.duration'),
    format(s.frames/24,{maximumFractionDigits:1})+t('flow.sec')+' · MP4')
  if(draft.direction)line(t('flow.layout'),variantName(draft.direction))
  directionPanel($('reviewDirection'),draft.direction||null,{gated:true,origin:source==='upload'?upload?.aiOrigin:null})
  const gated=new Set(draft.direction?.reasons||[])
  let issues=draft.warnings.filter(w=>!gated.has(w))
  if(draft.candidate)issues.unshift(t('flow.this.is.the.second'))
  const unknown=draft.plan.floors.flatMap(f=>f.rooms.filter(r=>r.kind==='other')).length
  if(unknown)issues.push(tn('flow.count.unidentified.areas',unknown))
  issues=unique(issues)
  const notes=lines=>{const d=node('div');d.append(...lines.map(msg=>node('p',msg,'warning')));return d}
  $('notices').replaceChildren(...issues.slice(0,VISIBLE).map(msg=>node('p',msg,'warning')))
  if(issues.length>VISIBLE)$('notices').append(more(issues.slice(VISIBLE),n=>
    tn('flow.count.more.warnings',n),notes))
  if(draft.issue)$('notices').append(node('p',draft.issue+t('flow.change.the.selection.or'),
    'problem'))
  $('setupNeeded').hidden=state.blender
  $('impact').textContent=draft.replaces?t('flow.approving.replaces.the.active'):
    t('flow.approving.saves.this.plan')
  $('finish').textContent=['iso','interior','top'].includes(s.kind)?t('flow.create.image'):
    t('flow.create.film')+(s.time?.[s.quality]?' · '+filmMinutes(s.time[s.quality].minutes):'')
  if(enter)showCritique(null)
}
$('ack').onchange=controls
$('preview').onclick=()=>!aiHolds()&&run(async()=>{
  const prompt=briefText().trim()
  const options=await scene.prepare()
  if(!prompt&&!Object.keys(options).filter(k=>!['look','opening','pack','pool','film','garden','without'].includes(k)).length)options.kind=$('kind').value
  const variant=source==='upload'?$('variant')?.value:undefined
  dirDrop()
  // With a ready model the preview is directed by it; the local path stays the default.
  const directed=dirAvailable()
  draft=await api('flow/preview',{source,prompt,options,plan:source==='json'?base:undefined,token:upload?.token,
    bare:variant?variant==='bare':!!($('layout')&&!$('layout').checked),
    variant:variant&&variant!=='bare'?variant:undefined,
    windows:$('windows')?.checked,passages:$('passages')?.checked})
  review()
  if(directed&&!draft.issue){
    if(await dirStart(draft))return
    $('notices').append(node('p',t('flow.this.version.of.studio'),'hint'))
  }
  await sample(draft)
},t('flow.checking.your.brief.and'))
// Sampled Blender frames and the local frame check for one preview ticket.
let sampling=false
async function sample(current){
  if(!state.blender||current.issue)return
  sampling=true
  note('loading',t('flow.blender.is.preparing.draft'))
  try{
    const res=await api('flow/frames',{ticket:current.ticket})
    current.frameResult=res
    images=frameImages(res.images)
    if(images.length)frame(0)
    showCritique(res)
  }catch(e){
    $('notices').append(node('p',e.message+t('flow.only.the.plan.is'),'problem'))
    showCritique({critique:{status:'unavailable',review:true,score:null,issues:[
      t('flow.could.not.produce.draft')],
      detail:t('flow.the.visual.check.could')}})
  }finally{
    sampling=false
    note('loading')
  }
}

function artifacts(){
  const all=[]
  for(const row of state.outputs){
    for(const key of ['url','movie','assembly','walk','edit','showcase','explore','exterior','tour']){
      if(!mediaURL(row[key]))continue
      const kind=key==='url'?row.view:key==='movie'?(row.view==='iso'?'orbit':'clip'):key
      all.push({row,kind,url:row[key],film:key!=='url'})
    }
  }
  return all
}
// Output links (as a list) only for an address mediaURL() accepts; otherwise none.
function download(text,url,main=false){
  url=mediaURL(url)
  if(!url)return []
  const a=node('a',text,main?'primary':'link')
  a.href=url
  a.download=url.split('/').pop()
  return [a]
}
function output(item){
  resultItem=item
  const {row,kind,url,film}=item
  resetStage()
  if(film){
    const video=node('video')
    video.src=url
    video.controls=true
    video.playsInline=true
    video.preload='metadata'
    visual(video)
  }else visual(picture(url,t('flow.generated.image')))
  $('resultTitle').textContent=film?t('flow.your.film.is.ready'):t('flow.your.image.is.ready')
  note('info',[state.plan.name,kinds[kind],film&&sizes[row[kind+'Quality']]].filter(Boolean).join(' · '))
  const all=artifacts()
  const files=$('downloads')
  files.replaceChildren()
  if(all.length>1){
    const select=node('select')
    select.setAttribute('aria-label',t('flow.other.outputs'))
    all.forEach((o,i)=>select.add(new Option(kinds[o.kind]+' · '+state.plan.floors[o.row.floor].name,i,false,o.url===url)))
    select.onchange=()=>output(all[select.value])
    files.append(select)
  }
  files.append(...download(film?t('flow.download.film.mp4'):t('flow.download.image.png'),url,true))
  if(kind==='edit'&&state.plan.site?.around?.source==='osm')files.append(node('small',t('design.osm.credit')))
  if(!film)files.append(...download(t('flow.blender.file.blend'),row.blend),
    ...download(t('flow.3d.model.glb'),row.glb))
  if(film&&['clip','orbit'].includes(kind))files.append(...download(t('flow.blender.file.blend'),
    row.motionBlend))
  if(kind==='assembly')files.append(...download(t('flow.blender.file.blend'),row.assemblyBlend))
  if(film&&row[kind+'Blend'])files.append(...download(t('flow.blender.scene.blend'),row[
    kind+'Blend']))
}
const storageKey='planfilm-flow'
async function monitor(){
  show(4)
  resetStage()
  $('downloads').replaceChildren()
  $('resultTitle').textContent=t('flow.preparing.output')
  if(!images.length){
    base=state.plan
    planView()
  }else visual(picture(images[0].src,t('flow.draft')))
  let count=0
  while(state.busy){
    const agent=state.agents.find(a=>a.status==='running')
    const progress=state.progress
    note('loading',progress?t('flow.frame.progress',{frame:progress.frame,total:progress.total}):
      agent?.id==='output'?t('flow.checking.output'):agent?.detail||t('flow.working.locally'))
    note('info',t('flow.blender.is.running.on'))
    await new Promise(resolve=>setTimeout(resolve,1500))
    try{state=await api('state');count=0}
    catch(e){
      if(++count>=4){
        note('loading')
        $('resultTitle').textContent=t('flow.connection.lost')
        note('info',t('flow.check.the.server.and'))
        return
      }
    }
  }
  note('loading')
  const job=active
  active=null
  sessionStorage.removeItem(storageKey)
  let reason=state.error
  if(job&&job.revision!==state.revision)reason=t('flow.the.plan.changed.in')
  const item=artifacts().find(o=>!job||(o.kind===job.kind&&o.row.floor===job.floor&&o.url!==job.previous))
  if(reason||!item){
    $('resultTitle').textContent=t('flow.production.could.not.finish')
    note('info',reason||t('flow.no.new.output.was'))
    return
  }
  output(item)
}
function finish(edit){
  run(async()=>{
    const s=draft.settings
    state=await api('flow/finish?ticket='+draft.ticket+'&edit='+(edit?1:0),source==='upload'?file:{})
    if(edit){location.assign('/editor');return}
    const previous=artifacts().find(o=>o.kind===s.kind&&o.row.floor===s.floor)?.url
    active={revision:state.revision,kind:s.kind,floor:s.floor,previous}
    sessionStorage.setItem(storageKey,JSON.stringify(active))
    await monitor()
  },edit?t('flow.saving.plan'):t('flow.starting.production'))
}
$('finish').onclick=()=>finish(false)
$('edit').onclick=()=>finish(true)
$('recent').onclick=()=>{show(4);output(artifacts()[0])}

// ---- Optional agents. Local stays the default; nothing leaves this computer without an
// explicit provider choice and consent in this tab. Preview, gate and render approval are unchanged.
// Opus and Fable are both served through Claude Code.
const aiName=p=>p==='codex'?t('flow.codex'):t('flow.claude.code')
const aiPreview=r=>!!pngData(r.preview)
function aiReady(){
  const s=ai.status?.[ai.provider]
  return ai.provider in AI&&ai.consent&&s?.installed===true&&s?.connected===true
}
function aiSave(){
  try{sessionStorage.setItem(aiKey,JSON.stringify({provider:ai.provider,consent:ai.consent}))}catch{}
}
function aiRestore(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(aiKey)||'null')
    if(saved&&Object.hasOwn(AI,saved.provider)){ai.provider=saved.provider;ai.consent=saved.consent===true}
  }catch{}
}
// Best effort: the server also expires abandoned jobs.
function aiForget(job){
  if(job?.id)api('ai/cancel',{job:job.id}).catch(()=>{})
}
function aiStop(job,stage,message){
  job.stage=stage
  job.notice=null
  job.message=message
  job.retrying=false
  aiRender()
  controls()
}
// Explicit stop, or a stop with a reason. Local proposals stay; nothing restarts by itself.
function aiCancel(message=t('flow.stopped.continuing.with.local')){
  const job=ai.job
  if(!job||aiDone(job.stage))return
  aiStop(job,'cancelled',message)
  aiForget(job)
}
// Forget the run entirely: new file, sample, JSON or saved plan.
function aiDrop(){
  const job=ai.job
  ai.job=null
  ai.pending=null
  ai.manual=null
  if(job&&!aiDone(job.stage)){job.stage='cancelled';aiForget(job)}
  aiRender()
  controls()
}
// The current upload preview an agent may bind to; never an approved record.
function aiBindable(){
  return step===2&&source==='upload'&&!!upload?.token&&!upload.reused&&upload.file===file
}
function aiStart(){
  if(!url||!file||!aiReady()||aiLive())return null
  ai.pending=null
  const job={id:null,provider:ai.provider,file,bound:false,token:null,stage:'architecture',reached:0,
    seen:new Set(['architecture']),message:t('flow.resampling.the.drawing.and'),failures:0,
    retrying:false,result:null,direction:null,variants:{},applied:false,kept:null}
  ai.job=job
  job.started=api('ai/start?provider='+encodeURIComponent(job.provider)+'&consent=1',file).then(res=>{
    if(typeof res?.job!=='string'||!res.job)throw Error(t('flow.could.not.start.the'))
    job.id=res.job
    if(ai.job!==job||aiDone(job.stage)){aiForget(job);return}
    aiPoll(job)
  }).catch(e=>{
    if(ai.job===job&&!aiDone(job.stage))aiStop(job,'error',
      e.message+t('flow.you.can.continue.with'))
  })
  aiRender()
  controls()
  return job
}
// The single automatic start a file selection earns: same provider and consent it was chosen under.
// next: Devam with a width other than the approved record's.
function aiAuto(next=false){
  const p=ai.pending
  if(!p||p.file!==file||p.provider!==ai.provider||ai.checked!==file||!aiReady()||aiLive())return
  if(step===1){if(matchingWidth==null||next)aiStart()}
  else if(aiBindable()&&aiStart())aiBind(upload)
}
// Before a new upload preview: an unbound run for this file binds to it; a run bound to an
// older preview cannot follow, so it stops and says so. Nothing restarts without a button.
function aiPrepare(reused){
  if(ai.job?.bound&&aiLive())
    aiCancel(t('flow.reading.the.plan.again'))
  if(!reused)aiAuto(true)
}
async function aiBind(analysis){
  const job=ai.job
  if(!job||job.file!==file||job.bound||aiDone(job.stage))return
  if(analysis.reused){aiCancel(t('flow.an.approved.copy.was'));return}
  await job.started
  if(ai.job!==job||aiDone(job.stage)||!job.id)return
  try{
    await api('ai/bind',{job:job.id,token:analysis.token})
    if(ai.job!==job||aiDone(job.stage))return
    job.bound=true
    job.token=analysis.token
  }catch(e){
    if(ai.job===job&&!aiDone(job.stage)){aiStop(job,'error',
      e.message+t('flow.continuing.with.local.suggestions'));aiForget(job)}
  }
  aiRender()
  controls()
}
async function aiPoll(job){
  while(ai.job===job&&!aiDone(job.stage)){
    await sleep(1200)
    if(ai.job!==job||aiDone(job.stage))return
    let res
    try{res=await api('ai/poll',{job:job.id})}
    catch(e){
      if(ai.job!==job||aiDone(job.stage))return
      if(++job.failures<4){job.retrying=true;aiRender();continue}
      aiStop(job,'error',(e instanceof TypeError?t('flow.could.not.reach.the'):
        e.message)+t('flow.local.suggestions.remain.active'))
      aiForget(job)
      return
    }
    if(ai.job!==job||aiDone(job.stage))return
    job.failures=0
    job.retrying=false
    aiUpdate(job,res)
  }
}
function aiUpdate(job,res){
  const stage=res?.stage
  if(!aiDone(stage)&&!aiOrder.includes(stage)||res.provider!=null&&res.provider!==job.provider){
    aiStop(job,'error',t('flow.could.not.read.the'))
    aiForget(job)
    return
  }
  job.notice=res
  if(aiOrder.includes(stage)){
    job.reached=Math.max(job.reached,aiOrder.indexOf(stage))
    job.seen.add(stage)
  }
  if(stage==='done'){
    job.reached=aiOrder.length
    job.result=res.result&&typeof res.result==='object'?res.result:{}
    const d=res.direction
    if(d&&typeof d==='object'&&Array.isArray(d.candidates)&&Array.isArray(d.order)){
      job.direction=d
      job.variants=variantPlans(res.variants,d)
    }
  }
  job.stage=stage
  if(stage==='done')aiAdopt(job)
  aiRender()
  controls()
}
// Show the model's direction as the layout list. The user's manual pick is kept; nothing is applied
// to the plan until the normal preview and approval.
function aiAdopt(job){
  if(!job.direction||job.applied||!job.bound||!upload||upload.token!==job.token)return
  const report=job.direction
  // Display plans only; the server still applies and validates the chosen variant on preview.
  upload.variants=variantPlans({...(upload.variants||{}),...job.variants},report)
  upload.direction=report
  upload.aiOrigin=job.provider
  job.applied=true
  if(report.candidates.length)$('layout')?.closest('label')?.remove()
  directionPanel($('direction'),report,{pick:true,suggested:!!upload.suggested,origin:job.provider,
    choice:ai.manual||job.result?.variant})
  job.kept=ai.manual&&$('variant')?.value===ai.manual?ai.manual:null
  overview()
}
// Only stages that actually ran are marked done. creative skips the draft and the critic
// without Blender, and the revision when the critic keeps the proposal.
function aiRan(job){
  const ran=new Set(['architecture','design',...job.seen])
  if(job.bound)ran.add('width')
  const steps=Array.isArray(job.direction?.steps)?job.direction.steps:[]
  const critic=steps.find(s=>s?.agent==='ai-critic')
  if(aiPreview(job.result||{})||job.direction?.ai?.draft===true)ran.add('draft')
  else ran.delete('draft')
  if(critic?.status==='done'||critic?.status==='review')ran.add('critic')
  else ran.delete('critic')
  if(critic?.status==='review')ran.add('revision')
  return ran
}
function aiStates(job){
  if(job.stage==='done'){
    const ran=aiRan(job)
    return aiOrder.map(k=>ran.has(k)?'done':job.seen.has(k)?'failed':'skipped')
  }
  const live=!aiDone(job.stage)
  return aiOrder.map((k,i)=>i<job.reached?'done':i>job.reached?'todo':
    live?'active':job.stage==='error'?'failed':'stopped')
}
function variantLabel(key){
  if(key==='bare')return t('flow.empty.plan')
  return (upload?.direction&&findCandidate(upload.direction,key)?.label)||null
}
function aiProposal(job){
  const r=job.result||{},card=node('div',null,'ai-proposal')
  const head=node('div',null,'ai-head')
  head.append(node('strong',t('flow.agent.proposal')),node('span',AI[job.provider],'source model'))
  card.append(head)
  // The proposal belongs to one preview; after a new preview it is history, not the plan.
  const current=job.applied&&!!upload&&upload.token===job.token
  const applied=current?variantLabel(String(r.variant||'')):null
  if(aiPreview(r)){
    const fig=node('figure')
    fig.append(picture(r.preview,t('flow.local.blender.draft.of')),
      node('figcaption',t('flow.local.blender.draft')+(applied?' · '+applied:'')))
    card.append(fig)
  }else card.append(node('p',t('flow.no.blender.draft.was'),'warning'))
  const dl=node('dl')
  for(const [name,text] of [[t('flow.architect'),r.architect],[t('flow.design'),r.design],[
    t('flow.critic'),r.critic],[t('flow.revision'),r.revision]])
    if(typeof text==='string'&&text.trim())dl.append(node('dt',name),node('dd',text.trim().slice(0,600)))
  if(applied)dl.append(node('dt',t('flow.layout')),node('dd',applied))
  if(dl.children.length)card.append(dl)
  if(!job.applied)card.append(node('p',t('flow.the.proposal.could.not'),'hint'))
  else if(!current)card.append(node('p',t('flow.this.proposal.was.for'),'hint'))
  else if(job.kept&&job.kept!==r.variant)
    card.append(node('p',t('flow.your.choice.was.kept',{name:variantLabel(job.kept)||job.kept}),
      'hint'))
  else card.append(node('p',t('flow.the.proposal.is.selected'),'hint'))
  return card
}
function aiButton(text,key,fn){
  const b=button(text,fn)
  b.type='button'
  b.dataset.ai=key
  b.disabled=locked
  return b
}
// Where a start by button is possible now: the selected drawing, a ready provider, nothing running.
function aiOffer(){
  if(!aiReady()||!url||!file||ai.checked!==file||aiLive())return null
  const job=ai.job
  // A finished proposal is kept; another provider may still be tried from step 1 (fresh preview on Devam).
  if(step===1)return matchingWidth==null&&!(job?.stage==='done'&&job.provider===ai.provider)?'select':null
  if(!aiBindable())return null
  return job?.stage==='done'&&job.token===upload.token?null:'preview'
}
// Why no start button is shown after a stop or failure.
function aiWhy(){
  const where=step===1?'':t('flow.in.step.1')
  const job=ai.job
  if(step===2&&job?.stage==='done'&&job.provider!==ai.provider&&aiReady())
    return t('flow.this.preview.uses.the',{previous:AI[job.provider],current:AI[ai.provider]})
  if(!(ai.provider in AI))return t('flow.local.is.selected.to',{where})
  if(!ai.consent)return t('flow.consent.to.restart',{where})
  if(!aiReady())return t('flow.sign.in.to.restart',{where,provider:aiName(ai.provider)})
  return null
}
// Explicit start or retry with the current provider, drawing and preview. Never old data.
function aiRun(){
  if(locked||!aiOffer())return
  const job=aiStart()
  if(job&&step===2)aiBind(upload)
  aiRender()
  controls()
}
// Compact line next to the preview button so a waiting run is visible on small screens.
function aiWait(){
  const job=ai.job,box=$('aiWait'),visible=step===2&&aiLive()
  box.hidden=!visible
  if(!visible)return
  const provider=AI[job.provider]
  const text=(aiHolds()?t('flow.waiting.for.a.proposal',{provider}):
    t('flow.agent.is.working',{provider}))+
    ' · '+(aiStages[job.stage]||'')+(job.retrying?t('flow.reconnecting.suffix'):'')
  const go=button(t('flow.view.status'),()=>$('aiRun').scrollIntoView({block:'start',behavior:
    'smooth'}))
  go.type='button'
  box.replaceChildren(node('span',text+'. '),go)
}
const stageNote=labels({skipped:'flow.failed',stopped:'flow.stopped.step'})
function aiRender(){
  aiWait()
  dirNote()
  const box=$('aiRun'),job=ai.job,offer=step<=2?aiOffer():null
  const visible=step<=2&&(!!job||!!offer)
  const message=job?.notice?.message??job?.message
  const key=visible?JSON.stringify([language,step,offer,ai.provider,aiReady(),locked,
    upload?.token??null,job&&[job.provider,job.stage,job.reached,[...job.seen].join(),
      message,job.bound,job.retrying,job.applied,job.token]]):''
  if(key===box.dataset.key)return
  box.dataset.key=key
  const focus=document.activeElement?.dataset?.ai
  box.hidden=!visible
  box.replaceChildren()
  if(!visible)return
  // Near the top of the panel: right under the width on step 1, under the summary on step 2.
  const anchor=step===2?$('outlineNotice'):$('match')
  if(box.previousElementSibling!==anchor)anchor.after(box)
  const head=node('div',null,'ai-head')
  const actions=node('div',null,'ai-actions')
  if(!job){
    head.append(node('strong',t('flow.suggestion.agents')),node('span',AI[ai.provider],
      'source model'))
    box.append(head,node('p',(step===1?t('flow.agents.did.not.start'):
      t('flow.no.agent.proposal.for'))+
      t('flow.starting.sends.the.drawing',{provider:aiName(ai.provider)}),'hint'))
    actions.append(aiButton(t('flow.start.agents',{provider:AI[ai.provider]}),'start',aiRun))
    box.append(actions)
    if(focus)box.querySelector(`[data-ai="${focus}"]`)?.focus({preventScroll:true})
    return
  }
  const live=!aiDone(job.stage)
  const badge=live?[t('flow.running'),'live']:job.stage==='done'?[t('flow.ready'),'done']:
    job.stage==='error'?[t('flow.error'),'error']:[t('flow.stopped'),'skipped']
  head.append(node('strong',t('flow.suggestion.agents')),node('span',AI[job.provider],
    'source model'),node('span',badge[0],'badge '+badge[1]))
  const list=node('ol',null,'ai-stages')
  list.setAttribute('aria-label',t('flow.agent.stages'))
  const states=aiStates(job)
  aiOrder.forEach((k,i)=>{
    const s=states[i]
    const extra=s==='failed'?(job.stage==='done'?t('flow.failed2'):t('flow.step.error')):stageNote[
      s]||''
    const li=node('li',aiStages[k]+extra,s)
    if(s==='active')li.setAttribute('aria-current','step')
    list.append(li)
  })
  box.append(head,list)
  if(message)box.append(node('p',message,'ai-message'))
  const hint=job.retrying?t('flow.reconnecting2'):
    !live?null:
    job.bound?(step===2?t('flow.the.preview.is.waiting'):
      t('flow.the.proposal.is.linked')):
    step===1?t('flow.agents.are.running.in'):t('flow.linking.proposal.to.the')
  if(hint)box.append(node('p',hint,'hint'))
  if(job.stage==='done')box.append(aiProposal(job))
  if(live)actions.append(aiButton(job.bound?t('flow.stop.use.local.suggestions'):
    t('flow.stop.keep.local'),'stop',()=>aiCancel()))
  else{
    if(job.stage!=='done')box.append(node('p',t('flow.using.local.suggestions'),'hint'))
    const why=offer?null:job.stage!=='done'||job.provider!==ai.provider?aiWhy():null
    if(why)box.append(node('p',why,'hint'))
    if(offer)actions.append(aiButton((job.stage==='done'?(step===1?t('flow.restart'):
      t('flow.start.for.this.preview')):t('flow.try.again'))+AI[ai.provider],'retry',aiRun))
    if(job.stage!=='done'&&ai.provider in AI)actions.append(aiButton(t('flow.refresh.status'),
      'status',()=>aiStatus()))
  }
  if(actions.children.length)box.append(actions)
  if(focus)box.querySelector(`[data-ai="${focus}"]`)?.focus({preventScroll:true})
}
async function aiStatus(){
  const n=++ai.request
  try{
    const s=await api('ai/status')
    if(n!==ai.request)return
    ai.status=s&&typeof s==='object'?s:null
    ai.statusError=null
  }catch(e){
    if(n!==ai.request)return
    ai.status=null
    ai.statusError=e instanceof TypeError?t('flow.could.not.reach.the'):e.message
  }
  aiAccount()
  delete $('aiRun').dataset.key
  aiRender()
  aiAuto()
  if(step===2&&filmOffer&&!$('filmStyle').hidden)filmPaint()
  if(step===1)startPaint()
}
async function aiLogin(){
  const provider=ai.provider
  if(!(provider in AI)||locked)return
  const name=aiName(provider)
  const watch=++ai.watch,already=ai.status?.[provider]?.connected===true
  ai.loginCommand=null
  $('aiLogin').disabled=true
  try{
    const res=await api('ai/login',{provider})
    if(res?.started!==true)throw Error(t('flow.could.not.start.sign'))
    if(watch!==ai.watch||ai.provider!==provider)return
    ai.loginCommand=typeof res.command==='string'?res.command:null
    ai.loginNote=res.window===false?t('flow.could.not.open.a'):
      t('flow.opened.a.sign.in',{provider:name})
  }catch(e){
    ai.loginNote=e instanceof TypeError?t('flow.could.not.reach.the'):e.message
    aiAccount()
    return
  }
  aiAccount()
  // Follow the official CLI login for a few minutes; only installed/signed-in is checked.
  for(let i=0;i<60;i++){
    await sleep(3000)
    if(watch!==ai.watch||ai.provider!==provider)return
    await aiStatus()
    if(ai.status?.[provider]?.connected===true){
      ai.loginNote=null
      // Switching accounts starts out signed in, so the command must stay readable.
      if(!already)ai.loginCommand=null
      aiAccount()
      return
    }
  }
}
function aiAccount(){
  const p=ai.provider,cloud=p in AI
  aiFollow()
  for(const r of document.querySelectorAll('input[name="aiProvider"]'))r.checked=r.value===p
  $('aiLocal').hidden=cloud
  $('aiAccount').hidden=!cloud
  $('privacy').textContent=cloud&&ai.consent?
    t('flow.the.plan.is.processed',{provider:AI[p]}):
    t('flow.your.plan.is.processed')
  if(!cloud)return
  const s=ai.status?.[p],installed=s?.installed===true,connected=installed&&s?.connected===true
  $('aiState').className='ai-state '+(connected?'ok':s?'warn':'')
  $('aiState').textContent=!s?(ai.statusError?t('flow.status.unavailable'):
    t('flow.checking.status')):
    !installed?t('flow.is.not.installed.on',{provider:aiName(p)}):!connected?
      t('flow.installed.signed.out',{provider:aiName(p)}):t('flow.signed.in',{provider:AI[p]})
  const message=[ai.statusError,typeof s?.message==='string'?s.message:null,ai.loginNote].filter(Boolean).join(' ')
  note('aiMessage',message)
  const guide=$('aiGuide')
  guide.hidden=!s||installed
  if(!guide.hidden){
    const [text,href,label]=aiGuides[p].map((v,i)=>i===1?v:t(v)),a=node('a',label)
    a.href=href
    a.target='_blank'
    a.rel='noopener noreferrer'
    guide.replaceChildren(node('span',text+' '),a)
  }
  // Always reachable once installed: signing in, or switching to another account.
  $('aiLogin').hidden=!installed
  $('aiLogin').textContent=connected?t('flow.sign.in.with.another'):t('flow.sign.in2',{
    provider:aiName(p)})
  $('aiLogin').classList.toggle('quiet',connected)
  $('aiLogin').disabled=locked
  $('aiCommand').hidden=!installed||!ai.loginCommand
  if(ai.shownCommand!==ai.loginCommand){
    ai.shownCommand=ai.loginCommand
    $('aiCommandText').textContent=ai.loginCommand||''
    $('aiCommandCopy').textContent=t('flow.copy')
  }
  $('aiConsentName').textContent=AI[p]
  $('aiConsent').checked=ai.consent
  $('aiReady').textContent=aiReady()?t('flow.ready.agents.start.for'):
    !ai.consent?t('flow.data.is.sent.only'):t('flow.agents.can.start.once')
}
// Status, provider and consent all change aiReady(): the look rows and the director note follow it.
function aiFollow(){
  scene?.looks()
  dirNote()
}
for(const r of document.querySelectorAll('input[name="aiProvider"]')){
  r.onchange=()=>{
    if(!r.checked)return
    if(aiLive()&&ai.job.provider!==r.value)aiCancel(t('flow.provider.changed.agents.stopped'))
    // A new provider needs a new consent; the current drawing then starts only by button.
    ai.provider=r.value
    ai.consent=false
    ai.pending=null
    ai.loginNote=null
    ai.loginCommand=null
    ai.watch++
    aiSave()
    aiAccount()
    aiRender()
    if(r.value in AI)aiStatus()
  }
}
$('aiConsent').onchange=()=>{
  ai.consent=$('aiConsent').checked
  aiSave()
  // Consent covers drawings chosen from now on; the current one starts only by button.
  if(!ai.consent){
    ai.pending=null
    aiCancel(t('flow.consent.withdrawn.agents.stopped'))
  }
  aiAccount()
  aiRender()
}
$('aiRefresh').onclick=()=>aiStatus()
$('aiCommandCopy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('aiCommandText').textContent);
    $('aiCommandCopy').textContent=t('flow.copied')}
  catch{$('aiCommandCopy').textContent=t('flow.select.and.copy.the')}
}
$('aiLogin').onclick=aiLogin
document.addEventListener('visibilitychange',()=>{
  if(document.visibilityState==='visible'&&ai.provider in AI&&state)aiStatus()
})
window.addEventListener('pagehide',()=>{
  const job=ai.job
  if(job?.id&&!aiDone(job.stage)&&state)fetch('/api/ai/cancel',{method:'POST',keepalive:true,
    body:JSON.stringify({job:job.id}),headers:requestHeaders({'If-Match':
      '"'+state.revision+'"'})}).catch(()=>{})
  // The director job too: a reload or a closed tab never leaves it running.
  const d=director.job
  if(d&&!dirDone(d.stage)){
    if(d.id&&state)fetch('/api/ai/direct/cancel',{method:'POST',keepalive:true,
      body:JSON.stringify({job:d.id}),headers:requestHeaders({'If-Match':
        '"'+state.revision+'"'})}).catch(()=>{})
    // Ends the poll loop; a page restored from the back/forward cache shows the stop.
    dirStop(d,'cancelled',t('flow.stopped.when.you.left'))
  }
})

// ---- Director: the chosen model reads the request, proposes scene changes, looks at a real
// Blender frame and proposes corrections. Studio applies and checks every change; the user
// still approves the preview before anything is saved or rendered.
const dirStages=labels({read:'flow.reading',build:'flow.setup',draft:'flow.blender.frame',review:
  'flow.review',fix:'flow.revision2',done:'flow.done2'})
const dirOrder=Object.keys(dirStages)
const dirWaiting=labels({read:'flow.the.model.is.reading',build:'flow.studio.is.building.the',
  draft:'flow.studio.is.rendering.the',review:'flow.the.model.is.reviewing',fix:
    'flow.studio.is.applying.the'})
const dirEnd=labels({error:'flow.the.model.could.not',cancelled:'flow.stopped.the.plan.is'})
// supported: false after an older Studio answered without the director routes (this page only).
const director={job:null,supported:true,loading:false,painted:null}
const dirDone=stage=>stage==='done'||stage==='error'||stage==='cancelled'
const dirLive=()=>!!director.job&&!dirDone(director.job.stage)
// A run that has not produced an adopted preview yet holds approval and the editor.
const dirBlocking=()=>!!director.job&&!director.job.adopted&&!director.job.continued
const dirAvailable=()=>director.supported&&aiReady()&&!!state?.blender
const dirImage=v=>pngData(v)||null
const dirText=(v,max=1500)=>typeof v==='string'&&v.trim()?v.trim().slice(0,max):''
const dirLines=v=>Array.isArray(v)?v.map(x=>dirText(x,2000)).filter(Boolean).slice(0,20):[]
// Film rounds: the tile captions of a contact sheet, in tile order.
const dirFrames=v=>Array.isArray(v)?v.slice(0,12).map(f=>({get label(){return dirText(f?.label,
  120)},
  seconds:Number.isFinite(f?.seconds)?f.seconds:null})):[]
// After an applied film fix: the sheet of the re-rendered frames (the model did not look at it).
function dirFinal(v){
  if(!v||typeof v!=='object')return null
  const final={image:dirImage(v.image),frames:dirFrames(v.frames)}
  return final.image||final.frames.length?final:null
}
function dirRound(r,i){
  const stage=['review','direct','film'].includes(r?.stage)?r.stage:i===0?'direct':'review'
  return {n:Number.isInteger(r?.n)&&r.n>0?r.n:i+1,stage,text:dirText(r?.text),seen:dirLines(r?.seen),
    get applied(){return dirLines(r?.applied)},get dropped(){return dirLines(r?.dropped)},
    get error(){return dirText(r?.error,600)||null},image:dirImage(r?.image),
    frames:dirFrames(r?.frames),final:dirFinal(r?.final)}
}
// "1 · Yürüyüş · kare 2 · 15,1 sn"; the seconds part is left out when unknown.
const dirFrameLine=(f,k)=>[String(k+1),f.label,f.seconds!=null?
  decimalText(f.seconds.toFixed(1))+t('flow.sec'):''].filter(Boolean).join(' · ')
function dirTitle(r){
  if(r.stage==='direct')return t('flow.read.the.brief.and')
  if(r.stage==='film')return t('flow.reviewed.film.frames')+(r.applied.length?
    t('flow.and.revised.them'):'')
  return t('flow.reviewed.the.frame')+(r.applied.length?t('flow.and.revised.them'):'')
}
// Rounds that carry a frame, in order: what the stage shows. film marks a contact sheet.
function dirShots(){
  const d=director.job
  return d?d.rounds.filter(r=>r.image).map(r=>({n:r.n,src:r.image,title:dirTitle(r),film:r.stage==='film'})):[]
}
// Single Blender frames only: the first/corrected comparison never mixes in a film contact sheet.
const dirStills=()=>dirShots().filter(s=>!s.film)
// The note above the submit button says who prepares the preview and what is sent.
function dirNote(){
  const box=$('directNote'),on=step===2&&dirAvailable()
  box.hidden=!on
  if(!on)return
  box.textContent=t('flow.preview.by',{model:aiModel[ai.provider],provider:aiName(ai.provider)})
}
function dirForget(d){
  if(d?.id)api('ai/direct/cancel',{job:d.id}).catch(()=>{})
}
function dirStop(d,stage,message){
  d.stage=stage
  d.message=message
  d.retrying=false
  if(director.job===d)dirRender()
}
function dirCancel(message=dirEnd.cancelled){
  const d=director.job
  if(!d||dirDone(d.stage))return
  dirStop(d,'cancelled',message)
  dirForget(d)
}
// Forget the panel entirely: a new preview or a new plan.
function dirDrop(){
  dirCancel()
  director.job=null
  dirRender()
}
// Returns false only when this Studio has no director routes; the caller then runs the local path.
async function dirStart(first){
  const provider=ai.provider
  // The server stops other model jobs when a director starts; say so here too.
  if(aiLive())aiCancel(t('flow.the.model.is.preparing'))
  const d={id:null,provider,first,stage:'read',reached:0,message:dirWaiting.read,calls:0,rounds:[],
    failures:0,retrying:false,continued:false,result:null}
  director.job=d
  dirRender()
  let res
  try{
    res=await api('ai/direct?provider='+encodeURIComponent(provider)+'&consent=1&ticket='+encodeURIComponent(first.ticket),
      source==='upload'?file:new Blob([]))
  }catch(e){
    if(director.job!==d)return true
    // An older Studio answers unknown routes with 404 "Bulunamadı." or with a non-JSON page.
    if(e instanceof SyntaxError||e.status===405||e.status===501||e.status===404){
      director.supported=false
      director.job=null
      dirRender()
      dirNote()
      return false
    }
    dirStop(d,'error',e instanceof TypeError?t('flow.could.not.reach.the'):e.message)
    return true
  }
  if(director.job!==d||dirDone(d.stage)){d.id=typeof res?.job==='string'?res.job:null;dirForget(d);return true}
  if(typeof res?.job!=='string'||!res.job){dirStop(d,'error',t('flow.could.not.start.the2'));
    return true}
  d.id=res.job
  dirPoll(d)
  return true
}
async function dirPoll(d){
  while(director.job===d&&!dirDone(d.stage)){
    await sleep(1000)
    if(director.job!==d||dirDone(d.stage))return
    let res
    try{res=await api('ai/direct/poll',{job:d.id,have:d.rounds.length})}
    catch(e){
      if(director.job!==d||dirDone(d.stage))return
      if(++d.failures<4){d.retrying=true;dirRender();continue}
      dirStop(d,'error',e instanceof TypeError?t('flow.could.not.reach.the'):e.message)
      dirForget(d)
      return
    }
    if(director.job!==d||dirDone(d.stage))return
    d.failures=0
    d.retrying=false
    dirUpdate(d,res)
  }
}
function dirUpdate(d,res){
  const stage=typeof res?.stage==='string'?res.stage:''
  // provider is not checked: Fable runs through Claude Code and may be reported either way.
  if(!Object.hasOwn(dirStages,stage)&&!dirDone(stage)){
    dirStop(d,'error',t('flow.could.not.read.the2'))
    dirForget(d)
    return
  }
  d.notice=res
  d.message=dirText(res.message,400)
  if(Number.isFinite(res.calls))d.calls=res.calls
  // Rounds are append-only; images come only for rounds this page does not hold yet.
  const rounds=Array.isArray(res.rounds)?res.rounds:[]
  rounds.forEach((r,i)=>{
    if(i>=d.rounds.length){d.rounds.push(dirRound(r,i));return}
    const held=d.rounds[i]
    if(!held.image&&dirImage(r?.image)){held.image=r.image;held.dirty=true}
    // A film fix's sheet may arrive after the round was first shown.
    const final=dirFinal(r?.final)
    if(final&&(!held.final||!held.final.image&&final.image)){held.final=final;held.dirty=true}
  })
  if(Object.hasOwn(dirStages,stage)&&stage!=='done')d.reached=Math.max(d.reached,dirOrder.indexOf(stage))
  if(stage==='done')dirFinish(d,res)
  else if(stage==='error'||stage==='cancelled')dirStop(d,stage,d.message||dirEnd[stage])
  else{d.stage=stage;dirRender()}
}
// Adopt the director's ticket and preview exactly like a normal flow/preview reply.
function dirFinish(d,res){
  const p=res.preview
  const ticket=typeof res.ticket==='string'&&res.ticket?res.ticket:typeof p?.ticket==='string'?p.ticket:''
  if(!p||typeof p!=='object'||!p.settings||!p.plan||!Array.isArray(p.plan.floors)||!ticket){
    dirStop(d,'error',t('flow.the.model.finished.but'))
    return
  }
  d.stage='done'
  d.reached=dirOrder.length-1
  d.message=d.message||t('flow.ready2')
  d.result={summary:dirText(res.summary,2000),output:res.output,focus:res.focus,look:res.look,style:res.style,opening:res.opening,pack:res.pack,film:res.film===true}
  dirRender()
  const adopt=async()=>{
    // Never inside another task: wait for it, then take the gate like a normal preview.
    while(locked)await sleep(200)
    if(director.job!==d||step!==3)return
    run(async()=>{
      if(director.job!==d||step!==3)return
      draft=p
      draft.ticket=ticket
      d.adopted=true
      review()
      dirRender()
      const shots=dirStills()
      if(draft.settings.kind==='interior'&&shots.length&&!draft.issue){
        // The director's last single frame is the interior preview; no second frames request.
        images=[{frame:1,src:shots.at(-1).src}]
        draft.frameResult={images,critique:null}
        frame(0)
        showCritique(null)
      }else await sample(draft)
    },t('flow.the.model.prepared.the'))
  }
  adopt()
}
// After an error or a stop: continue with the original ticket through the local path.
function dirLocal(){
  const d=director.job
  if(!d||d.continued||!dirDone(d.stage)||d.stage==='done')return
  run(async()=>{
    d.continued=true
    draft=d.first
    review()
    dirRender()
    await sample(draft)
  },t('flow.preparing.local.preview'))
}
// The stage shows one round frame large, or the first and last frame side by side.
// i: index into dirShots(), 'pair', or a sheet object {n,src,title} (a film fix's re-rendered frames).
function dirShow(i){
  stagePaint=()=>dirShow(i)
  const shots=dirShots(),stills=dirStills(),d=director.job
  if(!shots.length||!d)return
  const pair=i==='pair'&&stills.length>1
  const extra=i&&typeof i==='object'&&dirImage(i.src)?i:null
  const who=t('flow.director2',{name:aiModel[d.provider]})
  if(pair){
    const box=node('div',null,'director-pair')
    for(const [label,s] of [[t('flow.first.frame'),stills[0]],[t('flow.revised.frame'),
      stills.at(-1)]]){
      const fig=node('figure')
      fig.append(picture(s.src,t('flow.label.round',{label,round:s.n})),node('figcaption',
        t('flow.label.round',{label,round:s.n})))
      box.append(fig)
    }
    visual(box,who,t('flow.first.and.revised.frames'))
  }else if(extra)visual(picture(extra.src,extra.title),t('flow.label.round',{label:who,
    round:extra.n}),extra.title)
  else{
    i=Math.max(0,Math.min(Number(i)||0,shots.length-1))
    const s=shots[i]
    visual(picture(s.src,s.film?t('flow.film.frames',{round:s.n}):
      t('flow.blender.frame2',{round:s.n})),t('flow.label.round',{label:who,round:s.n}),s.title)
  }
  note('loading')
  director.loading=false
  const tabs=shots.map((s,k)=>tab(s.film?t('flow.film'):t('flow.round',{round:s.n}),()=>dirShow(k),
    !pair&&
    !extra&&k===i))
  if(stills.length>1)tabs.push(tab(t('flow.first.revised'),()=>dirShow('pair'),pair))
  if(images.length)tabs.push(button(t('flow.draft'),()=>frame(0)))
  if(draft)tabs.push(button(t('flow.view.plan'),()=>planView(floor,true)))
  $('tabs').replaceChildren(...tabs)
  $('frames').replaceChildren()
}
function dirList(title,lines,cls){
  if(!lines.length)return []
  const ul=node('ul',null,cls)
  // Long lines wrap to three lines; the full text stays in the tooltip.
  ul.append(...lines.map(l=>{const li=node('li');li.title=l;li.append(node('span',l,'clamp'));return li}))
  return [node('b',title,'director-label'),ul]
}
function dirCard(r,index){
  const card=node('article',null,'director-round')
  const head=node('h3')
  head.append(node('span',String(r.n),'round-n'),node('span',dirTitle(r)))
  card.append(head)
  if(r.text)card.append(node('p',r.text,'director-text'))
  card.append(...dirList(t('flow.observed'),r.seen,'seen'),...dirList(t('flow.applied'),r.applied,
    'applied'),
    ...dirList(t('flow.left.out'),r.dropped,'dropped'))
  if(r.error)card.append(node('p',r.error,'problem'))
  const film=r.stage==='film'
  // One figure: a frame or a contact sheet, clickable to show large, with the tile captions below.
  const sheet=(src,alt,caption,frames,show)=>{
    const fig=node('figure')
    if(src){
      const open=node('button')
      open.type='button'
      open.title=t('flow.enlarge')
      open.onclick=show
      open.append(picture(src,alt))
      fig.append(open)
    }
    fig.append(node('figcaption',caption))
    if(frames.length){
      const ol=node('ol',null,'film-frames')
      ol.append(...frames.map((f,k)=>node('li',dirFrameLine(f,k))))
      fig.append(ol)
    }
    return fig
  }
  if(r.image||film&&r.frames.length)card.append(sheet(r.image,film?
    t('flow.film.frames',{round:r.n}):t('flow.blender.frame2',{round:r.n}),
    film?t('flow.film.frames.round',{round:r.n}):t('flow.blender.frame.round',{round:r.n}),film?
      r.frames:[],
    ()=>dirShow(dirShots().findIndex(s=>s.src===r.image))))
  if(film&&r.final){
    const title=t('flow.after.revision.these.frames')
    const fig=sheet(r.final.image,title,title,r.final.frames,()=>dirShow({n:r.n,src:r.final.image,title}))
    fig.classList.add('final')
    card.append(fig)
  }
  card.dataset.index=index
  return card
}
function dirCompare(shots){
  const box=node('div',null,'before-after shots')
  const side=(label,s,cls)=>{
    const d=node('div',null,cls),open=node('button')
    open.type='button'
    open.title=t('flow.enlarge')
    open.onclick=()=>dirShow('pair')
    open.append(picture(s.src,t('flow.label.round',{label,round:s.n})))
    d.append(node('em',label),open,node('span',t('flow.round',{round:s.n})))
    return d
  }
  box.append(side(t('flow.first.frame'),shots[0]),node('i','→'),side(t('flow.revised.frame'),
    shots.at(-1),'after'))
  return box
}
function dirFacts(r){
  const dl=node('dl',null,'director-facts'),look=r.look&&typeof r.look==='object'?r.look:{}
  const name=lookLabel
  const add=(k,v)=>{if(v)dl.append(node('dt',k),node('dd',String(v)))}
  add(t('flow.shot'),kinds[r.output])
  add(t('flow.room'),dirText(r.focus?.name,80))
  add(t('flow.flooring2'),name('floor',look.floor))
  add(t('flow.wall'),name('walls',look.walls))
  add(t('flow.facade2'),name('facade',look.facade))
  add(t('flow.light'),name('light',look.light))
  add(t('flow.opening'),openingText(r.opening))
  add(t('flow.furniture'),catalog.furnishing?.[r.style?.furnishing]?.name)
  add(t('flow.furniture.set'),typeof r.pack==='string'?catalog.pack?.[r.pack]?.label:null)
  return dl.children.length?dl:null
}
function dirRender(){
  const d=director.job,box=$('director')
  $('review').classList.toggle('directing',dirBlocking())
  box.hidden=!d
  if(!d){
    if(director.loading){note('loading');director.loading=false}
    director.painted=null
    $('directorRounds').replaceChildren()
    $('directorCompare').replaceChildren()
    $('directorCompare').hidden=true
    $('directorEnd').replaceChildren()
    controls()
    return
  }
  const live=!dirDone(d.stage)
  box.classList.toggle('live',live)
  $('directorTitle').textContent=t('flow.director2',{name:aiModel[d.provider]})
  const badge=live?[t('flow.running'),'live']:d.stage==='done'?[t('flow.ready'),'done']:
    d.stage==='error'?[t('flow.error'),'error']:[t('flow.stopped'),'skipped']
  $('directorBadge').textContent=badge[0]
  $('directorBadge').className='badge '+badge[1]
  const message=dirText(d.notice?.message,400)||d.message
  const line=d.retrying?t('flow.reconnecting2'):message||dirWaiting[d.stage]||dirEnd[d.stage]||''
  $('directorStage').textContent=line+(d.calls?' · '+tn('flow.count.model.calls',d.calls):'')
  // Progress across read → build → draft → review → fix → done; review and fix may repeat.
  const now=dirOrder.indexOf(d.stage)
  $('directorSteps').replaceChildren(...dirOrder.map((k,i)=>{
    const s=d.stage==='done'?'done':live?(i===now?'active':i<now||i<=d.reached&&i!==now?'done':'todo'):
      i<d.reached?'done':i===d.reached?(d.stage==='error'?'failed':'stopped'):'todo'
    const li=node('li',dirStages[k],s)
    if(s==='active')li.setAttribute('aria-current','step')
    return li
  }))
  // Rounds are appended as they arrive; earlier cards and their images stay untouched.
  const list=$('directorRounds')
  if(director.painted?.job!==d){list.replaceChildren();director.painted={job:d,count:0,shots:0,end:null}}
  const painted=director.painted
  let added=null
  // A held round that later received its image or a film fix's sheet is repainted in place.
  for(let i=0;i<painted.count;i++){
    const r=d.rounds[i]
    if(!r.dirty)continue
    r.dirty=false
    const old=list.children[i]
    if(old)old.replaceWith(dirCard(r,i))
  }
  for(let i=painted.count;i<d.rounds.length;i++){d.rounds[i].dirty=false;added=dirCard(d.rounds[i],i);list.append(added)}
  painted.count=d.rounds.length
  const shots=dirShots(),stills=dirStills()
  if(shots.length!==painted.shots){
    painted.shots=shots.length
    $('directorCompare').hidden=stills.length<2
    $('directorCompare').replaceChildren(...(stills.length>1?[dirCompare(stills)]:[]))
    // The stage follows the newest frame while the model works.
    if(live&&step===3&&shots.length)dirShow(shots.length-1)
  }
  if(added&&live&&step===3)added.scrollIntoView({block:'nearest',behavior:'smooth'})
  // Before the first frame the stage says what is happening.
  if(live&&step===3&&!shots.length){note('loading',line);director.loading=true}
  else if(director.loading){note('loading');director.loading=false}
  const endKey=d.stage+'|'+(d.continued?1:0)+'|'+(d.stage==='done'?'':d.message)
  if(painted.end!==endKey){
    painted.end=endKey
    const end=[]
    if(d.stage==='done'){
      const r=d.result||{}
      // The model's own verdict (last round's text); the server's summary repeats what the panel shows.
      const verdict=[...d.rounds].reverse().find(x=>x.text)?.text
      if(verdict)end.push(node('p',verdict,'director-summary'))
      const facts=dirFacts(r)
      if(facts)end.push(facts)
      end.push(node('p',t('flow.studio.applied.the.suggestions'),'hint'))
    }else if(!live){
      end.push(node('p',message||dirEnd[d.stage],d.stage==='error'?'problem':'warning'))
      end.push(node('p',d.continued?t('flow.showing.the.local.preview'):
        t('flow.the.preview.from.your'),'hint'))
    }
    $('directorEnd').replaceChildren(...end)
  }
  $('directorCancel').hidden=!live
  $('directorLocal').hidden=live||d.stage==='done'||d.continued
  controls()
}
// The server stays busy until the job has stopped; wait for the cancel reply before the request step
// asks the server for suggestions again.
$('directorCancel').onclick=()=>{
  if(!dirLive())return
  const d=director.job
  dirStop(d,'cancelled',dirEnd.cancelled)
  run(async()=>{
    if(d.id)await api('ai/direct/cancel',{job:d.id}).catch(()=>{})
    await requestPage()
  },t('flow.stopping'))
}
$('directorLocal').onclick=dirLocal

async function init(){
  const legacy=()=>{
    if(/^#(?:review$|\d+\/)/.test(location.hash)){location.replace('/editor'+location.hash);return true}
  }
  if(legacy())return
  window.addEventListener('hashchange',legacy)
  ;[state,catalog]=await Promise.all([api('state'),api('catalog')])
  scene=scenePicker({$,node,picture,button,api,planView,catalog,qualities,sizes,ownStyles,kinds,
    textures:state.textures,busy:()=>locked,ready:aiReady,changed:wizChanged,briefText})
  $('engine').textContent=state.blender?t('flow.blender.ready'):t('flow.blender.unavailable')
  $('engine').classList.toggle('online',state.blender)
  setupLoad()
  aiRestore()
  aiAccount()
  if(ai.provider in AI)aiStatus()
  active=JSON.parse(sessionStorage.getItem(storageKey)||'null')
  if(active||state.busy&&state.agents.some(a=>a.status==='running'&&['render',
    'output'].includes(a.id)))await monitor()
  else home()
}
run(init)

onLanguage(()=>{
  if(!state)return
  if(promptChoice)$('prompt').value=t(promptChoice)
  paintPickedFile()
  $('engine').textContent=state.blender?t('flow.blender.ready'):t('flow.blender.unavailable')
  setupPaint()
  filmPackPaint()
  aiAccount()
  aiRender()
  if(step===1){homeVisual();startPaint()}
  if(step===2&&scene){
    requestLabels(upload,true)
    scene.language(true)
    filmPaint()
    houseLanguage().catch(()=>{})
    const first=wiz===wizSteps()[0]
    $('filmStyle').hidden=!first||!filmOffer
    $('filmKept').hidden=!first||!$('filmKept').dataset.on
    $('wizName').textContent=$('wizard').querySelector(`.wiz-step[data-wiz="${wiz}"]`).dataset.title
    wizPaint()
  }else scene?.language(false)
  if(step===3){
    if(sampling)note('loading',t('flow.blender.is.preparing.draft'))
    if(draft){
      const accepted=$('ack').checked
      review(false)
      showCritique(critiqueResponse)
      $('ack').checked=accepted
      stagePaint?.()
    }
    if(director.job){director.painted=null;dirRender()}
  }
  if(step===4&&state.busy){
    $('resultTitle').textContent=t('flow.preparing.output')
    note('info',t('flow.blender.is.running.on'))
  }
  if(step===4&&resultItem&&!state.busy){
    const old=$('visual').querySelector('video')
    const time=old?.currentTime,playing=old&&!old.paused
    output(resultItem)
    const video=$('visual').querySelector('video')
    if(video&&Number.isFinite(time)){
      video.currentTime=time
      if(playing)video.play().catch(()=>{})
    }
  }
  controls()
})
