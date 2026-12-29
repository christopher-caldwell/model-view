// Capture the displayed revision and part list together, even if a new edit arrives.
export function setupExport(api, current) {
 const dialog=document.querySelector('#exportDialog')
 const find=s=>dialog.querySelector(s)
 const list=find('#exportParts'),format=find('#exportFormat'),save=find('.primary')
 const status=find('[role=status]'),cancel=find('#cancelExport'),toggle=find('#toggleParts')
 const original=find('[value=original]'),reveal=find('#revealExport')
 let multi=false,edit,inputs=[],busy=false,key,receipt
 reveal.onclick=async()=>{
  const request=key
  reveal.disabled=true
  status.textContent=receipt
  try{
   await api('reveal',{key:request})
  }catch(err){
   if(request===key)status.textContent=receipt+' '+err.message
  }finally{
   reveal.disabled=false
  }
 }
 const settings=find('#printerSettings'),summary=find('summary'),hint=find('#exportHint')
 const originalHint=hint.textContent,native=format.querySelector('[value=bambu]')
 const fields=['machine','plate','process','filament']
 let prefs,loading=false,generation=0
 const profile=()=>Object.fromEntries(fields.map(k=>[k,find('#'+k).value]))
 function options(k,choices,value){
  const select=find('#'+k)
  select.replaceChildren(new Option('Choose…',''))
  for(const name of choices)select.add(new Option(name==='High Temp Plate'?'Smooth PEI / High Temp Plate':name,name))
  select.value=choices.includes(value)?value:''
 }
 function configure(p){
  const m=prefs.machines[p.machine]
  options('machine',Object.keys(prefs.machines),p.machine)
  options('plate',prefs.plates,p.plate)
  options('process',m?.process||[],p.process||m?.default)
  options('filament',m?.filament||[],p.filament)
  settings.open=!Object.values(profile()).every(Boolean)
 }
 find('#machine').onchange=()=>{
  configure({machine:find('#machine').value})
  settings.open=true
 }
 find('#detectPrinter').onclick=()=>{
  configure(prefs.detected)
  settings.open=true
  refresh()
 }
 const chosen=()=>inputs.filter(i=>i.checked).map(i=>i.value)
 const check=find('#checkParts'),results=find('#checkResults')
 const slice=find('#sliceCheck')
 let scan=0,checked
 function advice(p){
  if(p.issue)return p.part+' · '+p.issue
  const warnings=[]
  if(!p.bedContactMm2)warnings.push('No flat bed contact')
  if(p.steepAreaMm2)warnings.push('Review supports for '+Number(p.steepAreaMm2.toPrecision(3))+' mm² of overhang')
  if(p.alternative)warnings.push('Try '+p.alternative+' down to reduce overhangs')
  return warnings.length?p.part+' · '+warnings.join('. '):''
 }
 slice.onclick=async()=>{
  const id=++scan
  busy=save.disabled=cancel.disabled=find('fieldset').disabled=true
  checked=undefined
  save.textContent='Save project'
  hint.hidden=true
  results.textContent='Slicing locally in Studio…'
  try{
   const result=await api('slice-check',{v:edit,parts:chosen(),profile:profile()})
   if(id!==scan)return
   checked=result.checked
   if(checked)save.textContent='Save tested layout'
   const notes=result.geometry.parts.map(advice).filter(Boolean)
   results.textContent=result.plates.map(p=>'Plate '+p.plate+' · '+Math.ceil(p.seconds/60)+' min · '+p.grams+' g · '+(p.supports?'supports used':'no supports used')+'\n'+p.parts.join(', ')).concat(notes,result.limits).join('\n')
  }catch(err){results.textContent=err.message}
  finally{busy=save.disabled=cancel.disabled=find('fieldset').disabled=false;check.disabled=false}
 }
 check.onclick=async()=>{
  const id=++scan
  check.disabled=true
  results.textContent='Checking selected parts…'
  try{
   const report=await api('preflight',{v:edit,parts:chosen()})
   if(id!==scan)return
   results.textContent=report.parts.map(p=>advice(p)||p.part+' · No steep overhangs detected').join('\n')+'\n'+report.limits
  }catch(err){if(id===scan)results.textContent=err.message}
  finally{if(id===scan)check.disabled=false}
 }
 function refresh(message){
  ++scan
  checked=undefined
  hint.hidden=false
  results.textContent=''
  check.hidden=format.value==='original'
  check.disabled=!chosen().length||busy||loading
  const count=chosen().length
  toggle.textContent=count===inputs.length?'Clear all':'Select all'
  const exact=format.value==='original'
  toggle.hidden=inputs.length<2||exact
  list.hidden=exact
  const bambu=format.value==='bambu',p=profile()
  slice.hidden=!bambu;settings.hidden=!bambu
  if(bambu){
   const m=prefs.machines[p.machine]
   summary.textContent=m?[m.model.replace(/^Bambu Lab /,''),m.nozzle+' mm',p.plate,p.process.split(' @')[0],p.filament.split(' @')[0]].filter(Boolean).join(' · '):'Choose printer settings'
  }
  hint.textContent=bambu?'Bambu Studio arranges the parts. Review placement and supports before slicing.':originalHint
  if(exact)hint.textContent=multi?'Save all original files unchanged in a ZIP. Numbered filenames keep duplicates separate.':'Save an unchanged copy of the complete imported file, including any original settings.'
  else if(!original.hidden)hint.textContent+=' This creates a new layout. Choose Original file to keep the imported layout and settings.'
  save.disabled=(!count&&!exact)||busy||loading||(bambu&&!Object.values(p).every(Boolean))
  slice.disabled=save.disabled
  save.textContent=busy?'Saving…':loading?'Loading…':'Save '+(exact?'original':bambu?'project':format.value==='3mf'?'3MF':count>1?'STL files (.zip)':'STL')
  status.textContent=message||(inputs.length||exact?'':'This edit has no printable parts.')
 }
 dialog.onchange=()=>refresh()
 toggle.onclick=()=>{
  const all=chosen().length===inputs.length
  for(const input of inputs)input.checked=!all
  refresh()
 }
 document.querySelector('#export').onclick=async()=>{
  const generationAtOpen=++generation
  key=null
  reveal.hidden=true
  const snapshot=current()
  edit=snapshot.edit
  original.hidden=original.disabled=!snapshot.importInfo
  multi=!!snapshot.importInfo?.sources
  const groups=new Map()
  for(const [i,source] of (snapshot.importInfo?.sources||[]).entries()){
   for(const id of Object.keys(source.instances)){
    const plate=source.plates[snapshot.plates[id]]
    groups.set(id,(i+1)+' · '+source.name+(plate?' · Plate '+plate:''))
   }
  }
  if(snapshot.importInfo)original.textContent=multi?'Original files (ZIP)':'Original '+snapshot.importInfo.format.toUpperCase()
  find('small').textContent=snapshot.title+' · Edit '+edit
  list.replaceChildren()
  let previousPlate
  inputs=[...snapshot.names].sort((a,b)=>(snapshot.plates[a]||0)-(snapshot.plates[b]||0)).map(name=>{
   const plate=groups.get(name)||(snapshot.plates[name]?'Plate '+snapshot.plates[name]:'')
   if(plate&&plate!==previousPlate){
    const heading=document.createElement('div')
    heading.className='plate'
    heading.textContent=plate
    list.append(heading)
    previousPlate=plate
   }
   const label=document.createElement('label'),input=document.createElement('input')
   input.type='checkbox'
   input.value=name
   input.checked=true
   const text=name.replace(/[_.-]+/g,' ').trim()||name
   label.append(input,text[0].toUpperCase()+text.slice(1))
   label.title=name
   list.append(label)
   return input
  })
  find('fieldset').hidden=false
  cancel.textContent='Cancel'
  save.hidden=false
  loading=true
  format.value=snapshot.importInfo?'original':'3mf'
  format.disabled=true
  refresh()
  dialog.showModal()
  try{
   const next=await api('printer')
   if(generationAtOpen!==generation)return
   prefs=next
   native.disabled=native.hidden=!Object.keys(prefs.machines).length
   configure(prefs.profile)
   find('#detectPrinter').hidden=!prefs.detected.machine
   format.value=snapshot.importInfo?'original':prefs.format
  }catch{
   if(generationAtOpen===generation)native.disabled=native.hidden=true
  }finally{
   if(generationAtOpen===generation){
    loading=format.disabled=false
    refresh()
   }
  }
 }
 dialog.oncancel=e=>{if(busy)e.preventDefault()}
 cancel.onclick=()=>dialog.close()
 save.onclick=async()=>{
  if(busy||save.disabled)return
  const tested=checked
  busy=cancel.disabled=find('fieldset').disabled=true
  refresh()
  try{
   const {file,reveal:handle,preferenceError}=await api('export',{checked:tested,v:edit,format:format.value,parts:chosen(),profile:format.value==='bambu'?profile():undefined})
   save.hidden=find('fieldset').hidden=true
   cancel.textContent='Done'
   key=handle
   reveal.hidden=!key
   receipt='Saved '+file+' in Downloads → Model View.'
   if(preferenceError)receipt+=' Could not remember settings.'
   status.textContent=receipt
   cancel.disabled=false
   cancel.focus()
  }catch(err){
   status.textContent=err.message
  }finally{
   busy=cancel.disabled=find('fieldset').disabled=false
   refresh(status.textContent)
  }
 }
}
