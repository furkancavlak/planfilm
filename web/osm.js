import {t} from './lang.js'
import {decimal,typed} from './plan.js'

const metres=v=>(Math.round(v*10)/10+0).toFixed(1)
// Match the clockwise plot turn and the bounding-box centre in landscape/osm_place.py.
export function onMap(ring,{at,turn}){
  const a=turn*Math.PI/180,c=Math.cos(a),s=Math.sin(a)
  const [x,y]=[0,1].map(k=>{
    const axis=ring.map(p=>p[k])
    return (Math.min(...axis)+Math.max(...axis))/2
  })
  return ring.map(([u,v])=>[at[0]+(u-x)*c-(v-y)*s,at[1]+(u-x)*s+(v-y)*c])
}
export function overlaps(ring,house){
  const edges=points=>points.map((p,i)=>[p,points[(i+1)%points.length]])
  const side=([x,y],[u,v],[a,b])=>(u-x)*(b-y)-(v-y)*(a-x)
  const touches=([a,b],[c,d])=>{
    for(const k of [0,1])if(Math.max(a[k],b[k])<Math.min(c[k],d[k])||Math.max(c[k],d[k])<Math.min(a[k],b[k]))return false
    return side(a,b,c)*side(a,b,d)<=0&&side(c,d,a)*side(c,d,b)<=0
  }
  const inside=(lines,[x,y])=>lines.reduce((hit,[[a,b],[u,v]])=>
    (b>y)!==(v>y)&&x<(u-a)*(y-b)/(v-b)+a?!hit:hit,false)
  const one=edges(ring),two=edges(house)
  return inside(one,house[0])||inside(two,ring[0])||one.some(a=>two.some(b=>touches(a,b)))
}

// Keep the distant view when replacing or clearing the nearby streets.
export async function applyMap(site,state,place){
  const view=site.around?.view
  let report
  if(state.map){
    const {data,at,turn}=state.map
    const {around,omitted}=await place({map:data,plot:site.plot,at,turn})
    site.around=around
    report=t('design.osm.result',{houses:around.houses.length,roads:around.roads.length,
      lost:omitted.houses,skipped:omitted.roads})
  }else delete site.around
  if(view)site.around={...site.around,view}
  return report
}

export function mapPanel(box,state,{make,button,again,disabled,readMap,open}){
  const file=make('input'),load=button(t('design.osm.load'),()=>file.click())
  file.type='file';file.hidden=true;file.accept='.osm,.osm.gz,.gz'
  load.id='osm-load'
  file.onchange=async()=>{
    const picked=file.files[0]
    file.value=''
    if(!picked)return
    state.busy=true;state.error='';again()
    try{
      if(picked.size>10e6)throw new Error(t('design.osm.large'))
      const data=await readMap(picked)
      if(!data.houses.length&&!data.roads.length)throw new Error(t('design.osm.empty',data.omitted))
      state.map={data,at:[0,0],turn:0}
      state.removeMap=false
    }catch(e){state.error=e.message}
    state.busy=false
    // again() has drawn a new panel in place of this one: ask for the page around them.
    if(open())again(state.map?'osm-map':'osm-load')
  }
  box.append(load,file,make('p',t('design.osm.help')))
  const remove=button(t('design.osm.remove'),()=>{
    state.map=null;state.removeMap=true;state.changed=true;state.error=''
    again('osm-load')
  })
  if(!state.map){
    if(!state.removeMap&&state.hasMap){
      if(state.osm)box.append(make('small',t('design.osm.credit')))
      box.append(remove)
    }
    return
  }
  const model=state.map,{houses,roads}=model.data
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.id='osm-map'
  svg.setAttribute('tabindex','0')
  svg.setAttribute('role','application')
  svg.setAttribute('aria-label',t('design.osm.move'))
  const draw=(tag,attrs)=>{
    const el=document.createElementNS(svg.namespaceURI,tag)
    for(const [key,value] of Object.entries(attrs))el.setAttribute(key,value)
    svg.append(el)
    return el
  }
  let size=20
  const extent=points=>{
    for(const [x,y] of points)size=Math.max(size,Math.abs(x),Math.abs(y))
  }
  extent(onMap(state.ring,{at:[0,0],turn:0}))
  for(const road of roads){
    extent(road.line)
    draw('polyline',{points:road.line.join(' '),class:'osm-road','stroke-width':road.width+2*road.pavement})
  }
  const homes=houses.map(({corners})=>{
    extent(corners)
    return draw('polygon',{points:corners.join(' ')})
  })
  size*=1.08
  svg.setAttribute('viewBox',[-size,-size,size*2,size*2].join(' '))
  const outline=draw('polygon',{class:'osm-plot'}),legend=make('p')
  legend.setAttribute('aria-live','polite')
  const update=()=>{
    const ring=onMap(state.ring,model)
    outline.setAttribute('points',ring.join(' '))
    let count=0
    homes.forEach((el,i)=>{
      const gone=overlaps(ring,houses[i].corners)
      if(gone)count++
      el.setAttribute('class',gone?'osm-gone':'osm-house')
    })
    legend.textContent=t('design.osm.gone',{count,x:metres(model.at[0]),y:metres(model.at[1])})
  }
  const blocked=()=>disabled()||state.busy
  const move=(x,y)=>{
    model.at=[x,y].map(n=>Math.max(-size,Math.min(size,n)))
    update()
  }
  svg.onkeydown=e=>{
    const step=e.shiftKey?5:.5
    const by={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,-step],ArrowDown:[0,step]}[e.key]
    if(!by||blocked())return
    e.preventDefault();e.stopPropagation()
    move(model.at[0]+by[0],model.at[1]+by[1])
  }
  svg.onpointerdown=e=>{
    if(e.button||blocked())return
    const scale=svg.getScreenCTM().a,[x,y]=model.at
    svg.setPointerCapture(e.pointerId)
    svg.onpointermove=p=>{
      if(p.pointerId===e.pointerId&&!blocked())move(x+(p.clientX-e.clientX)/scale,y+(p.clientY-e.clientY)/scale)
    }
    svg.onpointerup=svg.onpointercancel=()=>{svg.onpointermove=null}
  }
  const row=make('div',null,'plot-fields'),number=make('input'),slider=make('input')
  number.type='text';number.inputMode='decimal';slider.type='range'
  const sync=()=>{number.value=typed(model.turn);slider.value=model.turn}
  for(const el of [number,slider]){
    el.min=-180;el.max=180;el.step=.1;el.disabled=blocked()
    el.oninput=()=>{
      const degrees=decimal(el.value)
      if(!(Math.abs(degrees)<=180))return
      model.turn=degrees
      if(el===slider)number.value=typed(degrees)
      else slider.value=degrees
      update()
    }
    el.onchange=sync
    const label=make('label',t('design.plot.turn'))
    label.append(el);row.append(label)
  }
  sync()
  box.append(make('p',t('design.osm.move')),svg,legend,row,make('small',t('design.osm.credit')),remove)
  update()
  return update
}
