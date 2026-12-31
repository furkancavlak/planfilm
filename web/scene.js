import {t,tn,labels} from './lang.js'
import {gardenState,gardenOptions,gardenText,paintGarden} from './garden.js'
// The large catalogue is always a rendered example. Only the approval step
// displays actual samples from the uploaded geometry.
export function scenePicker({$,node,picture,button,api,planView,catalog,qualities,kinds,textures,
  busy,sizes={},ownStyles=true,ready=()=>false,changed=()=>{},briefText=()=>$('prompt').value}){
  const tabs=labels({plan:'scene.plan',model:'scene.furniture',detail:'scene.texture',
    environment:'scene.surroundings',light:'scene.light'})
  const lights={
    draft:{get name(){return t('scene.daylight')},
      get description(){return t('scene.broad.soft.daylight.draft')},image:'day'},
    cinema:{get name(){return t('scene.cinematic')},
      get description(){return t('scene.directional.sun.leaf.shadows')},image:'cinema'}
  }
  let base,tab='model',matched,overrides={},request=0,timer,selectedFloor=0
  const planOnly=kind=>['iso','top','orbit','assembly'].includes(kind)
  const supportsCinema=kind=>['interior','clip'].includes(kind)
  const preview=(category,id)=>'/catalog/'+category+'-'+id+'.webp'
  const category=()=>tab==='environment'?'environment':tab==='light'?'quality':'furnishing'
  // Manual scene picks (shot, quality, style, floor); the look rows are counted separately.
  function picks(){
    const values={...overrides}
    if($('floor').value!=='')values.floor=Number($('floor').value)
    return values
  }
  // The one style on offer (see flow.js, ownStyles): what the server says about it for this plan,
  // and the garden switches.
  let offer=null,garden=gardenState()
  // The ready-made choice is new to this plan: its set and garden go into the request.
  const fresh=()=>!!film&&base?.film!==film
  function styled(){
    const kind=overrides.kind||'edit',values={kind},own=base||{}
    if(overrides.quality)values.quality=overrides.quality
    else if(kind==='edit')values.quality=Object.keys(sizes)[0]
    if(kind!=='edit'&&$('floor').value!=='')values.floor=Number($('floor').value)
    if(film){
      if(kind==='edit'){
        values.film=film
        // The house of a photo: a ready-made one with parts of its own.
        if(offer.look)values.look={...offer.look}
      }
      else Object.assign(values,{look:{...offer.choices.look},opening:offer.choices.opening,pack:!fresh()&&own.pack||offer.usual,pool:garden.pool})
      if(fresh()&&kind==='edit')values.pack=offer.choices.pack
      if(own.environment&&own.environment!=='avlu')values.environment=fresh()?'avlu':own.environment
    }else{
      // A saved look stays: sent as the user's own choice, so nothing replaces it.
      for(const key of ['look','opening','pack','furnishing','environment'])if(own[key])values[key]=own[key]
    }
    return Object.assign(values,gardenOptions(garden))
  }
  const gardenBox=()=>paintGarden($('garden'),garden,catalog.garden||{},changed,busy)
  function newGarden(){
    garden=gardenState(base?.site,{planned:!!(film?offer?.garden:offer?.own?.garden),ready:!!film})
    gardenBox()
  }
  function options(){
    if(!ownStyles)return styled()
    const values=picks()
    // Nothing written and no shot picked: the film of the house.
    if(!values.kind&&!$('prompt').value.trim()&&kinds.edit)values.kind='edit'
    if(Object.keys(look).length)values.look={...look}
    const chosen=openingValue()
    if(chosen!=null)values.opening=chosen
    if(pack)values.pack=pack
    // Always sent: the pool is built only on an explicit yes. A ready-made film has its own garden.
    if(film){
      const own={film}
      if(overrides.quality)own.quality=overrides.quality
      if(pack)own.pack=pack
      return own
    }
    values.pool=pool
    // "" also takes away a ready-made choice that the plan already carries.
    if(base?.film)values.film=''
    return values
  }
  // Look rows: floor, walls, facade, light. No value means "the model chooses" (or "unchanged" without a model).
  let look={}
  const lookRows=[['floor','lookFloor','scene.flooring'],['walls','lookWalls','scene.wall'],
    ['facade','lookFacade','scene.facade'],['light','lookLight','scene.light']]
  // Opening of the showcase, explore and walk films: '' (model/unchanged), classic or staged,
  // plus the staged camera. Kept across steps; sent only while the chosen film supports it.
  let opening='',openingCamera='auto'
  // Furniture pack ("Mobilya grubu"): '' (model/unchanged) or a catalogue id. A pack
  // overrides the furnishing style card, which is dimmed while one applies.
  let pack=''
  // Pool ("Havuz"): the plan reader never finds a drawn pool, so the Çevre step asks. Default no.
  let pool=false
  // Ready-made film ("Taş ev"): '' or an id. It sets the shot, the look, the light and the garden.
  let film=''
  function paintPool(){
    chipRow('lookPool',t('scene.pool'),[
      [true,t('scene.add.a.pool'),t('scene.adds.a.reflecting.pool')],
      [false,t('scene.no.pool'),t('scene.the.garden.stays.as')],
    ],pool,v=>{pool=v},'pool')
    $('lookPoolText').textContent=pool?
      t('scene.adds.a.reflecting.pool2'):
      t('scene.the.garden.stays.as')
  }
  const packCatalog=()=>catalog.pack&&typeof catalog.pack==='object'&&Object.keys(catalog.pack).length?catalog.pack:null
  const packName=id=>typeof packCatalog()?.[id]?.label==='string'?packCatalog()[id].label:null
  // The pack in force: the user's choice, else the one the plan already carries.
  const activePack=()=>{const id=pack||(typeof base?.pack==='string'?base.pack:'');return packName(id)?id:''}
  function paintPack(auto){
    const cat=packCatalog()
    $('lookPack').hidden=!cat
    $('lookPackText').hidden=!cat
    const active=activePack()
    const pick=$('pickModel')
    pick.classList.toggle('overridden',!!active)
    pick.title=active?t('scene.the.selected.furniture.set'):''
    if(!cat)return
    const chips=node('div',null,'look-chips')
    for(const value of ['',...Object.keys(cat).filter(packName)]){
      const on=pack===value,item=value?cat[value]:null
      const b=button('',()=>{if(busy())return;pack=value;paintLooks();refresh()},on)
      b.type='button'
      b.dataset.look='pack:'+value
      b.setAttribute('aria-pressed',String(on))
      const missing=item&&item.downloaded===false
      if(item)b.title=(typeof item.detail==='string'?item.detail:'')+
        (missing?t('scene.model.files.are.missing'):'')
      // The pack's own sample render; without one, the style card of the same id shows the mood.
      const photo=value&&Array.isArray(catalog.previews)&&catalog.previews.includes('pack-'+value)?'/catalog/preview/pack-'+value+'.webp':
        value&&catalog.furnishing?.[value]?preview('model',value):null
      if(photo){b.classList.add('has-image');b.append(picture(photo,''))}
      b.append(node('span',value?packName(value):auto))
      if(missing)b.append(node('small',t('scene.models.unavailable'),'missing'))
      chips.append(b)
    }
    const row=$('lookPack')
    row.setAttribute('aria-label',t('scene.furniture.set'))
    row.replaceChildren(node('span',t('scene.furniture.set'),'look-label'),chips)
    $('lookPackText').textContent=active?
      t('scene.is.selected.and.determines',{name:packName(active)}):
      ready()?t('scene.the.model.picks.a'):t('scene.uses.the.furniture.style')
  }
  const openingCatalog=()=>catalog.opening&&typeof catalog.opening==='object'&&catalog.opening.builds?catalog.opening:null
  const openingFilm=kind=>!!kind&&Array.isArray(openingCatalog()?.films)&&openingCatalog().films.includes(kind)
  // The edited film cuts between its own setups: its opening has a build but no camera.
  const cameraFilm=kind=>{const list=openingCatalog()?.cameraFilms;return !Array.isArray(list)||list.includes(kind)}
  function openingValue(){
    if(!opening||!openingFilm(matched?.kind??$('kind').value))return null
    if(opening!=='staged')return opening
    return openingCamera==='auto'||!cameraFilm(matched?.kind??$('kind').value)?'staged':{build:'staged',camera:openingCamera}
  }
  const hex=v=>typeof v==='string'&&/^#?[0-9a-fA-F]{6}$/.test(v)?'#'+v.replace('#',''):null
  const lookCatalog=()=>catalog.look&&typeof catalog.look==='object'?catalog.look:null
  function lookName(key,id){
    const v=lookCatalog()?.[key]?.[id]
    return typeof v==='string'?v:typeof v?.label==='string'?v.label:id
  }
  function swatch(key,id){
    const tones=catalog.lookSwatches?.[key]?.[id]
    if(key==='floor'&&Array.isArray(tones)){
      const s=node('span',null,'planks')
      for(const t of tones.map(hex).filter(Boolean).slice(0,4)){const i=node('i');i.style.background=t;s.append(i)}
      return s.children.length?s:null
    }
    if(key==='walls'&&hex(tones)){const s=node('span',null,'paint');s.style.background=hex(tones);return s}
    if(key==='facade'&&Array.isArray(tones)){
      const s=node('span',null,'facade')
      for(const t of tones.map(hex).filter(Boolean).slice(0,3)){const i=node('i');i.style.background=t;s.append(i)}
      return s.children.length?s:null
    }
    return null
  }
  function lookDetail(){
    const id=look.light,v=id?lookCatalog()?.light?.[id]:null
    if(v&&typeof v.detail==='string')return lookName('light',id)+' · '+v.detail
    return ready()?t('scene.the.model.picks.lighting'):t('scene.keeps.the.current.lighting')
  }
  function paintLooks(){
    const cat=lookCatalog()
    $('sceneLook').hidden=!cat
    if(!cat)return
    const auto=ready()?t('scene.let.the.model.choose'):t('scene.keep.current')
    $('lookMode').textContent=ready()?t('scene.the.model.fills.in'):t('scene.choices.you.skip.keep')
    const focus=document.activeElement?.dataset?.look
    for(const [key,id,titleId] of lookRows){
      const title=t(titleId)
      const items=cat[key]&&typeof cat[key]==='object'?Object.keys(cat[key]):[]
      const chips=node('div',null,'look-chips')
      for(const value of ['',...items]){
        const on=(look[key]||'')===value
        const b=button('',()=>{
          if(busy())return
          if(value)look[key]=value
          else delete look[key]
          paintLooks()
          refresh()
        },on)
        b.type='button'
        b.dataset.look=key+':'+value
        b.setAttribute('aria-pressed',String(on))
        if(value&&typeof cat[key][value]?.detail==='string')b.title=cat[key][value].detail
        const s=value?swatch(key,value):null
        if(s)b.append(s)
        b.append(node('span',value?lookName(key,value):auto))
        chips.append(b)
      }
      const row=$(id)
      row.setAttribute('aria-label',title)
      row.replaceChildren(node('span',title,'look-label'),chips)
    }
    $('lookLightText').textContent=lookDetail()
    const facade=look.facade?cat.facade?.[look.facade]:null
    $('lookFacadeText').textContent=typeof facade?.detail==='string'?lookName('facade',look.facade)+' · '+facade.detail:
      ready()?t('scene.the.model.picks.a2'):t('scene.keeps.the.current.facade')
    paintOpening(auto)
    paintPack(auto)
    paintPool()
    if(focus)document.querySelector(`[data-look="${CSS.escape(focus)}"]`)?.focus({preventScroll:true})
    changed()
  }
  // The "Açılış" row, and its "Kamera" row for a staged build; shown only for its films.
  function chipRow(id,title,entries,current,pick,data){
    const chips=node('div',null,'look-chips')
    for(const [value,label,detail] of entries){
      const on=current===value
      const b=button('',()=>{if(busy())return;pick(value);paintLooks();refresh()},on)
      b.type='button'
      b.dataset.look=data+':'+value
      b.setAttribute('aria-pressed',String(on))
      if(detail)b.title=detail
      b.append(node('span',label))
      chips.append(b)
    }
    const row=$(id)
    row.setAttribute('aria-label',title)
    row.replaceChildren(node('span',title,'look-label'),chips)
  }
  function paintOpening(auto){
    const cat=openingCatalog(),shown=!!cat&&openingFilm(matched?.kind)
    const camera=shown&&cameraFilm(matched?.kind)
    $('lookOpening').hidden=!shown
    $('lookCamera').hidden=!camera||opening!=='staged'
    $('lookOpeningText').hidden=!shown
    if(!shown)return
    const text=v=>typeof v?.label==='string'?v.label:null
    const builds=Object.entries(cat.builds).filter(([,v])=>text(v)).map(([k,v])=>[k,v.label,v.detail])
    chipRow('lookOpening',t('scene.opening'),[['',auto,''],...builds],opening,v=>{opening=v},
      'opening')
    const cameras=Object.entries(cat.cameras||{}).filter(([,v])=>text(v)).map(([k,v])=>[k,v.label,v.detail])
    if(opening==='staged'&&camera)chipRow('lookCamera',t('scene.camera'),cameras,openingCamera,v=>{
      openingCamera=v},'camera')
    const detail=opening==='staged'&&camera?cat.cameras?.[openingCamera]?.detail:opening?cat.builds[opening]?.detail:null
    $('lookOpeningText').textContent=opening&&typeof detail==='string'?
      text(cat.builds[opening])+' · '+detail:
      ready()?t('scene.the.model.picks.an'):t('scene.keeps.the.current.opening')
  }
  function switchTo(next){
    if(busy()||!matched)return
    tab=next
    draw()
  }
  function choose(key,id){
    if(busy())return
    if(id)overrides[key]=id
    else delete overrides[key]
    if(key==='kind'&&id&&!supportsCinema(id)&&overrides.quality==='cinema')delete overrides.quality
    // The edited film has sizes, every other shot has qualities.
    if(key==='kind'&&!ownStyles&&(id==='edit')!==Object.hasOwn(sizes,overrides.quality))delete overrides.quality
    refresh()
  }
  // Çevre shows the house with the facade chosen one question earlier, when that photo exists,
  // and with the reflecting pool while "Havuz ekle" is chosen.
  function gardenPhoto(id){
    const name='env-'+(look.facade||'base')+'-'+id+(pool?'-pool':'')
    return Array.isArray(catalog.previews)&&catalog.previews.includes(name)?'/catalog/preview/'+name+'.webp':null
  }
  function tile(id,title,group,key,label){
    const b=$(id)
    const caption=node('span')
    caption.append(node('em',title),node('strong',label))
    b.replaceChildren(picture(group==='environment'&&gardenPhoto(key)||preview(group,key),''),caption)
    b.setAttribute('aria-pressed',String(tab===group||group==='model'&&tab==='detail'))
    b.onclick=()=>switchTo(group)
  }
  function summary(){
    const {kind,quality,furnishing,environment,gardenActive}=matched
    tile('pickModel',t('scene.furniture.style'),'model',furnishing,catalog.furnishing[
      furnishing].name)
    tile('pickGarden',t('scene.surroundings'),'environment',environment,gardenActive?
      catalog.environment[environment].name:t('scene.select'))
    $('kind').value=kind
    const cinema=supportsCinema(kind)
    $('quality').replaceChildren(...Object.entries(qualities).filter(([k])=>k!=='cinema'||cinema)
      .map(([k,v])=>new Option(v,k)))
    $('quality').value=quality
    $('sceneHint').textContent=cinema?
      quality==='cinema'?t('scene.uses.cinematic.lighting.and'):
        t('scene.compare.daylight.and.cinematic'):
      planOnly(kind)?t('scene.the.garden.is.outside'):
      t('scene.lighting.and.camera.moves')
    $('autoScene').textContent=Object.keys(picks()).length?t('scene.use.brief'):t('scene.automatic')
    $('autoScene').classList.toggle('manual',!!Object.keys(picks()).length)
    $('autoScene').title=t('scene.clear.manual.choices.and')
    paintOpening(ready()?t('scene.let.the.model.choose'):t('scene.keep.current'))
    paintPack(ready()?t('scene.let.the.model.choose'):t('scene.keep.current'))
  }
  function gallery(){
    const key=category()
    const entries=key==='quality'?lights:catalog[key]
    const selected=key==='quality'?(matched.quality==='cinema'?'cinema':'draft'):matched[key]
    const current=entries[selected]
    const src=id=>tab==='environment'&&gardenPhoto(id)||(tab==='light'?preview('light-'+entries[id].image,matched.furnishing):preview(tab,id))
    const title=tab==='detail'?t('scene.upholstery',{name:current.name}):current.name
    const hero=$('hero')
    const caption=node('div')
    const info=tab==='light'?t('scene.avlu.example',{style:catalog.furnishing[
      matched.furnishing].name,
        garden:catalog.environment.ege.name}):
      tab==='environment'&&gardenPhoto(selected)?t('scene.example.house.avlu.facade',{
        facade:look.facade?
        lookName('facade',look.facade):t('scene.current')})+(pool?' · '+t('scene.with.pool'):''):
      t('scene.avlu.example.blender')
    caption.append(node('small',info),node('strong',title))
    hero.replaceChildren(picture(src(selected),t('scene.example',{name:title})),caption)
    $('lookName').textContent=({model:t('scene.furniture.style'),detail:
      t('scene.fabric.and.materials'),environment:t('scene.surroundings2'),light:
      t('scene.lighting.comparison')})[tab]
    $('lookCount').textContent=tn('scene.count.options',Object.keys(entries).length)
    const row=$('swatches')
    row.classList.toggle('lights',key==='quality')
    row.replaceChildren(...Object.entries(entries).map(([id,item])=>{
      const chosen=id===selected&&(key!=='environment'||matched.gardenActive)
      const b=button('',()=>{
        if(key==='quality'&&!supportsCinema(matched.kind))return
        // The garden photo swaps at once; the choice itself follows the usual round trip.
        if(key==='environment')hero.querySelector('img')?.setAttribute('src',src(id))
        choose(key,id==='draft'&&matched.quality==='final'?'final':id)
      },chosen)
      b.dataset.id=id
      b.title=item.description
      b.setAttribute('aria-pressed',String(chosen))
      b.append(picture(src(id),''),node('span',item.name))
      return b
    }))
    $('lookText').textContent=tab==='detail'?t('scene.upholstery.wood.and.rug'):current.description
    // A furniture pack overrides the style cards: dim them and say so in one line.
    const overridden=key==='furnishing'&&!!activePack()
    row.classList.toggle('overridden',overridden)
    if(overridden)$('lookText').textContent=t('scene.is.selected.as.the',{
      name:packName(activePack())})
    const selectedCard=row.querySelector('.active')
    if(selectedCard&&row.scrollWidth>row.clientWidth){
      const offset=selectedCard.getBoundingClientRect().left-row.getBoundingClientRect().left
      if(offset<0||offset+selectedCard.offsetWidth>row.clientWidth)row.scrollLeft+=offset-(row.clientWidth-selectedCard.offsetWidth)/2
    }
  }
  function draw(){
    const plan=tab==='plan'
    if(tab==='light'&&!supportsCinema(matched.kind))tab='model'
    const menu=Object.entries(tabs).filter(([key])=>key!=='light'||supportsCinema(matched.kind))
    $('lookTabs').replaceChildren(...menu.map(([key,label])=>{
      const b=button(label,()=>switchTo(key),key===tab)
      b.setAttribute('aria-pressed',String(key===tab))
      return b
    }))
    $('lookbook').hidden=false
    $('lookbook').classList.toggle('showPlan',plan)
    $('visual').hidden=!plan
    $('caption').hidden=true
    if(plan)planView(selectedFloor)
    else{
      $('tabs').replaceChildren()
      $('frames').replaceChildren()
      gallery()
    }
    summary()
    changed()
  }
  async function match(){
    const n=++request
    const defaults={furnishing:base.furnishing,environment:base.environment}
    let next
    try{
      next=await api('flow/suggest',{defaults,prompt:briefText(),options:options()})
    }catch(e){
      if(n===request)throw e
      return
    }
    if(n!==request)return
    $('error').hidden=true
    $('error').textContent=''
    if(next.quality==='cinema'&&!supportsCinema(next.kind)){
      delete overrides.quality
      return match()
    }
    matched=next
    const focused=document.activeElement
    const id=focused?.dataset.id
    draw()
    if(id)Array.from($('swatches').children).find(b=>b.dataset.id===id)?.focus({preventScroll:true})
  }
  function refresh(delay=0){
    clearTimeout(timer)
    request++
    timer=setTimeout(()=>{
      const current=match()
      const n=request
      current.catch(e=>{
        if(n!==request)return
        $('error').hidden=false
        $('error').textContent=e.message
      })
    },delay)
  }
  $('prompt').oninput=()=>refresh(180)
  function shotLabels(){
    const select=$('kind'),chosen=select.value
    select.replaceChildren(...Object.entries(kinds).map(([id,title])=>new Option(title,id)))
    if(chosen)select.value=chosen
  }
  shotLabels()
  $('kind').onchange=()=>choose('kind',$('kind').value)
  $('quality').onchange=()=>{
    if(supportsCinema(matched.kind))tab='light'
    choose('quality',$('quality').value)
  }
  $('floor').onchange=()=>{
    selectedFloor=Number($('floor').value)
    tab='plan'
    refresh()
  }
  $('autoScene').onclick=()=>{
    overrides={}
    $('floor').value=''
    selectedFloor=0
    refresh()
  }
  paintLooks()
  $('pack').hidden=textures.complete
  $('pack').textContent=t('scene.the.catalog.uses.scanned')
  return {
    async film(id,about=offer){
      film=id
      offer=about
      newGarden()
      await match()
    },
    async begin(plan,uploaded,style='',about=null){
      base=plan
      film=style
      offer=about
      newGarden()
      overrides={}
      look={}
      opening=''
      openingCamera='auto'
      pack=''
      pool=plan?.site?.pool===true
      paintLooks()
      matched=null
      selectedFloor=0
      tab=uploaded||!ownStyles?'plan':'model'
      await match()
    },
    close(){
      clearTimeout(timer)
      request++
      $('lookbook').hidden=true
      $('visual').hidden=false
    },
    async open(){
      clearTimeout(timer)
      await match()
    },
    async prepare(){
      clearTimeout(timer)
      await match()
      return options()
    },
    refresh,
    language(active){
      const quality=$('quality').value
      shotLabels()
      $('pack').textContent=t('scene.the.catalog.uses.scanned')
      if(active&&matched){
        const kind=$('kind').value
        paintLooks()
        draw()
        if(kind)$('kind').value=kind
        if(quality)$('quality').value=quality
      }
    },
    // The request wizard shows the gallery that belongs to its current question.
    view(next){
      if(!matched||!Object.hasOwn(tabs,next))return
      tab=next
      draw()
    },
    // Read-only view of the current choices for the wizard summary; options() stays the request.
    picked(){
      return {matched,film,garden:{...garden,text:gardenText(garden,catalog.garden||{})},look:{
        ...look},pack,pool,active:activePack(),packName,auto:ready()?t('scene.model.chooses'):
        t('scene.keep.current2')}
    },
    // Repaint the look rows when the model status changes ("Model seçsin" / "Değiştirme").
    looks:paintLooks,
    // Size of the edited film.
    size(id){choose('quality',id)},
    // The switches again after the page was locked.
    gardenSwitches:gardenBox,
  }
}
