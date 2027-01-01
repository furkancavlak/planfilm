// Run by tests/test_plot_file.py: node tests/web_plot.mjs
// Checks the arithmetic of the Plot tab without a page. Prints "ok" and exits 0, or throws.
import assert from 'node:assert/strict'

const node={setAttribute(){},focus(){}}
globalThis.location={origin:'http://127.0.0.1:8871'}
globalThis.NodeFilter={SHOW_COMMENT:128}
globalThis.document={documentElement:{dataset:{}},getElementById:()=>node,
  createTreeWalker:()=>({nextNode:()=>false}),querySelectorAll:()=>[],dispatchEvent(){},addEventListener(){}}
globalThis.localStorage={getItem:()=>'en',setItem(){}}
globalThis.window={addEventListener(){}}
globalThis.fetch=async()=>({ok:true,json:async()=>({})})
const {area,lengths,facing,turn,around,place,fromSides,plotState,plotSite,holds,take,settle,partly,follow}=await import('../web/plot.js')
const near=(a,b,by=1e-6)=>assert.ok(Math.abs(a-b)<by,a+' is not '+b)

// Four sides: a rectangle, a square corner that is not there, and a measured diagonal.
const box=fromSides({front:20,right:30,back:20,left:30})
near(Math.abs(area(box)),600)
lengths(box).forEach((v,i)=>near(v,[20,30,20,30][i]))
near(box[0][1],15);near(box[1][1],15) // the street is at the bottom of the sheet
near(box[0][0],-10)                   // and the first side runs from left to right
const odd=fromSides({front:20,right:31,back:18,left:28,diagonal:36})
lengths(odd).forEach((v,i)=>near(v,[20,31,18,28][i]))
near(Math.hypot(odd[2][0]-odd[0][0],odd[2][1]-odd[0][1]),36)
for(const bad of [{},{front:20,right:30,back:20},{front:20,right:30,back:1,left:1},{front:NaN,right:1,back:1,left:1},
  {front:20,right:30,back:20,left:30,diagonal:90},{front:-20,right:30,back:20,left:30}])assert.equal(fromSides(bad),null)

// Any side can face the street, whichever way the corners run and wherever the entrance is.
const level={rooms:[{rect:[4,2,10,6]},{rect:[4,8,5,3]}]},rects=level.rooms.map(r=>r.rect)
for(const ring of [odd,[...odd].reverse()])for(let front=0;front<4;front++)for(let side=0;side<4;side++){
  const state=plotState(null,level,front)
  take(state,ring,side)
  const [a,b]=[state.ring[side],state.ring[(side+1)%4]],k=front%2?0:1
  near(a[k],b[k])
  const other=state.ring[(side+2)%4][k]
  assert.equal(Math.sign(a[k]-other),[1,1,-1,-1][front],'the street lies before the entrance')
  near(Math.abs(area(state.ring)),Math.abs(area(odd)))
  state.ring=place(state.ring,rects,front,{front:4,left:2.5})
  const free=around(state.ring,rects,front)
  near(free.front,4,1e-3);near(free.left,2.5,1e-3)
  state.turn=8;settle(state)
  near(facing(state.ring,side,front),-8)
}
// Left is left as seen from the street.
const square=turn(box,0)
const sheet=place(square,rects,0,{front:5,left:2})
near(Math.max(...sheet.map(p=>p[1])),11+5);near(Math.min(...sheet.map(p=>p[0])),4-2)
const top=place(square,rects,2,{front:5,left:2})
near(Math.min(...top.map(p=>p[1])),2-5);near(Math.max(...top.map(p=>p[0])),14+2)

// The house counts as on the plot only when all of it is.
const free=plotState(null,level,0)
take(free,box,0)
assert.ok(holds(free.ring,rects))
const usual=free.ring
for(const by of [[40,0],[0,40],[-9,0]]){
  free.ring=usual.map(p=>[p[0]+by[0],p[1]+by[1]])
  assert.ok(!holds(free.ring,rects))
}
assert.ok(holds([[4,2],[14,2],[14,11],[4,11]],rects),'walls may stand on the outline')
// A plot with a corner cut out of it: the house starts on the ground that is left.
const cut=[[0,0],[30,0],[30,30],[20,30],[20,10],[0,10]],small={rooms:[{rect:[3,3,8,8]}]}
for(let front=0;front<4;front++)for(let side=0;side<6;side++){
  const state=plotState(null,small,front)
  take(state,cut,side)
  assert.ok(holds(state.ring,[[3,3,8,8]]),'front '+front+', side '+side)
}
// A floor without rooms does not break the page.
const bare=plotState(null,{rooms:[],walls:[[0,0,8,0],[8,0,8,6]],items:[]},0)
take(bare,box,0)
assert.ok(plotSite(bare).corners.flat().every(Number.isFinite))

// A plot of the plan comes back as it was, and holds nothing but its corners and wall.
const own={corners:[[0,-3],[20,-3],[20,20],[-1,18]],wall:0}
assert.deepEqual(plotSite(plotState({plot:own},level,0)),own)
assert.ok(!plotSite(plotState({},level,0)))
const odder=plotState({plot:own},level,0)
odder.side=2;odder.turn=0;settle(odder)
near(odder.ring[2][1],odder.ring[3][1])
odder.turn=6;settle(odder,{front:4,left:3})
const kept=around(odder.ring,rects,0)
near(kept.front,4,1e-3);near(kept.left,3,1e-3)

// Heights go into the plan as differences from the garden, and only when every corner has one.
const sloped=plotState(null,level,0)
take(sloped,box,0,[104.2,104.2,101.5,101.6])
near(sloped.ground,102.9)
assert.deepEqual(plotSite(sloped).heights,[1.3,1.3,-1.4,-1.3])
sloped.ground=101.6
assert.deepEqual(plotSite(sloped).heights,[2.6,2.6,-.1,0])
sloped.side=2;settle(sloped)
assert.deepEqual(plotSite(sloped).heights,[2.6,2.6,-.1,0],'turning the plot keeps the height of each corner')
sloped.heights[1]=null
assert.ok(partly(sloped)&&!('heights' in plotSite(sloped)))
sloped.heights=[101.6,101.6,101.6,101.6]
assert.ok(!partly(sloped)&&!('heights' in plotSite(sloped)))
const hill={...own,heights:[.5,0,-1.2,-1]}
assert.deepEqual(plotSite(plotState({plot:hill},level,0)),hill)
take(sloped,box,0)
assert.ok(!partly(sloped)&&!('heights' in plotSite(sloped)),'another outline starts level')

// The neighbours keep their place beside the plot when it moves or turns under the house.
const round={houses:[{corners:[[-20,0],[-10,0],[-10,8]],storeys:3}],roads:[{line:[[-30,20],[30,20]],width:5}]}
const here=[[0,0],[20,0],[20,15],[0,15]]
assert.deepEqual(follow(round,here,here),round)
assert.deepEqual(follow(round,here,here.map(([x,y])=>[x+2,y-1])).houses[0],{corners:[[-18,-1],[-8,-1],[-8,7]],storeys:3})
assert.deepEqual(follow(round,here,here.map(([x,y])=>[-y,x])).roads[0],{line:[[-20,-30],[-20,30]],width:5})
const seen={view:[{kind:'sea',from:300,to:40,distance:600,drop:50}]}
assert.deepEqual(follow(seen,here,here),seen)
assert.deepEqual(follow(seen,here,here.map(([x,y])=>[-y,x])).view[0],{...seen.view[0],from:30,to:130})
assert.equal(follow(round,here,[[0,0],[25,0],[25,15],[0,15]]),null,'another plot has other neighbours')
assert.equal(follow(round,here,undefined),null)
assert.equal(follow(undefined,here,here),null)
const {onMap,overlaps,mapPanel,applyMap}=await import('../web/osm.js')
assert.equal(follow({...round,source:'osm'},here,turn(here,90)).source,'osm')
const placed=onMap(here,{at:[3,5],turn:90})
near(placed[0][0],10.5);near(placed[0][1],-5)
assert.ok(overlaps(here,[[5,3],[6,3],[5,4]]))
assert.ok(overlaps(here,[[-5,6],[25,6],[25,7],[-5,7]]))
assert.ok(!overlaps(here,round.houses[0].corners))
const make=tag=>({tag,items:[],append(...items){this.items.push(...items)},setAttribute(k,v){this[k]=v}})
document.createElementNS=(_,tag)=>make(tag)
const panel=make('div'),model={data:round,at:[0,0],turn:0}
mapPanel(panel,{map:model,ring:here},{make,button:()=>make('button'),disabled:()=>false})
const svg=panel.items.find(el=>el.tag==='svg')
assert.equal(svg.tabindex,'0')
svg.onkeydown({key:'ArrowRight',preventDefault(){},stopPropagation(){}})
assert.deepEqual(model.at,[.5,0])
svg.getScreenCTM=()=>({a:2})
svg.setPointerCapture=()=>{}
svg.onpointerdown({clientX:2,clientY:2,pointerId:1})
svg.onpointermove({clientX:6,clientY:0,pointerId:1})
svg.onpointerup()
assert.deepEqual(model.at,[2.5,-1])
const [number,slider]=panel.items.find(el=>el.tag==='div').items.map(el=>el.items[0])
number.value='12,5';number.oninput()
assert.equal(slider.value,12.5)
slider.value='30';slider.oninput()
assert.equal(number.value,'30')
assert.equal(model.turn,30)
// The page is drawn anew while the file is read, so the panel that asked is no longer on it.
const waiting={ring:here},asked=make('div'),drawn=[]
mapPanel(asked,waiting,{make,button:()=>make('button'),disabled:()=>false,open:()=>true,
  again:id=>drawn.push([id,waiting.busy]),readMap:async()=>({...round,omitted:{houses:0,roads:0}})})
const chosen=asked.items.find(el=>el.type==='file')
chosen.files=[{size:10}]
await chosen.onchange()
assert.deepEqual(drawn,[[undefined,true],['osm-map',false]])
const site={plot:{corners:here},around:seen}
await applyMap(site,{map:model},async body=>{
  assert.deepEqual(body,{map:round,plot:site.plot,at:[2.5,-1],turn:30})
  return {around:{...round,source:'osm'},omitted:{houses:1,roads:0}}
})
assert.deepEqual(site.around,{...round,...seen,source:'osm'})
await applyMap(site,{removeMap:true})
assert.deepEqual(site.around,seen)
site.around={...round,source:'osm'}
await applyMap(site,{removeMap:true})
assert.ok(!('around' in site))
console.log('ok')
