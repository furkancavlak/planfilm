import {t} from './lang.js'
import {mapPanel} from './osm.js'
import {draw,bbox,fmt,decimal,typed} from './plan.js'
// The plot under the house (the plan's site.plot). A file is read by the local server and comes
// back as a shape in metres round its own middle; no map coordinate reaches this page. All
// points are plan metres: x to the right, y down the sheet. Heights may be a surveyor's own;
// the plan only gets how far each corner lies above or below the garden.

// ---------------------------------------------------------------- shapes, without a page
const NORMALS=[[0,1],[1,0],[0,-1],[-1,0]] // outward normal of the front, as in shared/orient.py
export const directions=front=>{
  const [x,y]=NORMALS[front]||NORMALS[0]
  return {front:[x,y],left:[-y,x],back:[-x,-y],right:[y,-x]}
}
const sides=ring=>ring.map((p,i)=>[p,ring[(i+1)%ring.length]])
export const area=ring=>sides(ring).reduce((sum,[a,b])=>sum+a[0]*b[1]-b[0]*a[1],0)/2
export const lengths=ring=>sides(ring).map(([a,b])=>Math.hypot(b[0]-a[0],b[1]-a[1]))
const span=(points,k)=>[Math.min(...points.map(p=>p[k])),Math.max(...points.map(p=>p[k]))]
const middle=points=>[0,1].map(k=>span(points,k).reduce((a,b)=>a+b)/2)
export const move=(ring,[x,y])=>ring.map(p=>[p[0]+x,p[1]+y])
export function turn(ring,degrees){
  const a=degrees*Math.PI/180,c=Math.cos(a),s=Math.sin(a)
  return ring.map(([x,y])=>[x*c-y*s,x*s+y*c])
}
// Degrees that turn a side of the outline until it lies straight across the front.
export function facing(ring,side,front){
  const [a,b]=sides(ring)[side],sign=area(ring)>0?1:-1
  const out=Math.atan2(-(b[0]-a[0])*sign,(b[1]-a[1])*sign),[x,y]=directions(front).front
  const d=(Math.atan2(y,x)-out)*180/Math.PI
  return d-360*Math.round(d/360)
}
// Shortest way from the rooms to the outline in one direction; negative where a room is over it.
export function distance(ring,rects,[dx,dy]){
  const across=([x,y])=>x*dy-y*dx,along=([x,y])=>x*dx+y*dy
  let least=Infinity
  for(const [x,y,w,h] of rects){
    const box=[[x,y],[x+w,y+h]],[lo,hi]=span(box.map(p=>[across(p)]),0),[near,far]=span(box.map(p=>[along(p)]),0)
    for(const [a,b] of sides(ring)){
      const u=across(a),v=across(b)
      if(Math.max(u,v)<=lo||Math.min(u,v)>=hi)continue
      for(const edge of [Math.min(Math.max(u,lo),hi),Math.min(Math.max(v,lo),hi)]){
        const at=u===v?along(a):along(a)+(along(b)-along(a))*(edge-u)/(v-u)
        if(at>(near+far)/2)least=Math.min(least,at-far)
      }
    }
  }
  return least
}
export const around=(ring,rects,front)=>Object.fromEntries(
  Object.entries(directions(front)).map(([k,d])=>[k,distance(ring,rects,d)]))
const within=(ring,[x,y])=>sides(ring).reduce((hit,[a,b])=>
  (a[1]>y)!==(b[1]>y)&&x<(a[0]-b[0])*(y-b[1])/(a[1]-b[1])+b[0]?!hit:hit,false)
// Whether every room stands on the plot; a wall may touch the outline.
export function holds(ring,rects){
  const by=.005
  return rects.every(([x,y,w,h])=>{
    const lo=[x+by,y+by],hi=[x+w-by,y+h-by]
    if(![lo,[hi[0],lo[1]],hi,[lo[0],hi[1]]].every(p=>within(ring,p)))return false
    // No side of the outline runs through the room, as at a corner that points inwards.
    return sides(ring).every(([a,b])=>{
      let from=0,to=1
      for(const k of [0,1]){
        const step=b[k]-a[k]
        if(Math.abs(step)<1e-9){if(a[k]<=lo[k]||a[k]>=hi[k])return true;continue}
        const [u,v]=[(lo[k]-a[k])/step,(hi[k]-a[k])/step]
        from=Math.max(from,Math.min(u,v));to=Math.min(to,Math.max(u,v))
      }
      return from>=to
    })
  })
}
// Moves the outline until the house stands these metres from the front and the left.
export function place(ring,rects,front,want){
  const to=directions(front)
  for(let i=0;i<12;i++)for(const k of ['front','left']){
    const by=want[k]-distance(ring,rects,to[k])
    if(Number.isFinite(by))ring=move(ring,to[k].map(v=>v*by))
  }
  return ring
}
// Four measured sides, the street at the bottom. The diagonal runs from the front left to the
// back right corner; without it the front right corner is square. Null when they cannot meet.
export function fromSides({front,right,back,left,diagonal}){
  const long=diagonal??Math.hypot(front,right)
  if(![front,right,back,left,long].every(v=>v>0&&v<1000))return null
  const corner=(near,far,side)=>{
    const u=(near*near-far*far+long*long)/(2*long),v=near*near-u*u
    return v>1e-6?[u,side*Math.sqrt(v)]:null
  }
  const a=corner(front,right,1),b=corner(left,back,-1)
  if(!a||!b)return null
  const ring=turn([[0,0],a,[long,0],b],-Math.atan2(a[1],a[0])*180/Math.PI)
  return move(ring,middle(ring).map(v=>-v))
}

// ---------------------------------------------------------------- the choice in the editor
const shown=(v,digits=2)=>fmt(Math.round(v*10**digits)/10**digits)
const HEIGHT=1.2
export function plotState(site,level,front=0){
  const own=site?.plot,state={front,level,rects:level.rooms.length?level.rooms.map(r=>r.rect):[bbox(level)],wall:own?.wall??HEIGHT,
    ring:null,base:null,side:0,turn:0,heights:[],ground:0,outlines:null,form:{},busy:false,error:'',changed:false}
  if(own){
    state.hasMap=!!(site.around?.source||site.around?.houses||site.around?.roads)
    state.osm=site.around?.source==='osm'
    const at=middle(own.corners)
    state.base=move(own.corners,at.map(v=>-v))
    state.ring=own.corners.map(p=>[...p])
    state.heights=own.heights?[...own.heights]:[]
    const turns=state.base.map((_,i)=>facing(state.base,i,front))
    state.side=turns.reduce((best,v,i)=>Math.abs(v)<Math.abs(turns[best])?i:best,0)
    state.turn=-turns[state.side]
  }
  return state
}
export function take(state,ring,side,heights){
  state.map=null
  state.base=ring
  state.heights=heights?[...heights]:[]
  // Until the owner says how high the garden lies, it takes as much ground as it gives.
  state.ground=heights?Math.round(heights.reduce((a,b)=>a+b)/heights.length*10)/10:0
  // The longest side is the first guess for the street of an outline from a file.
  state.side=side??lengths(ring).reduce((best,v,i,all)=>v>all[best]?i:best,0)
  state.turn=0;state.ring=null;state.changed=true
  settle(state)
}
// Turns the outline as chosen; a new one starts with the house in its middle, towards the street.
export function settle(state,keep){
  const {rects,front}=state,turned=turn(state.base,facing(state.base,state.side,front)+state.turn)
  const [x,y]=middle(rects.flatMap(([a,b,w,h])=>[[a,b],[a+w,b+h]])),[u,v]=middle(turned)
  const ring=move(turned,[x-u,y-v]),free=around(ring,rects,front)
  const best={front:Math.min(5,(free.front+free.back)/2),left:(free.left+free.right)/2}
  const usual=Object.values(best).every(Number.isFinite)?place(ring,rects,front,best):ring
  if(keep&&Object.values(keep).every(Number.isFinite))state.ring=place(usual,rects,front,keep)
  else state.ring=holds(usual,rects)?usual:roomy(ring,rects,usual)
}
// The spot nearest to the usual one where the house fits, for a plot with a corner cut out of it.
function roomy(ring,rects,usual){
  const [w,h]=[0,1].map(k=>{const [a,b]=span(ring,k);return b-a}),step=Math.max(.5,w/60,h/60)
  let best=usual,least=Infinity
  for(let dx=-w/2;dx<=w/2;dx+=step)for(let dy=-h/2;dy<=h/2;dy+=step){
    const next=move(ring,[dx,dy]),far=Math.hypot(next[0][0]-usual[0][0],next[0][1]-usual[0][1])
    if(far<least&&holds(next,rects)){best=next;least=far}
  }
  return best
}
// Heights of the corners above the garden, null while one is missing or on level land.
export function slope(state){
  const own=state.ring?.map((_,i)=>state.heights[i])||[]
  if(!own.length||!own.every(Number.isFinite))return null
  const by=own.map(v=>Math.round((v-state.ground)*100)/100+0)
  return by.some(v=>v)?by:null
}
// Some corners have a height and others do not.
export const partly=state=>!!state.ring&&state.heights.some(Number.isFinite)&&!state.ring.every((_,i)=>Number.isFinite(state.heights[i]))
export const plotSite=state=>state.ring&&{corners:state.ring.map(p=>p.map(v=>Math.round(v*1000)/1000)),wall:state.wall,
  ...(slope(state)&&{heights:slope(state)})}
// The neighbours and roads (site.around) after the plot under the house was moved or turned: they
// go with it. Null for a plot of another shape, or none: then they belong to another place.
export function follow(near,before,after){
  if(!near||!before||before.length!==after?.length)return null
  const long=lengths(before),now=lengths(after)
  if(long.some((v,i)=>Math.abs(v-now[i])>.02))return null
  const way=ring=>Math.atan2(ring[1][1]-ring[0][1],ring[1][0]-ring[0][0]),by=way(after)-way(before)
  const put=points=>points.map(([x,y])=>{
    const u=x-before[0][0],v=y-before[0][1],c=Math.cos(by),s=Math.sin(by)
    return [after[0][0]+u*c-v*s,after[0][1]+u*s+v*c].map(n=>Math.round(n*1000)/1000)
  })
  if(put(before).some((p,i)=>Math.hypot(p[0]-after[i][0],p[1]-after[i][1])>.05))return null
  return {...near,...(near.houses&&{houses:near.houses.map(h=>({...h,corners:put(h.corners)}))}),
    ...(near.roads&&{roads:near.roads.map(r=>({...r,line:put(r.line)}))}),
    ...(near.view&&{view:near.view.map(v=>({...v,...Object.fromEntries(['from','to'].map(k=>[k,Math.round((((v[k]+by*180/Math.PI)%360)+360)%360*10)/10]))}))})}
}
export function plotText(state){
  if(!state.ring)return t('design.plot.none')
  return !holds(state.ring,state.rects)?t('design.plot.over'):t('design.plot.fits',{area:shown(Math.abs(area(state.ring)),0)})
}

export function paintPlot(box,state,{changed,upload,readMap,disabled=()=>false}){
  // Typed values change what is on the page without building it anew: a click that ends the
  // typing still finds its button.
  const fresh=[]
  const again=focus=>{
    paintPlot(box,state,{changed,upload,readMap,disabled})
    if(focus)document.getElementById(focus)?.focus({preventScroll:focus!=='osm-map'})
    changed()
  }
  const refresh=()=>{fresh.forEach(fn=>fn());changed()}
  const make=(tag,text,cls)=>{
    const el=document.createElement(tag)
    if(text!=null)el.textContent=text
    if(cls)el.className=cls
    return el
  }
  function field(id,label,read,pick){
    const row=make('label',label),input=make('input'),show=()=>{input.value=read()??''}
    input.id='plot-'+id;input.type='text';input.inputMode='decimal';input.autocomplete='off'
    input.disabled=disabled()
    input.onchange=()=>{pick(decimal(input.value),input.value);refresh()}
    show();fresh.push(show)
    row.append(input)
    return row
  }
  function button(label,act){
    const el=make('button',label,'plain')
    el.type='button';el.disabled=disabled()||state.busy;el.onclick=act
    return el
  }
  function choice(id,label,options,value,pick){
    const row=make('label',label),el=make('select')
    el.id='plot-'+id;el.disabled=disabled()||state.busy
    el.append(...options.map((text,i)=>new Option(text,i)))
    el.value=String(value);el.onchange=()=>pick(Number(el.value))
    row.append(el)
    return row
  }
  const act=(fn,focus)=>{state.error='';state.changed=true;fn();again(focus)}
  const edit=fn=>{state.error='';state.changed=true;fn()}
  async function open(picked,unit,focus){
    state.busy=true;state.error='';again()
    try{
      if(picked.size>10e6)throw new Error(t('design.plot.large'))
      const read=await upload(picked,unit)
      Object.assign(state,{outlines:read.outlines,more:read.more,unit:read.unit,file:picked})
      take(state,read.outlines[0].corners,undefined,read.outlines[0].heights)
    }catch(e){state.error=e.message}
    state.busy=false
    if(box.isConnected)again(focus)
  }

  const source=make('div',null,'plot-source'),file=make('input')
  file.id='plot-file';file.type='file';file.accept='.kml,.geojson,.json,.dxf';file.disabled=disabled()||state.busy
  file.onchange=()=>file.files[0]&&open(file.files[0],null,'plot-file')
  const load=make('label',t('design.plot.file'))
  load.append(file)
  if(state.outlines)load.append(make('small',t('design.plot.loaded',{file:state.file.name})))
  source.append(load)
  // A drawing does not always say what its lengths are, so what was taken can be changed.
  if(state.outlines&&state.unit){
    const names={m:t('design.plot.unit.m'),cm:t('design.plot.unit.cm'),mm:t('design.plot.unit.mm'),
      ft:t('design.plot.unit.ft'),in:t('design.plot.unit.in')}
    const units=['m','cm','mm',...['ft','in'].filter(k=>k===state.unit)]
    source.append(choice('unit',t('design.plot.unit'),units.map(k=>names[k]),units.indexOf(state.unit),
      i=>open(state.file,units[i],'plot-unit')))
  }
  if(state.outlines?.length>1)source.append(choice('outline',t('design.plot.outline'),
    state.outlines.map((o,i)=>i+1+' · '+shown(o.area,0)+' m²'+(o.layer?' · '+o.layer:'')),state.outlines.findIndex(o=>o.corners===state.base),
    i=>act(()=>take(state,state.outlines[i].corners,undefined,state.outlines[i].heights),'plot-outline')))
  if(state.outlines&&state.more)source.append(make('p',t('design.plot.more',{count:state.outlines.length,more:state.more})))
  const measured=make('details'),grid=make('div',null,'plot-fields')
  measured.open=!!state.open
  measured.ontoggle=()=>{state.open=measured.open}
  measured.append(make('summary',t('design.plot.type.sides')),make('p',t('design.plot.type.help')),grid)
  for(const [k,label] of [['front',t('design.plot.front')],['right',t('design.plot.right')],['back',t('design.plot.back')],
    ['left',t('design.plot.left')],['diagonal',t('design.plot.diagonal')]])
    grid.append(field(k,label,()=>state.form[k],(v,text)=>{state.form[k]=text}))
  grid.append(button(t('design.plot.draw'),()=>{
    const values={}
    for(const [k,v] of Object.entries(state.form))if(v.trim())values[k]=decimal(v)
    const ring=fromSides(values)
    if(!ring){state.error=t('design.plot.sides.do.not');return again()}
    // The first side of the ring is the front.
    act(()=>{state.outlines=null;take(state,ring,0)})
  }))
  source.append(measured)

  const parts=[source],wrong=make('p',null,'danger'),warn=()=>{wrong.textContent=state.error;wrong.hidden=!state.error}
  warn();fresh.push(warn)
  parts.push(wrong)
  if(state.ring){
    const free=()=>around(state.ring,state.rects,state.front)
    const value=v=>Number.isFinite(v)?typed(Math.round(v*100)/100):''
    const holder=make('div'),paint=()=>{
      const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
      svg.id='plotMap'
      svg.setAttribute('role','img')
      svg.setAttribute('aria-label',t('design.plot.map'))
      holder.replaceChildren(svg)
      map(svg,state,refresh,disabled)
    }
    const where=make('div',null,'plot-fields')
    const put=(k,v)=>{
      if(!Number.isFinite(v))return
      edit(()=>{
        // From beside the plot there is no distance to keep, so the house goes back on it first.
        if(!Object.values(free()).every(Number.isFinite))settle(state)
        const now=free()
        state.ring=place(state.ring,state.rects,state.front,{front:now.front,left:now.left,[k]:v})
      })
    }
    where.append(
      choice('side',t('design.plot.street.side'),lengths(state.base).map((v,i)=>i+1+' · '+shown(v)+' m'),state.side,
        i=>act(()=>{state.side=i;state.turn=0;settle(state)},'plot-side')),
      field('from-front',t('design.plot.from.front'),()=>value(free().front),v=>put('front',v)),
      field('from-left',t('design.plot.from.left'),()=>value(free().left),v=>put('left',v)),
      field('turn',t('design.plot.turn'),()=>typed(Math.round(state.turn*10)/10),v=>{
        if(Math.abs(v)<=180)edit(()=>{const {front,left}=free();state.turn=v;settle(state,{front,left})})
      }),
      field('wall',t('design.plot.wall'),()=>typed(state.wall),v=>{
        if(v===0||v>=.3&&v<=3)edit(()=>{state.wall=v})
      }),
      button(t('design.plot.remove'),()=>act(()=>{state.map=state.ring=state.base=state.outlines=null},'plot-file')))
    const relief=make('div',null,'plot-source'),land=make('details'),steps=make('div',null,'plot-fields'),lack=make('p',t('design.plot.heights.partly'),'danger')
    land.open=state.slope??state.heights.length>0
    land.ontoggle=()=>{if(state.slope!==land.open){state.slope=land.open;paint()}}
    relief.append(land)
    land.append(make('summary',t('design.plot.slope')),make('p',t('design.plot.slope.help')),steps,lack)
    steps.append(field('ground',t('design.plot.ground'),()=>typed(state.ground),v=>{
      if(Number.isFinite(v)&&Math.abs(v)<10000)edit(()=>{state.ground=v})
    }))
    state.ring.forEach((_,i)=>steps.append(field('height-'+i,t('design.plot.corner',{number:i+1}),
      ()=>Number.isFinite(state.heights[i])?typed(state.heights[i]):'',(v,text)=>{
        if(!text.trim())edit(()=>{state.heights[i]=null})
        else if(Number.isFinite(v)&&Math.abs(v)<10000)edit(()=>{state.heights[i]=v})
      })))
    const miss=()=>{lack.hidden=!partly(state)}
    miss();fresh.push(miss)
    parts.push(holder,where,relief)
    fresh.push(paint)
    const panel=make('div',null,'plot-source osm-panel')
    const redraw=mapPanel(panel,state,{make,button,again,disabled,readMap,open:()=>box.isConnected})
    if(redraw)fresh.push(redraw)
    parts.push(panel)
    box.replaceChildren(...parts,make('p',t('design.plot.note'),'garden-note'))
    return paint()
  }
  box.replaceChildren(...parts,make('p',t('design.plot.note'),'garden-note'))
}

function map(svg,state,done,disabled){
  const NS='http://www.w3.org/2000/svg',[a,b,w,h]=bbox(state.level)
  const all=[...state.ring,[a,b],[a+w,b+h]],[x0,x1]=span(all,0),[y0,y1]=span(all,1),bounds=[x0,y0,x1-x0,y1-y0]
  const opts={zoom:1,dx:0,dy:0,bounds,width:1000,height:600,labels:false,patternPrefix:'plot-'}
  draw(svg,state.level,opts)
  const {tx,ty,scale:s}=opts.camera
  svg.setAttribute('viewBox',[tx+x0*s-90,ty+y0*s-40,(x1-x0)*s+180,(y1-y0)*s+80].join(' '))
  const layer=document.createElementNS(NS,'g')
  const add=(tag,values,text)=>{
    const el=document.createElementNS(NS,tag)
    for(const [k,v] of Object.entries(values))el.setAttribute(k,v)
    if(text)el.textContent=text
    layer.append(el)
  }
  const at=p=>[tx+p[0]*s,ty+p[1]*s],[cx,cy]=at(middle(state.ring)),long=lengths(state.ring)
  add('polygon',{class:'plot-area',points:state.ring.map(p=>at(p).join(',')).join(' ')})
  sides(state.ring).forEach(([p,q],i)=>{
    const [u,v]=at(p),[m,n]=at(q),street=i===state.side
    add('line',{x1:u,y1:v,x2:m,y2:n,class:street?'plot-street':'plot-side'})
    const mx=(u+m)/2,my=(v+n)/2,out=Math.hypot(mx-cx,my-cy)||1
    add('text',{x:mx+(mx-cx)/out*(street?60:44),y:my+(my-cy)/out*22,'text-anchor':'middle','dominant-baseline':'middle'},
      shown(long[i])+' m'+(street?' · '+t('design.plot.street'):''))
  })
  // The numbers the heights are typed by.
  if(state.slope??state.heights.length>0)state.ring.forEach((p,i)=>{
    const [u,v]=at(p),out=Math.hypot(u-cx,v-cy)||1
    add('text',{x:u+(u-cx)/out*26,y:v+(v-cy)/out*20,class:'plot-corner','text-anchor':'middle','dominant-baseline':'middle'},String(i+1))
  })
  svg.append(layer)
  svg.onpointerdown=e=>{
    if(disabled()||e.button)return
    const k=1/(svg.getScreenCTM().a*s),from=[e.clientX,e.clientY],ring=state.ring
    let by=[0,0]
    svg.setPointerCapture(e.pointerId)
    svg.onpointermove=e=>{
      by=[(e.clientX-from[0])*k,(e.clientY-from[1])*k]
      layer.setAttribute('transform','translate('+by.map(v=>v*s).join(' ')+')')
    }
    svg.onpointerup=svg.onpointercancel=e=>{
      svg.onpointermove=svg.onpointerup=svg.onpointercancel=null
      if(e.type==='pointercancel'||Math.hypot(...by)<.02)return layer.removeAttribute('transform')
      state.ring=move(ring,by);state.changed=true;done()
    }
  }
}
