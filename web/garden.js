import {t} from './lang.js'
// Garden switches, shared by the request page and the editor. The plan's site object holds the
// answer: garden (all of it), pool, and without (single parts). Only what the user changes is
// sent; everything else stays as the plan has it.
export function gardenState(site,{planned=false,ready=false}={}){
  const own=site&&typeof site==='object'?site:{}
  return {
    planned,
    // A garden laid out for the house has its pool unless the plan says no.
    garden:!planned||own.garden!==false,
    pool:own.garden!==false&&(typeof own.pool==='boolean'?own.pool:planned||ready),
    without:new Set(Array.isArray(own.without)?own.without:[]),
    changed:false
  }
}
export const groupOn=(state,id,parts)=>id==='pool'?state.pool&&!state.without.has('pool'):parts.some(p=>!state.without.has(p))
export function setGroup(state,id,parts,on){
  state.changed=true
  if(id==='pool')state.pool=on
  for(const p of parts)on||id==='pool'?state.without.delete(p):state.without.add(p)
}
// The options of a request, or nothing while the user has changed nothing.
export function gardenOptions(state){
  if(!state?.changed)return {}
  if(!state.planned)return state.pool?{garden:true,pool:true}:{pool:false}
  return {garden:state.garden,pool:state.garden&&state.pool,without:[...state.without]}
}
// The same answer as the plan's own site object (editor).
export function gardenSite(state){
  const site={pool:state.garden&&state.pool}
  if(!state.garden)site.garden=false
  if(state.without.size)site.without=[...state.without]
  return site
}
export function gardenText(state,groups){
  if(!state.planned)return state.pool?t('garden.with.pool'):t('garden.without.pool')
  if(!state.garden)return t('garden.simple.grass.and.trees')
  const off=Object.entries(groups).filter(([id,g])=>!groupOn(state,id,g.parts)).map(([,g])=>g.label)
  return off.length?t('garden.off',{items:off.join(', ')}):t('garden.all.included')
}
export function paintGarden(box,state,groups,changed,disabled=()=>false){
  const make=(tag,text,cls)=>{
    const el=document.createElement(tag)
    if(text!=null)el.textContent=text
    if(cls)el.className=cls
    return el
  }
  function row(id,title,detail,on,off,pick){
    const label=make('label',null,'garden-row'+(id==='garden'?' all':'')),input=make('input'),text=make('span')
    input.type='checkbox'
    input.setAttribute('role','switch')
    input.id='garden-'+id
    input.checked=on
    input.disabled=off||disabled()
    input.onchange=()=>{
      pick(input.checked)
      paintGarden(box,state,groups,changed,disabled)
      document.getElementById('garden-'+id)?.focus({preventScroll:true})
      changed()
    }
    text.append(make('b',title))
    if(detail)text.append(make('small',detail))
    label.append(text,input)
    return label
  }
  const rows=[]
  if(state.planned)rows.push(row('garden',t('garden.garden'),t('garden.turn.this.off.to'),
    state.garden,false,on=>{
    state.changed=true
    state.garden=on
    if(on&&!state.pool&&!state.without.has('pool'))state.pool=true
  }))
  for(const [id,g] of Object.entries(groups)){
    if(!state.planned&&id!=='pool')continue
    const some=id!=='pool'&&groupOn(state,id,g.parts)&&g.parts.some(p=>state.without.has(p))
    rows.push(row(id,g.label,some?t('garden.parts.already.turned.off'):'',state.garden&&
      groupOn(state,id,g.parts),!state.garden,on=>setGroup(state,id,g.parts,on)))
  }
  box.replaceChildren(...rows,make('p',state.planned?
    t('garden.items.that.do.not'):
    t('garden.grass.paths.and.trees'),'garden-note'))
}
