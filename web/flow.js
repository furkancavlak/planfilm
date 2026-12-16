import {scenePicker} from './scene.js'
import {draw} from './plan.js'
import {groundRoute, paintRoute, importBounds} from './overlay.js'

const $=id=>document.getElementById(id)
const node=(tag,text,cls)=>{
  const el=document.createElement(tag)
  if(text!=null)el.textContent=text
  if(cls)el.className=cls
  return el
}
const kinds={walk:'Plandan yürüyüşe',showcase:'Tanıtım filmi',explore:'Oda oda keşif',tour:'Mimari tur',exterior:'Bahçe çekimi',assembly:'Kurulum animasyonu',orbit:'İzometrik klip',clip:'İç mekân klibi',interior:'İç mekân görseli',iso:'İzometrik görsel',top:'Üstten görünüm'}
const qualities={draft:'Taslak',final:'Yüksek',cinema:'Sinematik'}
const prompts=['Japandi mobilyalar, Ege bahçesi. Plandan başlayıp evi gezdir.','İskandinav tarzında, yüksek kaliteli bir salon görseli hazırla.','Minimal mobilyalarla 6 saniyelik bir kurulum animasyonu yap.','Akdeniz mobilyaları ve lavanta bahçesiyle 25 saniyelik bir tanıtım filmi hazırla.']
let scene
const pages=['plan','request','review','result']
let state,catalog,step=1,locked=false,file,url,source,base,upload,draft,images=[],floor=0
let matchingWidth=null, active=null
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
  const res=await fetch('/api/'+path,config)
  const value=await res.json()
  if(!res.ok)throw Error(value.error||'İşlem tamamlanamadı.')
  return value
}
function note(id,msg){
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
  $('finish').disabled=locked||!state?.blender||!!draft?.issue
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
  if(n!==2)scene?.close()
  step=n
  pages.forEach((p,i)=>$(p).hidden=i+1!==n)
  document.body.dataset.page=n
  note('error')
  note('status')
  controls()
  $(pages[n-1]).querySelector('h1').focus({preventScroll:true})
  window.scrollTo(0,0)
}
function button(text,fn,on=false){
  const b=node('button',text,on?'active':'')
  b.onclick=fn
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
  if(url)visual(picture(url,'Yüklenen çizim'),'Kaynak çizim',file.name)
  else if(file)visual(picture('/example-iso.png','Avlu örneği'),'Örnek proje','Avlu / İzometrik')
  else visual(picture('/example-interior.png','Avlu örneğinin salonu ve mutfağı','cover'),'Örnek proje','Avlu  /  İç mekân')
  $('resume').hidden=!state.saved
  $('recent').hidden=!state.outputs.length
}
function planView(index=0,withRoute=false){
  const plan=step===3?draft.plan:base
  const level=plan.floors[index]
  floor=index
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('role','img')
  svg.setAttribute('aria-label',level.name+' kat planı')
  const route=withRoute&&index===0&&draft.settings.kind==='walk'?groundRoute(plan):null
  const opts={width:940,height:680,bounds:importBounds(level,route),zoom:1,dx:0,dy:0,labels:true,compact:true,
    flagged:level.rooms.flatMap((r,i)=>r.kind==='other'?[i]:[])}
  draw(svg,level,opts)
  if(route)paintRoute(svg,route,opts.camera)
  svg.setAttribute('viewBox','0 0 940 680')
  visual(svg)
  const tabs=plan.floors.map((f,i)=>button(f.name,()=>planView(i,withRoute),i===index))
  if(step===3&&images.length)tabs.unshift(button('Taslak',()=>frame(0)))
  $('tabs').replaceChildren(...tabs)
  const summary=[level.rooms.length+' alan',level.walls.length+' duvar']
  if(route)summary.push(route.stops.length+' durak')
  $('frames').replaceChildren(node('span',summary.join(' · '),'metrics'))
}
function frame(i){
  visual(picture(images[i].src,'Blender taslak karesi'))
  $('tabs').replaceChildren(button('Taslak',()=>frame(i),true),button('Planı gör',()=>planView(floor,true)))
  if(images.length===1){$('frames').replaceChildren();return}
  const shots=images.map(({frame:n,src},idx)=>{
    const b=button('',()=>frame(idx),i===idx)
    b.append(picture(src,''),node('span',((n-1)/24).toFixed(1).replace('.',',')+' sn'))
    return b
  })
  $('frames').replaceChildren(...shots)
}
function choices(key,items,label='İstekten belirle'){
  $(key).replaceChildren(new Option(label,''),...Object.entries(items).map(([k,v])=>new Option(v.name??v,k)))
}
function begin(origin,plan,analysis){
  source=origin
  base=plan
  upload=analysis
  draft=null
  $('prompt').value=''
  $('prefs').open=false
  $('extras').replaceChildren()
  choices('floor',base.floors.map(f=>f.name))
  const summary=[base.name,base.floors.length+' kat',base.floors.reduce((n,f)=>n+f.rooms.length,0)+' alan']
  if(analysis?.reused)summary.push('Onaylı kayıt')
  $('summary').textContent=summary.join(' · ')
  function option(id,name,enabled){
    const label=node('label'),input=node('input')
    input.type='checkbox'
    input.id=id
    input.checked=enabled
    label.append(input,name)
    $('extras').append(label)
  }
  if(analysis?.suggested)option('layout','Mobilya ve rota önerisini kullan',true)
  for(const [key,name,arr] of [['windows','pencere',analysis?.windowProposals],['passages','geçiş',analysis?.accessProposals]]){
    const n=arr?.flat().length
    if(n)option(key,`${n} ${name} önerisini ekle`,false)
  }
  return requestPage(true)
}
async function requestPage(fresh=false){
  show(2)
  resetStage()
  if(fresh)await scene.begin(base,!!upload)
  else await scene.open()
}
function choose(f){
  run(async()=>{
    if(!f||!/\.(jpe?g|png|json)$/i.test(f.name))throw Error('JPG, PNG veya PlanFilm JSON dosyası seç.')
    const json=/\.json$/i.test(f.name)
    if(!f.size||f.size>(json?2900000:24*1024*1024))throw Error('Görseller en fazla 24 MB, projeler en fazla 2,9 MB olabilir.')
    if(url)URL.revokeObjectURL(url)
    file=f
    matchingWidth=null
    url=json?null:URL.createObjectURL(f)
    $('scale').hidden=json
    $('next').hidden=false
    $('drop').classList.add('selected')
    $('filename').textContent=f.name
    $('format').textContent='Başka dosya seç'
    $('width').value=''
    note('match')
    home()
    if(!json){
      const hit=await api('match',file)
      if(hit.found){
        matchingWidth=hit.width
        $('width').value=hit.width
        note('match','Bu çizim için onaylı plan bulundu. Aynı genişlikte kayıtlı sürüm kullanılır.')
      }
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
    catch{throw Error('Geçerli bir PlanFilm JSON dosyası seç.')}
    const checked=await api('flow/preview',{source:'json',plan,prompt:'İzometrik görsel'})
    await begin('json',checked.plan)
  }else{
    const width=$('width').valueAsNumber
    if(!(width>=1&&width<=100))throw Error('Ölçek için toplam genişliği 1–100 metre arasında yaz.')
    const analysis=await api('preview?width='+width+'&reuse='+(width===matchingWidth?1:0),file)
    await begin('upload',analysis.plan,analysis)
  }
},'Çizim okunuyor, katlar ve açıklıklar aranıyor…')
$('sample').onclick=()=>run(async()=>begin('example',await api('example')))
$('resume').onclick=()=>run(()=>begin('current',state.plan))
$('again').onclick=$('resume').onclick
for(const [i,b] of [...$('suggestions').children].entries()){
  b.onclick=()=>{
    $('prompt').value=prompts[i]
    scene.refresh()
    $('prompt').focus()
  }
}
for(const b of document.querySelectorAll('[data-step],[data-back]')){
  b.onclick=()=>run(Number(b.dataset.step||b.dataset.back)===1?home:requestPage)
}

function review(){
  const s=draft.settings
  show(3)
  resetStage()
  images=[]
  planView(s.floor,true)
  $('description').textContent=$('prompt').value?'İlk isteğin · '+$('prompt').value:kinds[s.kind]
  $('styles').replaceChildren()
  for(const key of ['furnishing','environment']){
    if(key==='environment'&&!s.gardenActive)continue
    const el=node('div'),label=node('span')
    label.append(node('em',key==='furnishing'?'Mobilya':'Çevre'),catalog[key][s[key]].name)
    el.append(picture(`/catalog/${key==='furnishing'?'model':key}-${s[key]}.webp`,''),label)
    $('styles').append(el)
  }
  $('specs').replaceChildren()
  function line(name,value){$('specs').append(node('dt',name),node('dd',value))}
  line('Çekim',kinds[s.kind])
  line('Kalite',qualities[s.quality]+(s.width?' · '+s.width+' px':''))
  if(!['walk','explore','showcase','tour','exterior'].includes(s.kind))
    line('Konum',[base.floors[s.floor].name,s.room].filter(Boolean).join(' · '))
  if(s.kind==='walk'){
    const stops=groundRoute(draft.plan)?.stops||[]
    if(stops.length)line('Duraklar',stops.map(p=>p.label).join(' → '))
  }
  if(s.frames)line('Süre',(s.frames/24).toLocaleString('tr-TR',{maximumFractionDigits:1})+' sn · MP4')
  const issues=[...draft.warnings]
  const unknown=draft.plan.floors.flatMap(f=>f.rooms.filter(r=>r.kind==='other')).length
  if(unknown)issues.push(unknown+' alan tanınamadı. Planda taralı gösterildi.')
  $('notices').replaceChildren(...issues.map(msg=>node('p',msg,'warning')))
  if(draft.issue)$('notices').append(node('p',draft.issue+' Seçimi değiştir veya editörde düzenle.','problem'))
  if(!state.blender)$('notices').append(node('p','3B üretim için Blender kurulmalı. Planı editörde açabilirsin.','problem'))
  $('impact').textContent=draft.replaces?'Onayladığında etkin projenin yerini bu plan alır. Önce saklamak istediğin çizimi ve çıktıları indir.':
    'Onayladığında bu plan çalışma alanına kaydedilir.'
  $('finish').textContent=s.frames?'Filmi oluştur':'Görseli oluştur'
}
$('preview').onclick=()=>run(async()=>{
  const prompt=$('prompt').value.trim()
  const options=await scene.prepare()
  if(!prompt&&!Object.keys(options).length)options.kind=$('kind').value
  draft=await api('flow/preview',{source,prompt,options,plan:source==='json'?base:undefined,token:upload?.token,
    bare:$('layout')&&!$('layout').checked,windows:$('windows')?.checked,passages:$('passages')?.checked})
  review()
  if(!state.blender||draft.issue)return
  note('loading','Blender taslak kareleri hazırlıyor…')
  try{
    images=(await api('flow/frames',{ticket:draft.ticket})).images
    frame(0)
  }catch(e){
    $('notices').append(node('p',e.message+' Şu an yalnızca planı görüyorsun.','problem'))
  }finally{note('loading')}
},'İsteğin ve planın kontrol ediliyor…')

function artifacts(){
  const all=[]
  for(const row of state.outputs){
    for(const key of ['url','movie','assembly','walk','showcase','explore','exterior','tour']){
      if(!row[key])continue
      const kind=key==='url'?row.view:key==='movie'?(row.view==='iso'?'orbit':'clip'):key
      all.push({row,kind,url:row[key],film:key!=='url'})
    }
  }
  return all
}
function download(text,url,main=false){
  const a=node('a',text,main?'primary':'link')
  a.href=url
  a.download=url.split('/').pop()
  return a
}
function output(item){
  const {row,kind,url,film}=item
  resetStage()
  if(film){
    const video=node('video')
    video.src=url
    video.controls=true
    video.playsInline=true
    video.preload='metadata'
    visual(video)
  }else visual(picture(url,'Üretilen görsel'))
  $('resultTitle').textContent=film?'Filmin hazır':'Görselin hazır'
  note('info',state.plan.name+' · '+kinds[kind])
  const all=artifacts()
  const files=$('downloads')
  files.replaceChildren()
  if(all.length>1){
    const select=node('select')
    select.setAttribute('aria-label','Diğer çıktılar')
    all.forEach((o,i)=>select.add(new Option(kinds[o.kind]+' · '+state.plan.floors[o.row.floor].name,i,false,o.url===url)))
    select.onchange=()=>output(all[select.value])
    files.append(select)
  }
  files.append(download(film?'Filmi indir · MP4':'Görseli indir · PNG',url,true))
  if(!film)files.append(download('Blender dosyası · BLEND',row.blend),download('3B model · GLB',row.glb))
  if(film&&['clip','orbit'].includes(kind))files.append(download('Blender dosyası · BLEND',row.motionBlend))
  if(kind==='assembly')files.append(download('Blender dosyası · BLEND',row.assemblyBlend))
}
const storageKey='planfilm-flow'
async function monitor(){
  show(4)
  resetStage()
  $('downloads').replaceChildren()
  $('resultTitle').textContent='Çıktı hazırlanıyor'
  if(!images.length){
    base=state.plan
    planView()
  }else visual(picture(images[0].src,'Taslak'))
  let count=0
  while(state.busy){
    const agent=state.agents.find(a=>a.status==='running')
    const progress=state.progress
    note('loading',progress?'Kare '+progress.frame+' / '+progress.total:
      agent?.name==='Çıktı kontrolü'?'Çıktı denetleniyor…':agent?.detail||'Yerel işlem sürüyor…')
    note('info','Blender bu bilgisayarda çalışıyor. Studio sunucusunu açık tut.')
    await new Promise(resolve=>setTimeout(resolve,1500))
    try{state=await api('state');count=0}
    catch(e){
      if(++count>=4){
        note('loading')
        $('resultTitle').textContent='Bağlantı kesildi'
        note('info','Sunucuyu kontrol edip sayfayı yenile.')
        return
      }
    }
  }
  note('loading')
  const job=active
  active=null
  sessionStorage.removeItem(storageKey)
  let reason=state.error
  if(job&&job.revision!==state.revision)reason='Plan başka bir pencerede değişti.'
  const item=artifacts().find(o=>!job||(o.kind===job.kind&&o.row.floor===job.floor&&o.url!==job.previous))
  if(reason||!item){
    $('resultTitle').textContent='Üretim tamamlanamadı'
    note('info',reason||'Bu iş için yeni çıktı bulunamadı. Tekrar deneyebilirsin.')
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
  },edit?'Plan kaydediliyor…':'Üretim başlıyor…')
}
$('finish').onclick=()=>finish(false)
$('edit').onclick=()=>finish(true)
$('recent').onclick=()=>{show(4);output(artifacts()[0])}
async function init(){
  const legacy=()=>{
    if(/^#(?:review$|\d+\/)/.test(location.hash)){location.replace('/editor'+location.hash);return true}
  }
  if(legacy())return
  window.addEventListener('hashchange',legacy)
  ;[state,catalog]=await Promise.all([api('state'),api('catalog')])
  scene=scenePicker({$,node,picture,button,api,planView,catalog,qualities,kinds,textures:state.textures,busy:()=>locked})
  $('engine').textContent=state.blender?'Blender hazır':'Blender bulunamadı'
  $('engine').classList.toggle('online',state.blender)
  active=JSON.parse(sessionStorage.getItem(storageKey)||'null')
  if(active||state.busy&&state.agents.some(a=>a.status==='running'&&['Blender','Çıktı kontrolü'].includes(a.name)))await monitor()
  else home()
}
run(init)
