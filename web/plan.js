import {t,labels,format,decimalText,language} from './lang.js'
// All drawing coordinates are metres. Labels and annotations use screen pixels.
export const rooms = labels({living:'plan.living.room',dining:'plan.dining.area',kitchen:
  'plan.kitchen',bedroom:'plan.bedroom',bath:'plan.bathroom',hall:'plan.hall',terrace:
  'plan.terrace',study:'plan.study',play:'plan.playroom',closet:'plan.dressing.room',stairs:
  'plan.stairs',other:'plan.other'})
export const items = labels({sofa:'plan.sofa',chair:'plan.chair',table:'plan.table',coffee:
  'plan.coffee.table',bed:'plan.double.bed',single:'plan.single.bed',desk:'plan.desk',cabinet:
  'plan.cabinet',counter:'plan.counter',island:'plan.island',sink:'plan.sink',toilet:'plan.toilet',
  shower:'plan.shower',tub:'plan.bathtub',plant:'plan.plant',rug:'plan.rug',stairs:'plan.stairs',
  car:'plan.car',tv:'plan.tv'})
export const openings = labels({door:'plan.door',window:'plan.window',passage:'plan.passage'})
// Older plans have no separate marker for names the reader supplied. A matching default
// is a display label only; the plan object retains its original name.
const defaultRooms={
  dining:'plan.dining.room',closet:'plan.dressing.room',
  garage:'plan.garage',other:'plan.other.area'
}
export function roomName(room){
  const {kind,name}=room
  if(language==='tr'||!name)return name
  const numbered=/^(.*) (\d+)$/.exec(name)
  const base=numbered?.[1]??name
  const choices=Object.hasOwn(roomLabels,kind)?roomLabels[kind]:[]
  const alternatives=[defaultRooms[kind],...choices].filter(Boolean)
  const id=alternatives.find(key=>t(key,{},'tr')===base)
  if(id)return t(id)+(numbered?' '+numbered[2]:'')
  if(numbered&&t('plan.room.number',{number:numbered[2]},'tr')===name)
    return t('plan.room.number',{number:numbered[2]})
  if(kind==='other'&&t('plan.garage',{},'tr')===base)
    return t('plan.garage')+(numbered?' '+numbered[2]:'')
  return name
}
const roomLabels={
  living:['plan.living.room','plan.sunroom'],dining:['plan.dining.area'],kitchen:['plan.kitchen',
    'plan.open.kitchen'],
  bedroom:['plan.bedroom','plan.primary.bedroom','plan.children.room'],
  bath:['plan.bathroom','plan.ensuite','plan.wc'],
  hall:['plan.hall','plan.entrance','plan.entry','plan.corridor','plan.mudroom','plan.landing',
    'plan.stair.landing'],
  terrace:['plan.terrace','plan.balcony','plan.right.terrace','plan.left.terrace','plan.landing'],
  study:['plan.study'],play:['plan.playroom'],closet:['plan.dressing.room',
    'plan.dressing.room.full','plan.closet','plan.cabinet','plan.pantry'],
  stairs:['plan.stairs','plan.stair.landing'],
  other:['plan.unnamed.area','plan.passage.area']
}
export function floorName(name){
  if(language==='tr')return name
  for(const id of ['plan.ground.floor','plan.ground']){
    if(name===t(id,{},'tr'))return t(id)
  }
  const number=/^(\d+)\./.exec(name)?.[1]
  return number&&name===t('plan.floor.number',{number},'tr')?t('plan.floor.number',{number}):name
}
// The one check for an address that reaches a src or href: a file the Studio serves,
// exactly /files/<name> on this origin, or a blob: made in this tab. Raw %, \, ?, # and the
// names . and .. are refused before parsing, then the parsed URL must say the same thing.
// Anything else gives '' and the caller leaves the element out.
export function mediaURL(value){
  if(typeof value!=='string'||value.length>2048||typeof location==='undefined')return ''
  const origin=location.origin
  if(value.startsWith('blob:'))return value.startsWith('blob:'+origin+'/')&&/^[\w-]+$/.test(value.slice(origin.length+6))?value:''
  const name=/^\/files\/([^/\\%?#\s]+)$/.exec(value)?.[1]
  if(!name||name==='.'||name==='..')return ''
  try{
    const url=new URL(value,origin)
    return url.origin===origin&&url.pathname===value&&!url.search&&!url.hash?value:''
  }catch{return ''}
}
// Model and director frames arrive as inline PNG data only (the server writes PNG).
export const PNG_DATA=/^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/
export const pngData=v=>typeof v==='string'&&v.length<12e6&&PNG_DATA.test(v)?v:''
export const escape = s => String(s ?? '').replace(/[<>&"']/g, c => '&#'+c.charCodeAt(0)+';')
export const fmt = format
// Typed metres: "17,20" and "17.20" are the same number, anything else is NaN. The fields are
// text because a type="number" field follows the browser's own language: an English browser
// drops the comma and turns 17,20 into 1720.
export const decimal = v => /^[-+]?(\d+([.,]\d*)?|[.,]\d+)$/.test(v=String(v??'').trim())?Number(v.replace(',','.')):NaN
export const typed = decimalText
export const length = ([a,b,c,d]) => Math.hypot(c-a,d-b)
export const bbox = f => {
  f=clean(f)
  const points = f.walls.flatMap(([a,b,c,d])=>[[a,b],[c,d]])
  for (const {rect:[x,y,w,h]} of [...f.rooms,...f.items]) points.push([x,y],[x+w,y+h])
  if(!points.length) return [0,0,12,9]
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1])
  const x=Math.min(...xs),y=Math.min(...ys)
  return [x,y,Math.max(.5,Math.max(...xs)-x),Math.max(.5,Math.max(...ys)-y)]
}

const surfaces = {living:'#eee1ce',dining:'#f2e5d3',kitchen:'#e9e6d8',bedroom:'#eee1d7',bath:'#dce9e9',hall:'#f6efe3',terrace:'#e0e8d9',study:'#e5e5d5',play:'#eeead8',closet:'#f0e9df',stairs:'#e8e7df'}
const rect = (x,y,w,h,fill='none',r=0,extra='') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" ${extra}/>`
const path = (d,extra='') => `<path d="${d}" ${extra}/>`
const loop = (n,fn) => Array.from({length:n},(_,i)=>fn(i)).join('')
const paper = '#fffdf8',oak='#d8bb94',linen='#f6f3e9'
function motif({kind,rect:[x,y,rw,rh],rotation=0}) {
  const [w,h]=rotation%180 ? [rh,rw] : [rw,rh]
  const box=(fill=linen,r=.05)=>rect(0,0,w,h,fill,r)
  let body
  switch(kind){
    case 'bed': case 'single': {
      const n=kind==='bed'?2:1
      body=box(paper,.08)+loop(n,i=>rect(w*(i+.07)/n,h*.06,w*.86/n,h*.19,linen,.07))+rect(0,h*.29,w,h*.71,'#d1ded7',.05)+path(`M0 ${h*.39}h${w}M${w*.8} ${h*.39}l${w*.2} ${h*.15}`)
      break
    }
    case 'chair': case 'sofa': {
      const n=kind==='chair'?1:Math.min(6,Math.max(1,Math.round(w/.78)))
      body=box('#bdd2c9',.12)+loop(n,i=>rect(w*(.1+i*.8/n),h*.23,w*.8/n,h*.74,'#dce7df',.075))
      break
    }
    case 'rug':body=box('#dbcabc')+rect(w*.04,h*.04,w*.92,h*.92,'none',.02,'stroke-dasharray=".06 .04"');break
    case 'plant':body=`<g transform="translate(${w/2} ${h/2}) scale(${w} ${h})" stroke-width=".018" stroke="#668267"><circle r=".31" fill="#e6d6ba"/>`+loop(9,i=>`<ellipse cy="-.23" rx=".11" ry=".265" transform="rotate(${i*40})" fill="${['#8ba57a','#acbe8a','#769772'][i%3]}"/>`)+'</g>';break
    case 'counter':case 'island':case 'cabinet':{
      const n=Math.min(25,Math.max(1,Math.round(w/.65)))
      body=box(kind==='cabinet'?'#ddc7ae':'#f1eee6',0)+loop(n-1,i=>path(`M${w*(i+1)/n} 0v${h}`))
      break
    }
    case 'stairs':{
      const n=Math.min(40,Math.max(3,Math.round(h/.25)))
      body=box(paper,0)+loop(n-1,i=>path(`M0 ${h*(i+1)/n}h${w}`))+path(`M${w/2} ${h*.9}V${h*.1}m-.14 .19l.14 -.19 .14 .19`,'stroke="#243933" stroke-width=".04"')
      break
    }
    case 'shower': body=box(paper)+path(`M0 0L${w} ${h}M${w} 0L0 ${h}`)+`<circle cx="${w/2}" cy="${h/2}" r=".06" fill="#c0cdcb"/>`;break
    case 'sink':case 'tub':case 'toilet':body=(kind==='toilet'?rect(0,0,w,h*.3,paper,.06):box(paper)) +rect(.09*w,.14*h,.82*w,.76*h,kind==='toilet'?paper:'#e3eff1',.23)+`<circle cx="${w/2}" cy="${h*.32}" r=".04" fill="#a7b5af"/>`;break
    case 'tv':body=box('#455552',.02);break
    case 'car':body=box('#92b1b5',.3)+rect(w*.08,h*.24,w*.84,h*.59,'#547174',.15)+rect(w*.13,h*.35,w*.74,h*.35,'#92b1b5',.17);break
    default:body=box(oak,.1)+path(`M.08 ${h*.17}H${w-.08}`,'stroke="#b79672"')
  }
  return `<g transform="translate(${x+rw/2} ${y+rh/2}) rotate(${rotation}) translate(${-w/2} ${-h/2})">${body}</g>`
}

// Everything draw() writes into markup passes through these first: geometry becomes a
// finite number, ids become word characters, and names are escaped where they are shown.
// A plan can come from another person and room names from OCR or a model.
const num=v=>{const n=Number(v);return Number.isFinite(n)?n:0}
const nums=(v,n)=>Array.from({length:n},(_,i)=>num(Array.isArray(v)?v[i]:undefined))
const list=v=>Array.isArray(v)?v:[]
const text=v=>typeof v==='string'?v:String(v??'')
function clean(f){
  const walls=list(f.walls).map(w=>nums(w,5))
  return {...f,
    walls,
    parapets:list(f.parapets).filter(Number.isInteger),
    rooms:list(f.rooms).map(r=>({...r,name:text(r?.name),kind:text(r?.kind),rect:nums(r?.rect,4)})),
    items:list(f.items).map(i=>({...i,kind:text(i?.kind),rotation:num(i?.rotation),rect:nums(i?.rect,4)})),
    openings:list(f.openings).map(o=>({...o,kind:text(o?.kind),origin:text(o?.origin),
      wall:Number.isInteger(o?.wall)&&o.wall>=0&&o.wall<walls.length?o.wall:-1,width:num(o?.width),offset:num(o?.offset)})),
    source_box:f.source_box&&nums(f.source_box,4),
    px_per_m:f.px_per_m&&num(f.px_per_m)}
}

export function draw(svg,f,ui){
  f=clean(f)
  const width=num(ui.width||svg.clientWidth),height=num(ui.height||svg.clientHeight),narrow=width<=720
  const prefix=text(ui.patternPrefix).replace(/[^\w-]/g,'')
  const [x,y,w,h]=nums(ui.bounds,4),compact=ui.compact,zoom=num(ui.zoom),dx=num(ui.dx),dy=num(ui.dy)
  // The shape being drawn: {rect:[x,y,w,h]} or {line:[x1,y1,x2,y2]} in metres.
  const [s1,s2,s3,s4]=nums(ui.sketch?.rect||ui.sketch?.line,4)
  const sketch=ui.sketch?.rect?rect(s1,s2,s3,s4):ui.sketch?.line?path(`M${s1} ${s2}L${s3} ${s4}`):''
  const top=compact?12:narrow?51:69,bottom=compact?12:narrow?108:69,left=compact||narrow?0:56
  const scale=zoom*Math.min((width-left-(compact?24:narrow?64:134))/w,(height-top-bottom-(compact?12:narrow?48:72))/h)
  const tx=(width+left-w*scale)/2-x*scale+dx,ty=(height+top-bottom-h*scale)/2-y*scale+dy
  ui.camera={tx,ty,scale}
  const selected=(type,i)=>ui.selected?.type===type && ui.selected.index===i
  const group=(type,i,body)=>`<g data-type="${type}" data-index="${i}">${body}</g>`
  const highlight='#008a7c', edge='#2e413f'
  let content='',labels='',marks='',selection='',focus=''
  // Optional finish preview (request wizard): plank tones for wooden floors, one wall paint.
  // Only plain #rrggbb colours reach the markup.
  const tone=v=>typeof v==='string'&&/^#[0-9a-fA-F]{6}$/.test(v)?v:null
  const planks=Array.isArray(ui.look?.floor)?ui.look.floor.map(tone).filter(Boolean).slice(0,4):[]
  const paint=tone(ui.look?.walls)
  const wooden=kind=>planks.length&&!['bath','terrace','stairs'].includes(kind)
  if(ui.dims){
    const [ox,oy,ww,hh]=bbox(f)
    const ruler=(a,b,n,r)=>`<g transform="translate(${a} ${b}) rotate(${r})">`+
      path(`M0 0H${n} M0 -5v13m-4 -4 8 -8 M${n} -5v13m-4 -4 8 -8`,'fill="none" stroke="#7e918d"')+
      rect(n/2-35,-10,70,20,'#f6f6f1')+`<text y="4" x="${n/2}" font-size="12" font-weight="500" fill="#586865">${fmt(n/scale)} m</text></g>`
    const d=narrow?15:Math.max(21,scale*.32)
    if(ww*scale>90)marks+=ruler(tx+ox*scale,ty+oy*scale-d,ww*scale,0)
    if(hh*scale>90)marks+=ruler(tx+ox*scale-d,ty+(oy+hh)*scale,hh*scale,-90)
  }
  const href=mediaURL(ui.url)
  if(ui.source && href && f.source_box && f.px_per_m){
    const [sx,sy,sw,sh]=f.source_box
    content+=`<g transform="scale(${1/f.px_per_m})"><clipPath id="${prefix}panel">${rect(-.4*f.px_per_m,-.4*f.px_per_m,sw+.8*f.px_per_m,sh+.8*f.px_per_m,'black')}</clipPath><image href="${escape(href)}" clip-path="url(#${prefix}panel)" x="${-sx}" y="${-sy}" opacity=".82" pointer-events="none"/></g>`
  }
  if(ui.lower && ui.underlay){
    for(const [a,b,c,d,t] of list(ui.underlay.walls).map(w=>nums(w,5))){
      content+=path(`M${a} ${b}L${c} ${d}`,`stroke="#b45334" stroke-opacity=".6" stroke-width="${t}" stroke-dasharray=".16 .08" pointer-events="none"`)
    }
  }
  const overlay=(ui.source && href && f.source_box)||(ui.lower && ui.underlay)
  const areas=new Map()
  f.rooms.forEach(({name,rect:[,,w,h]},i)=>{
    const part=areas.get(name)||{sum:0,index:i,max:0}
    part.sum+=w*h
    if(part.max<w*h){part.index=i;part.max=w*h}
    areas.set(name,part)
  })
  f.rooms.forEach(({rect:[a,b,c,d],kind,name},i)=>{
    const fill=wooden(kind)?'url(#'+prefix+'planks)':surfaces[kind]||'#f1ede5'
    content+=group('rooms',i,rect(a,b,c,d,fill,0,`fill-opacity="${overlay?.28:1}" stroke="#c4bfb3" stroke-width=".015"`)+rect(a,b,c,d,'url(#'+prefix+(kind==='bath'?'tile':'wood')+')',0,'pointer-events="none"'))
    if(selected('rooms',i)) selection+=rect(a,b,c,d,highlight,0,'fill-opacity=".12"')
    // Optional review cues: flagged rooms get a warm hatch, marked rooms a teal fill and outline.
    if(ui.flagged?.includes(i)) content+=rect(a,b,c,d,'url(#'+prefix+'flag)',0,`stroke="#bf6f2c" stroke-width="${1.3/scale}" stroke-dasharray="${5/scale} ${3.5/scale}" pointer-events="none"`)
    if(ui.marked?.includes(i)){
      content+=rect(a,b,c,d,highlight,0,'fill-opacity=".2" pointer-events="none"')
      focus+=rect(a,b,c,d)
    }
    if(!ui.labels || c*scale<38 || d*scale<21 || areas.get(name).index!==i) return
    if(ui.flagged?.includes(i)&&c*scale<65){
      const id=name.match(/^Oda (\d+)$/)?.[1]||'?'
      labels+=`<g transform="translate(${tx+(a+c/2)*scale} ${ty+(b+d/2)*scale})"><circle r="10" fill="${ui.marked?.includes(i)?highlight:'#a45822'}"/><text y="4" font-weight="600" font-size="11" fill="white">${id}</text></g>`
      return
    }
    const font=Math.max(9,Math.min(14,scale*.36)), area=d*scale>font*3.2 && c*scale>55
    const label=roomName({kind,name})
    const max=Math.floor((c*scale-8)/font/.58)
    const text=label.length>max?label.slice(0,max-1)+'…':label
    const bw=Math.min(c*scale-3,Math.max(area?60:25,text.length*font*.61+12)), bh=area?font*2.8:font*1.55
    labels+=`<g transform="translate(${tx+(a+c/2)*scale} ${ty+(b+d/2)*scale})" font-size="${font}">`+
      rect(-bw/2,-bh/2,bw,bh,'#fffdf5',5,'opacity=".82"')+
      `<text y="${area?-2:font*.35}" font-weight="600" fill="#293d3a">${escape(text)}</text>`+
      (area?`<text y="${font*.94}" font-size="${font*.86}" fill="#54645f">${fmt(areas.get(name).sum)} m²</text>`:'')+'</g>'
  })
  content+='<g fill="none" stroke="#706e60" stroke-width=".024" stroke-linejoin="round">'
  for(const rug of [true,false])f.items.forEach((item,i)=>{
    if((item.kind==='rug')!==rug)return
    content+=group('items',i,motif(item))
    if(selected('items',i))selection+=rect(...item.rect,'none',.04)
  })
  content+='</g>'
  f.walls.forEach(([a,b,c,d,t],i)=>{
    const line=`M${a} ${b}L${c} ${d}`
    const color=f.parapets?.includes(i)?'#72817c':edge
    // A chosen paint shows as the wall's core between its dark faces.
    const core=paint&&!f.parapets?.includes(i)&&!selected('walls',i)?path(line,`stroke="${paint}" stroke-linecap="square" stroke-width="${t*.62}" pointer-events="none"`):''
    content+=group('walls',i,path(line,`stroke="${selected('walls',i)?highlight:color}" stroke-linecap="square" stroke-width="${t}"`)+core+path(line,`stroke="transparent" stroke-width="${Math.max(t,9/scale)}"`))
  })
  f.openings.forEach(({wall,kind,width:u,offset,origin},i)=>{
    if(wall<0)return
    const [a,b,c,d,t]=f.walls[wall],col=selected('openings',i)?highlight:origin==='concept'?'#a3460c':edge
    const transform=`translate(${a} ${b}) rotate(${Math.atan2(d-b,c-a)*180/Math.PI}) translate(${offset-u/2} 0)`
    let body=rect(0,-t/2-.01,u,t+.02,origin==='concept'?'#ed9251':paper)
    if(kind==='door')body+=path(`M0 0v${u}A${u} ${u} 0 0 0 ${u} 0`,'fill="none"')+path(`M0 0v${u}`,'stroke-width=".055"')
    if(kind==='window')body+=rect(0,-t*.35,u,t*.7,origin==='concept'?'#ed9251':'#cce8e9')+path(`M0 0h${u}`)
    content+=group('openings',i,`<g transform="${transform}" stroke="${col}" stroke-width=".022">${body}${rect(0,-.15,u,.3,'transparent',0,'stroke="none"')}</g>`)
    if(selected('openings',i))selection+=rect(0,-t/2,u,t,'none',0,`transform="${transform}"`)
  })
  selection+=sketch
  svg.innerHTML=`<defs>
    <pattern id="${prefix}wood" width="2.4" height=".46" patternUnits="userSpaceOnUse"><path d="M0 0h2.4M0 .23h2.4M0 0v.23M1.2 .23v.23" stroke="#946626" opacity=".115" stroke-width=".015"/></pattern>
    <pattern id="${prefix}tile" width=".45" height=".45" patternUnits="userSpaceOnUse"><path d="M0 .45V0h.45" fill="none" stroke="#6a939b" opacity=".22" stroke-width=".025"/></pattern>
    <pattern id="${prefix}planks" width="2.4" height="${planks.length*.23||.23}" patternUnits="userSpaceOnUse">${planks.map((c,k)=>rect(0,k*.23,2.4,.23,c)).join('')}</pattern>
    <pattern id="${prefix}flag" width=".3" height=".3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V.3" stroke="#c47a3a" opacity=".42" stroke-width=".045"/></pattern>
  </defs><g transform="translate(${tx} ${ty}) scale(${scale})">${content}
  <g pointer-events="none" fill="none" stroke="${highlight}" stroke-width="${2.2/scale}">${selection}</g>${focus?`
  <g pointer-events="none" fill="none" stroke-linejoin="round"><g stroke="#fffdf8" stroke-width="${6/scale}" opacity=".9">${focus}</g><g stroke="#0b5f55" stroke-width="${2.6/scale}">${focus}</g></g>`:''}</g>
  <g text-anchor="middle" pointer-events="none">${marks}${labels}</g>`
}

export const straightenedLabel=()=>t('plan.the.drawing.looks.like')
// The picture the server straightened, as a file that takes the place of the chosen one.
export function straightened(answer,file){
  if(!answer?.image)return file
  const bytes=Uint8Array.from(atob(answer.image),c=>c.charCodeAt(0))
  return new File([bytes],file.name.replace(/\.\w+$/,'')+'.png',{type:'image/png'})
}
