import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

// The two entry points run against the same small DOM surface used by Studio's offline tests.
// There is no layout engine and fetch only reads the fixtures passed over stdin.
const [page] = process.argv.slice(2)
const replies = JSON.parse(readFileSync(0, 'utf8'))
const accents = /[ğüşöçıİĞÜŞÖÇâîû]/u
const voidTags = new Set(['meta','input','img','link','br','hr','source'])
const camel = key => key.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())

class Element {
  constructor(tag, attrs={}, data=''){
    this.tag=tag;this.attrs={...attrs};this.data=data;this.nodes=[]
    this.dataset={};this.style={setProperty() {}}
    for(const [name,value] of Object.entries(attrs)){
      if(name.startsWith('data-'))this.dataset[camel(name.slice(5))]=value
    }
    this.classList={
      contains:name=>this.className.split(/\s+/).includes(name),
      toggle:(name,force=!this.classList.contains(name))=>{
        const values=new Set(this.className.split(/\s+/).filter(Boolean))
        if(force)values.add(name)
        else values.delete(name)
        this.className=[...values].join(' ')
        return force
      },
      add:name=>this.classList.toggle(name,true),
      remove:name=>this.classList.toggle(name,false),
    }
    this.checked='checked' in attrs
    this.clientWidth=760;this.clientHeight=560
  }
  get tagName(){return this.tag.toUpperCase()}
  get className(){return this.attrs.class||''}
  set className(v){this.attrs.class=v}
  get hidden(){return 'hidden' in this.attrs}
  set hidden(v){this.toggleAttribute('hidden',v)}
  get title(){return this.attrs.title||''}
  set title(v){this.setAttribute('title',v)}
  get alt(){return this.attrs.alt||''}
  set alt(v){this.setAttribute('alt',v)}
  get isConnected(){return !!this.parent||this.tag==='html'}
  get open(){return 'open' in this.attrs}
  set open(v){this.toggleAttribute('open',v)}
  get children(){return this.nodes.filter(n=>n.tag[0]!=='#')}
  get firstElementChild(){return this.children[0]}
  get lastElementChild(){return this.children.at(-1)}
  get options(){return this.children.filter(n=>n.tag==='option')}
  get selectedOptions(){return this.options.filter(n=>n.value===this.value).slice(0,1)}
  get value(){return this._value??this.attrs.value??this.options[0]?.value??''}
  set value(v){this._value=String(v)}
  get textContent(){
    return this.tag==='#comment'?'':this.data+this.nodes.map(n=>n.textContent).join('')
  }
  set textContent(v){this.nodes=[];this.data=String(v??'')}
  set innerHTML(v){this.replaceChildren(...parse(v).nodes)}
  setAttribute(name,value){
    this.attrs[name]=String(value)
    if(name.startsWith('data-'))this.dataset[camel(name.slice(5))]=String(value)
  }
  getAttribute(name){return this.attrs[name]??null}
  removeAttribute(name){delete this.attrs[name]}
  toggleAttribute(name,on){if(on)this.setAttribute(name,'');else this.removeAttribute(name)}
  append(...nodes){
    for(let item of nodes){
      if(!(item instanceof Element))item=new Element('#text',{},String(item))
      item.parent=this
      this.nodes.push(item)
    }
  }
  add(option){this.append(option)}
  replaceChildren(...items){this.data='';this.nodes=[];this.append(...items)}
  replaceWith(item){
    const parent=this.parent,index=parent.nodes.indexOf(this)
    item.parent=parent
    parent.nodes.splice(index,1,item)
    this.parent=null
  }
  remove(){
    if(!this.parent)return
    this.parent.nodes=this.parent.nodes.filter(n=>n!==this)
    this.parent=null
  }
  insertAdjacentHTML(_where,html){this.append(...parse(html).nodes)}
  focus(){document.activeElement=this}
  scrollIntoView(){}
  getBoundingClientRect(){return {left:0,top:0,width:this.clientWidth,height:this.clientHeight}}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose?.()}
  setCustomValidity(){}
  addEventListener(name,fn){this['on'+name]=fn}
  descendants(){return this.nodes.flatMap(n=>[n,...n.descendants()])}
  matches(selector){
    const neg=/:not\(([^)]+)\)/.exec(selector)
    if(neg&&this.matches(neg[1]))return false
    if(neg)selector=selector.replace(neg[0],'')
    const [last,...ancestors]=selector.trim().split(/\s+/).reverse()
    const tag=/^[\w-]+/.exec(last)
    if(tag&&tag[0]!==this.tag)return false
    const cls=/\.([\w-]+)/.exec(last)
    if(cls&&!this.classList.contains(cls[1]))return false
    for(const [,key,value] of last.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)){
      if(value===undefined?!(key in this.attrs):this.attrs[key]!==value)return false
    }
    return !ancestors.length||!!this.parent?.closest(ancestors.reverse().join(' '))
  }
  closest(selector){
    return selector.split(',').some(s=>this.matches(s))?this:this.parent?.closest(selector)
  }
  querySelectorAll(selector){
    return this.descendants().filter(el=>el.tag[0]!=='#'&&
      selector.split(',').some(s=>el.matches(s)))
  }
  querySelector(selector){return this.querySelectorAll(selector)[0]??null}
}

function parse(html){
  const root=new Element('fragment'),stack=[root]
  for(const token of html.match(/<!--[\s\S]*?-->|<[^>]+>|[^<]+/g)||[]){
    if(token.startsWith('<!doctype'))continue
    const current=stack.at(-1)
    if(token.startsWith('<!--')){
      current.append(new Element('#comment',{},token.slice(4,-3)))
    }else if(/^<\/[\w-]+>/.test(token)){
      const tag=token.slice(2,-1)
      if(current.tag===tag)stack.pop()
    }else if(/^<[\w-]+/.test(token)){
      const [,tag,text]=/^<([\w-]+)([\s\S]*)>$/.exec(token)
      const attrs=Object.fromEntries([...text.matchAll(/([\w:-]+)(?:="([^"]*)")?/g)]
        .map(([,key,value])=>[key,value??'']))
      const el=new Element(tag,attrs)
      current.append(el)
      if(!voidTags.has(tag)&&!token.endsWith('/>'))stack.push(el)
    }else current.append(new Element('#text',{},token))
  }
  return root
}
const html=readFileSync(new URL('../web/'+(page==='flow'?'flow':'index')+'.html',import.meta.url),
  'utf8')
const root=parse(html).children[0]
const documentEvents=new EventTarget()
globalThis.document=documentEvents
Object.assign(document,{
  documentElement:root,body:root.querySelector('body'),
  getElementById:id=>root.descendants().find(n=>n.attrs.id===id)??null,
  querySelectorAll:s=>root.querySelectorAll(s),querySelector:s=>root.querySelector(s),
  createElement:tag=>new Element(tag),createElementNS:(_ns,tag)=>new Element(tag),
  createTextNode:text=>new Element('#text',{},text),
  createTreeWalker(){
    const nodes=root.descendants().filter(n=>n.tag==='#comment')
    let i=0
    return {nextNode(){this.currentNode=nodes[i++];return !!this.currentNode}}
  }
})
globalThis.NodeFilter={SHOW_COMMENT:128}
globalThis.Option=class extends Element {
  constructor(text,value){super('option',{value},text)}
}
const storage=()=>({getItem(){return null},setItem(){},removeItem(){}})
globalThis.localStorage=storage()
globalThis.sessionStorage=storage()
globalThis.window={addEventListener(){},scrollTo(){},innerWidth:1024}
globalThis.location={origin:'http://127.0.0.1:8848',hash:''}
Object.defineProperty(globalThis,'navigator',{value:{language:'tr-TR'}})
globalThis.ResizeObserver=class {observe() {}}
globalThis.Image=class {}
globalThis.setInterval=()=>0

const $=id=>document.getElementById(id)
let preview=0
globalThis.fetch=async (url,options={})=>{
  if(url.startsWith('/lang/')){
    const catalog=new URL('../web'+url,import.meta.url)
    return {ok:true,json:async()=>JSON.parse(readFileSync(catalog,'utf8'))}
  }
  let data=replies[url]
  if(url==='/api/flow/suggest'){
    const {options:choices}=JSON.parse(options.body)
    data={kind:'edit',quality:'draft',furnishing:'avlu',environment:'avlu',
      gardenActive:true,...choices}
  }
  if(url==='/api/flow/preview')data=replies.previews[preview]
  assert.ok(data, 'Unexpected request '+url)
  return {ok:true,json:async()=>structuredClone(data)}
}
const flush=()=>new Promise(resolve=>setImmediate(resolve))
const english=async()=>{
  await $('language-en').onclick()
  assert.equal($('language-en').getAttribute('aria-pressed'),'true')
  assert.equal($('language-tr').getAttribute('aria-pressed'),'false')
  assert.equal(root.lang,'en')
}
const check=(node,description)=>{
  assert.ok(node)
  const text=node.textContent+' '+Object.values(node.attrs).filter((_,i)=>
    ['title','alt','aria-label','placeholder'].includes(Object.keys(node.attrs)[i])).join(' ')
  assert.doesNotMatch(text,accents,description+': '+text)
}
const checkVisible=node=>{
  if(node.hidden||node.tag==='dialog'&&!node.open)return
  const labels=['title','alt','aria-label','placeholder'].map(key=>node.attrs[key]??'').join(' ')
  const text=node.tag==='#comment'?'':node.data
  const project=replies['/api/state'].plan.name
  assert.doesNotMatch((text+' '+labels).replaceAll(project,''),accents,node.attrs.id||node.tag)
  node.nodes.forEach(checkVisible)
}
await import('../web/'+page+'.js')
await flush()
assert.equal(root.lang,'tr')
const {localized}=await import('../web/lang.js')
const {roomName,floorName}=await import('../web/plan.js')
if(page==='flow'){
  // A switch on the opening step must update controls that were already built but hidden.
  const names=$('kind').options.map(o=>o.textContent)
  assert.ok(names.length&&names.some(name=>accents.test(name)))
  await english()
  const {gardenState,gardenSite,gardenOptions,paintGarden,setGroup}=await import('../web/garden.js')
  const own={without:['dog'],pool:false}
  const garden=gardenState(own,{planned:true}),box=document.createElement('div')
  paintGarden(box,garden,{},()=>{})
  const region=box.children.flatMap(row=>row.children).find(el=>el.id==='garden-region')
  assert.equal(region.value,'')
  assert.equal(region.options.length,7)
  assert.equal(region.options[4].textContent,'Black Sea')
  assert.deepEqual(gardenOptions(garden),{})
  region.value='black-sea'
  region.onchange()
  assert.deepEqual(gardenOptions(garden),{region:'black-sea'})
  assert.deepEqual(gardenSite(garden),{...own,region:'black-sea'})
  const saved=gardenState(gardenSite(garden),{planned:true})
  setGroup(saved,'plants',['palms'],false)
  assert.equal(gardenSite(saved).region,'black-sea')
  paintGarden(box,saved,{},()=>{})
  const again=box.children.flatMap(row=>row.children).find(el=>el.id==='garden-region')
  assert.equal(again.value,'black-sea')
  again.value=''
  again.onchange()
  assert.equal(gardenOptions(saved).region,'')
  assert.deepEqual(gardenSite(saved),{without:['dog','palms'],pool:false})
  assert.equal(floorName('Zemin'),'Ground floor')
  assert.equal(floorName('1. Kat'),'Floor 1')
  for(const room of replies.stockRooms){
    assert.doesNotMatch(roomName(room),accents,room.name)
    if(room.name!=='WC')assert.notEqual(roomName(room),room.name)
  }
  function checkCatalog(value,key=''){
    if(Array.isArray(value))return
    if(value&&typeof value==='object'){
      for(const [name,entry] of Object.entries(value))checkCatalog(entry,name)
    }else if(typeof value==='string')assert.doesNotMatch(value,accents,key)
  }
  checkCatalog(localized(structuredClone(replies['/api/catalog'])))
  $('kind').options.forEach(o=>check(o,'shot option'))
  await $('resume').onclick()
  $('wizNext').onclick()
  $('wizNext').onclick()
  assert.equal($('wizName').textContent,'Shot and summary')
  assert.ok($('wizSummary').textContent.includes('Change'))
  const shot=$('kind').value
  await $('language-tr').onclick()
  await english()
  assert.equal($('kind').value,shot)
  for(preview=0;preview<replies.previews.length;preview++){
    await $('preview').onclick()
    assert.ok($('specs').children.length,'preview summary was rendered')
    if(replies.previews[preview].settings.look.facade==='ege')
      assert.ok($('specs').textContent.includes('Aegean stone house'))
    if(replies.previews[preview].settings.kind==='interior')
      assert.ok($('specs').textContent.includes('Open kitchen'))
    check($('specs'),'preview specs')
    check($('styles'),'preview styles')
    document.querySelector('[data-back="2"]').onclick()
    await flush()
  }
  assert.match($('summary').textContent,/1 floor\b/)
  for(const id of ['wizSummary','lookFacade','lookWalls','lookFloor','lookLight',
    'lookPack','filmPack','setup','lookOpening','lookCamera']){
    $(id).descendants().forEach(el=>check(el,id))
  }
  checkVisible(document.body)
}else{
  assert.equal($('properties').querySelector('h2')?.textContent,'Kat bilgileri')
  await english()
  assert.equal($('properties').querySelector('h2')?.textContent,'Floor details')
  assert.ok($('properties').textContent.includes('Rooms'))
  for(const id of ['properties','floors','tools','views','renderPanel','tourChoices','workflow']){
    $(id)?.descendants().forEach(el=>check(el,id))
  }
  await $('design').onclick()
  assert.ok($('designDialog').open)
  $('designRoom').value='2'
  await $('language-tr').onclick()
  await english()
  assert.equal($('designRoom').value,'2')
  checkVisible($('designDialog'))
  $('designDialog').close()
  await $('routeButton').onclick()
  assert.ok($('routeEditor').open)
  await $('language-tr').onclick()
  await english()
  checkVisible($('routeEditor'))
  $('routeEditor').close()
  checkVisible(document.body)
}
