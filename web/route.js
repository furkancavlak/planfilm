import {draw,bbox,length,fmt} from './plan.js'

const $=id=>document.getElementById(id)
const round=x=>Math.round(x*1000)/1000
const horizontal=w=>Math.abs(w[1]-w[3])<.0001
const center=(wall,offset)=>{
  const [x,y,a,b]=wall, t=offset/length(wall)
  return [x+(a-x)*t,y+(b-y)*t]
}
// Outward normals of the bottom, right, top and left facades (planfilm/orient.py).
const NORMALS=[[0,1],[1,0],[0,-1],[-1,0]],ARROWS=['↑','←','↓','→']
const roomAt=(level,x,y)=>level.rooms.find(({rect:[a,b,w,d]})=>a<x&&x<a+w&&b<y&&y<b+d)
function outward(level,o){
  if(o.kind==='window'||level.parapets?.includes(o.wall))return null
  const wall=level.walls[o.wall],[x,y]=center(wall,o.offset),half=wall[4]/2
  if(!horizontal(wall)&&Math.abs(wall[2]-wall[0])>=.0001)return null
  for(const [i,[nx,ny]] of NORMALS.entries()){
    if((nx===0)!==horizontal(wall))continue
    const inner=roomAt(level,x-nx*(half+.55),y-ny*(half+.55))
    const outer=roomAt(level,x+nx*(half+.05),y+ny*(half+.05))
    if(inner&&inner.kind!=='terrace'&&(!outer||outer.kind==='terrace'))return i
  }
  return null
}

export function openRoute({plan,revision,api,apply,pending,reject}){
  const dialog=$('routeEditor'),map=$('routeMap'),base=plan.floors[0]
  const empty=()=>({entry:null,points:[],doors:[]})
  let draft=pending?{...pending.args,doors:pending.args.doors||[]}:empty()
  let checked=pending,adding=false,waiting=false,review=!!pending
  const history=[]
  let level,camera
  function info(text,fail=false){
    $('routeFeedback').textContent=text
    $('routeFeedback').classList.toggle('danger',fail)
  }
  function update(){
    const {entry,points,doors}=draft,select=entry===null
    level={...base,openings:[...base.openings,...doors.map(d=>({...d,kind:'door',width:.95}))]}
    $('routeTitle').textContent=review?'Ajanın rota önerisi':'Yürüyüş rotası · Zemin kat'
    $('routeStep').textContent=select?'1 · Girişi seç':checked?'3 · Son kontrol':adding?'2 · İç kapı ekle':'2 · Durakları çiz'
    $('routeCount').textContent=points.length+' durak · '+doors.length+' yeni kapı'
    $('routeDoor').hidden=select||!!checked
    $('routeDoor').textContent=adding?'Duraklara dön':'Kapı ekle'
    $('routeUndo').disabled=waiting||!history.length
    $('routeReset').disabled=waiting||select
    $('routeCheck').hidden=!!checked
    $('routeSave').hidden=!checked
    $('routeReject').hidden=!pending
    $('routeCheck').disabled=waiting||!points.length
    for(const id of ['routeDoor','routeSave','routeClose','routeReject'])$(id).disabled=waiting
    $('routeHelp').textContent=select?'Dış cephedeki yeşil kapılardan birine tıkla. Kapı yoksa alt, üst, sağ veya sol dış duvara tıklayarak 95 cm genişliğinde bir kapı aç.':
      checked?'Kaydedince yeni kapılar ve rota plana işlenir. Eski çıktıları korumak istiyorsan önce indir.':
      adding?'İç duvarda kapının merkezini seç. Yeni kapı yalnızca rotayı kaydedince eklenir.':
      'Kameranın geçeceği noktaları sırayla seç. Dönüşlerde ve kapıların iki yanında ara durak bırak.'
    if(checked){
      const stops=checked.events.filter(e=>Number.isInteger(e.room)).map(e=>e.label)
      info([fmt(checked.frames/24)+' sn',stops.slice(0,5).join(' → ')+(stops.length>5?' …':''),'Rota kontrolü geçti.'].filter(Boolean).join(' · '))
    }
    else info(select?'Kamera seçilen kapıdan, oku izleyerek içeri girer.':'Kaydetmeden önce kapı ve duvar geçişleri denetlenecek.')
    const opt={zoom:1,dx:0,dy:0,width:1000,height:660,bounds:bbox(level),labels:true,patternPrefix:'route-'}
    draw(map,level,opt)
    camera=opt.camera
    const {tx,ty,scale:s}=camera,[x,y,w,h]=opt.bounds
    map.setAttribute('viewBox',[tx+x*s-35,ty+y*s-35,w*s+70,h*s+85].join(' '))
    const pos=([a,b])=>[tx+a*s,ty+b*s]
    const pin=(p,t,color,i='')=>{
      const [a,b]=pos(p)
      return '<g '+i+' transform="translate('+a+' '+b+')"><circle r="14" fill="'+color+'" stroke="white" stroke-width="2"/><text y="4.5" text-anchor="middle" fill="white" font-size="13" font-weight="700">'+t+'</text></g>'
    }
    let overlay=''
    if(select){
      level.openings.forEach((o,i)=>{
        const side=outward(level,o)
        if(side!==null)overlay+=pin(center(level.walls[o.wall],o.offset),ARROWS[side],'#087766','data-entry="'+i+'"')
      })
    }else{
      const op=level.openings[entry],wall=level.walls[op.wall],start=center(wall,op.offset)
      const side=outward(level,op)??0,[nx,ny]=NORMALS[side],depth=wall[4]/2+.55
      const vertices=[start,[start[0]-nx*depth,start[1]-ny*depth],...points].map(pos).join(' ')
      overlay='<g pointer-events="none"><polyline points="'+vertices+'" fill="none" stroke="white" stroke-width="7" stroke-linejoin="round"/>'+
        '<polyline points="'+vertices+'" fill="none" stroke="#087766" stroke-width="4" stroke-linejoin="round"/>'+
        pin(start,ARROWS[side],'#b25234')+points.map((p,i)=>pin(p,i+1,'#075d53')).join('')+'</g>'
    }
    map.insertAdjacentHTML('beforeend',overlay)
  }
  function change(next){
    history.push(draft)
    draft=next;checked=null;adding=false;review=false;update()
  }
  map.onclick=e=>{
    if(waiting)return
    const pt=new DOMPoint(e.clientX,e.clientY).matrixTransform(map.getScreenCTM().inverse())
    const {tx,ty,scale}=camera
    const x=round((pt.x-tx)/scale),y=round((pt.y-ty)/scale)
    const {entry,doors,points}=draft
    if(entry!==null&&!adding){
      if(points.length>=99)return info('En fazla 99 durak seçebilirsin.',true)
      return change({...draft,points:[...points,[x,y]]})
    }
    const node=e.target.closest('[data-entry],[data-type="openings"]')
    if(node){
      const i=Number(node.dataset.entry??node.dataset.index),o=level.openings[i]
      if(adding||outward(level,o)===null)return info('Bu açıklık uygun değil. Dış cephedeki bir kapı seç.',true)
      return change({...draft,entry:i})
    }
    const target=e.target.closest('[data-type="walls"]')
    if(!target)return info('Duvarın veya kapının üzerine tıkla.',true)
    const wall=Number(target.dataset.index),w=level.walls[wall]
    if(level.parapets?.includes(wall))return info('Korkuluğa kapı eklenemez.',true)
    if(!horizontal(w)&&Math.abs(w[2]-w[0])>=.0001)return info('Eğik duvarda açıklık desteklenmiyor.',true)
    const offset=round(((x-w[0])*(w[2]-w[0])+(y-w[1])*(w[3]-w[1]))/length(w))
    if(Math.min(offset,length(w)-offset)<.475)return info('Duvarın ucundan en az 48 cm uzaklaş.',true)
    if(entry===null&&outward(level,{wall,offset,kind:'door'})===null)
      return info('Giriş için dışarıya açılan bir duvar seç.',true)
    if(level.openings.some(o=>o.wall===wall&&Math.abs(o.offset-offset)<(o.width+.95)/2))
      return info('Bu kapı başka bir açıklıkla çakışıyor.',true)
    change({...draft,entry:entry??level.openings.length,doors:[...doors,{wall,offset}]})
  }
  async function run(fn){
    if(waiting)return
    waiting=true;update()
    let error
    try{await fn()}catch(e){error=e.message}
    finally{waiting=false;update();if(error)info(error,true)}
  }
  $('routeCheck').onclick=()=>run(async()=>{
    checked=await api('route',draft,undefined,revision)
    adding=false
  })
  $('routeSave').onclick=()=>run(async()=>{
    await apply(checked)
    dialog.close()
  })
  $('routeReject').onclick=()=>run(async()=>{
    await reject()
    dialog.close()
  })
  $('routeUndo').onclick=()=>{
    draft=history.pop();checked=null;adding=false;review=false;update()
  }
  $('routeReset').onclick=()=>change(empty())
  $('routeDoor').onclick=()=>{adding=!adding;update()}
  $('routeClose').onclick=()=>dialog.close()
  dialog.oncancel=e=>{if(waiting)e.preventDefault()}
  $('preview').querySelector('video')?.pause()
  update()
  dialog.showModal()
}
