import {t} from './lang.js'
import {bbox,roomName} from './plan.js'
const svgNS='http://www.w3.org/2000/svg'
export const px=n=>Math.round(n*10)/10
function svgNode(tag,attrs={}){
  const node=document.createElementNS(svgNS,tag)
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value))
  return node
}
function planPoint(p){
  const x=Array.isArray(p)?p[0]:p?.x,y=Array.isArray(p)?p[1]:p?.y
  return Number.isFinite(x)&&Number.isFinite(y)?[x,y]:null
}
// A path vertex that names an upper floor, or sits at storey height, is not on the ground plan.
const upperPoint=p=>Array.isArray(p)?Number.isFinite(p[2])&&p[2]>2.4:Number.isInteger(p?.floor)&&p.floor!==0
export function groundRoute(source){
  const tour=source.tour,ground=source.floors[0]
  if(!tour||typeof tour!=='object'||!ground)return null
  const [bx,by,bw,bh]=bbox(ground),pad=3
  const near=([x,y])=>x>=bx-pad&&x<=bx+bw+pad&&y>=by-pad&&y<=by+bh+pad
  const lines=[]
  let run=[]
  for(const p of Array.isArray(tour.path)?tour.path.slice(0,5000):[]){
    const point=planPoint(p)
    if(point&&!upperPoint(p)&&near(point)){run.push(point);continue}
    // Never bridge a skipped vertex: it may be a stair climb or a coordinate from another floor.
    if(run.length>1)lines.push(run)
    run=[]
  }
  const stops=[]
  for(const stop of Array.isArray(tour.walk)?tour.walk.slice(0,200):[]){
    const eye=planPoint(stop?.eye)
    if(!eye||!near(eye)||upperPoint(stop)||upperPoint(stop.eye)){
      if(run.length>1)lines.push(run)
      run=[]
      continue
    }
    const prev=run.at(-1)
    if(!prev||Math.hypot(prev[0]-eye[0],prev[1]-eye[1])>.001)run.push(eye)
    if(!Number.isInteger(stop.room)||!stop.label)continue
    const room=Number.isInteger(stop.room)?ground.rooms[stop.room]:null
    stops.push({eye,look:planPoint(stop.target??stop.look),label:typeof stop.label==='string'&&
      stop.label?(room&&stop.label===room.name?roomName(room):stop.label):room?roomName(room):''})
  }
  if(run.length>1)lines.push(run)
  if(!lines.length&&!stops.length)return null
  const metres=lines.reduce((sum,line)=>sum+line.slice(1).reduce((n,p,i)=>n+Math.hypot(p[0]-line[i][0],p[1]-line[i][1]),0),0)
  return {lines,stops,metres}
}
export function paintRoute(target,route,{tx,ty,scale}){
  const at=([x,y])=>[tx+x*scale,ty+y*scale]
  const layer=svgNode('g',{class:'import-route'})
  let arrows=0
  for(const line of route.lines){
    const points=line.map(p=>at(p).map(px).join(',')).join(' ')
    layer.append(svgNode('polyline',{points,class:'halo'}),svgNode('polyline',{points,class:'line'}))
    let next=36
    for(let i=1;i<line.length;i++){
      const [ax,ay]=at(line[i-1]),[bx,by]=at(line[i]),span=Math.hypot(bx-ax,by-ay)
      const angle=px(Math.atan2(by-ay,bx-ax)*180/Math.PI)
      for(;next<span&&arrows<80;next+=72,arrows++){
        const t=next/span
        layer.append(svgNode('path',{class:'arrow',d:'M-3.5 -3.5L1 0L-3.5 3.5',transform:`translate(${px(ax+(bx-ax)*t)} ${px(ay+(by-ay)*t)}) rotate(${angle})`}))
      }
      next-=span
    }
  }
  const first=route.lines[0]?.[0],last=route.lines.at(-1)?.at(-1)
  if(first){
    const [x,y]=at(first)
    layer.append(svgNode('circle',{class:'start',cx:px(x),cy:px(y),r:6.5}))
  }
  if(last){
    const [x,y]=at(last)
    layer.append(svgNode('rect',{class:'end',x:px(x-5),y:px(y-5),width:10,height:10,rx:2}))
  }
  const occupied=[]
  route.stops.forEach((stop,i)=>{
    const [ax,ay]=at(stop.eye)
    let x=ax,y=ay
    for(let k=0;k<16&&occupied.some(([u,v])=>Math.hypot(x-u,y-v)<22);k++){
      const angle=(k%8)*Math.PI/4-Math.PI/2,radius=k<8?25:48
      x=ax+radius*Math.cos(angle);y=ay+radius*Math.sin(angle)
    }
    occupied.push([x,y])
    if(x!==ax||y!==ay)layer.append(svgNode('line',{class:'sight',x1:ax,y1:ay,x2:x,y2:y}))
    const mark=svgNode('g',{class:'stop',transform:`translate(${px(x)} ${px(y)})`})
    const tip=svgNode('title'),number=svgNode('text',{y:3.7})
    tip.textContent=t('overlay.stop.number',{number:i+1})+(stop.label?' · '+stop.label:'')
    number.textContent=String(i+1)
    mark.append(tip)
    if(stop.look){
      const [lx,ly]=at(stop.look),d=Math.hypot(lx-x,ly-y)
      if(d>1)mark.append(svgNode('path',{class:'sight',d:`M0 0L${px((lx-x)/d*17)} ${px((ly-y)/d*17)}`}))
    }
    mark.append(svgNode('circle',{r:9}),number)
    layer.append(mark)
  })
  target.append(layer)
}
export function importBounds(floor,route){
  let [x,y,w,h]=bbox(floor),right=x+w,bottom=y+h
  for(const [a,b] of route?[...route.lines.flat(),...route.stops.map(s=>s.eye)]:[]){
    x=Math.min(x,a);y=Math.min(y,b);right=Math.max(right,a);bottom=Math.max(bottom,b)
  }
  return [x-.35,y-.35,right-x+.7,bottom-y+.7]
}
