// The large catalogue is always a rendered example. Only the approval step
// displays actual samples from the uploaded geometry.
export function scenePicker({$,node,picture,button,api,planView,catalog,qualities,kinds,textures,busy}){
  const tabs={plan:'Plan',model:'Mobilya',detail:'Doku',environment:'Çevre',light:'Işık'}
  const lights={
    draft:{name:'Gün ışığı',description:'Geniş ve yumuşak gün ışığı. Taslak ve yüksek kalitede aynı ışık kullanılır.',image:'day'},
    cinema:{name:'Sinematik',description:'Yönlü güneş, yaprak gölgeleri ve kameraya göre odak. İç mekân görseli ve klibinde kullanılabilir.',image:'cinema'}
  }
  let base,tab='model',matched,overrides={},request=0,timer,selectedFloor=0
  const planOnly=kind=>['iso','top','orbit','assembly'].includes(kind)
  const supportsCinema=kind=>['interior','clip'].includes(kind)
  const preview=(category,id)=>'/catalog/'+category+'-'+id+'.webp'
  const category=()=>tab==='environment'?'environment':tab==='light'?'quality':'furnishing'
  function options(){
    const values={...overrides}
    if($('floor').value!=='')values.floor=Number($('floor').value)
    return values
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
    refresh()
  }
  function tile(id,title,group,key,label){
    const b=$(id)
    const caption=node('span')
    caption.append(node('em',title),node('strong',label))
    b.replaceChildren(picture(preview(group,key),''),caption)
    b.setAttribute('aria-pressed',String(tab===group||group==='model'&&tab==='detail'))
    b.onclick=()=>switchTo(group)
  }
  function summary(){
    const {kind,quality,furnishing,environment,gardenActive}=matched
    tile('pickModel','Mobilya','model',furnishing,catalog.furnishing[furnishing].name)
    tile('pickGarden','Çevre','environment',environment,gardenActive?catalog.environment[environment].name:'Seç')
    $('kind').value=kind
    const cinema=supportsCinema(kind)
    $('quality').replaceChildren(...Object.entries(qualities).filter(([k])=>k!=='cinema'||cinema)
      .map(([k,v])=>new Option(v,k)))
    $('quality').value=quality
    $('sceneHint').textContent=cinema?
      quality==='cinema'?'Sinematik ışık ve alan derinliği uygulanır.':'Işık sekmesinde gün ışığı ve sinematik çekimi karşılaştır.':
      planOnly(kind)?'Bu çekimde bahçe görünmez. İç mekân veya tur seçerek çevreyi de gör.':
      'Turun ışığı ve kamera hareketleri çekime göre ayarlanır.'
    $('autoScene').textContent=Object.keys(options()).length?'Metinden seç':'Otomatik'
    $('autoScene').classList.toggle('manual',!!Object.keys(options()).length)
    $('autoScene').title='Elle seçimleri temizle ve yazdığım isteği kullan'
  }
  function gallery(){
    const key=category()
    const entries=key==='quality'?lights:catalog[key]
    const selected=key==='quality'?(matched.quality==='cinema'?'cinema':'draft'):matched[key]
    const current=entries[selected]
    const src=id=>tab==='light'?preview('light-'+entries[id].image,matched.furnishing):preview(tab,id)
    const title=tab==='detail'?current.name+' · Döşeme':current.name
    const hero=$('hero')
    const caption=node('div')
    const info=tab==='light'?'Avlu örneği · '+catalog.furnishing[matched.furnishing].name+' · Ege':'Avlu örneği · Blender'
    caption.append(node('small',info),node('strong',title))
    hero.replaceChildren(picture(src(selected),title+' örneği'),caption)
    $('lookName').textContent=({model:'Mobilya tarzı',detail:'Kumaş ve malzeme',environment:'Çevre tasarımı',light:'Işık karşılaştırması'})[tab]
    $('lookCount').textContent=Object.keys(entries).length+' seçenek'
    const row=$('swatches')
    row.classList.toggle('lights',key==='quality')
    row.replaceChildren(...Object.entries(entries).map(([id,item])=>{
      const chosen=id===selected&&(key!=='environment'||matched.gardenActive)
      const b=button('',()=>{
        if(key==='quality'&&!supportsCinema(matched.kind))return
        choose(key,id==='draft'&&matched.quality==='final'?'final':id)
      },chosen)
      b.dataset.id=id
      b.title=item.description
      b.setAttribute('aria-pressed',String(chosen))
      b.append(picture(src(id),''),node('span',item.name))
      return b
    }))
    $('lookText').textContent=tab==='detail'?'Döşeme, ahşap ve halı detayı. Kartı seçtiğinde mobilya tarzı da değişir.':current.description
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
  }
  async function match(){
    const n=++request
    const defaults={furnishing:base.furnishing,environment:base.environment}
    let next
    try{
      next=await api('flow/suggest',{defaults,prompt:$('prompt').value,options:options()})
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
  $('kind').replaceChildren(...Object.entries(kinds).map(([id,title])=>new Option(title,id)))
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
  $('pack').hidden=textures.complete
  $('pack').textContent='Katalog taranmış dokularla hazırlandı. Bu kurulumda eksik dokular için yerleşik malzemeler kullanılır.'
  return {
    async begin(plan,uploaded){
      base=plan
      overrides={}
      matched=null
      selectedFloor=0
      tab=uploaded?'plan':'model'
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
  }
}
