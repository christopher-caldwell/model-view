// Capture the displayed revision and part list together, even if a new edit arrives.
export function setupExport(api, current) {
 const dialog=document.querySelector('#exportDialog')
 const find=s=>dialog.querySelector(s)
 const list=find('#exportParts'),format=find('#exportFormat'),save=find('.primary')
 const status=find('[role=status]'),cancel=find('#cancelExport'),toggle=find('#toggleParts')
 const reveal=find('#revealExport')
 let edit,inputs=[],busy=false,key,receipt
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
 function refresh(message){
  const count=chosen().length
  toggle.textContent=count===inputs.length?'Clear all':'Select all'
  toggle.hidden=inputs.length<2
  const bambu=format.value==='bambu',p=profile()
  settings.hidden=!bambu
  if(bambu){
   const m=prefs.machines[p.machine]
   summary.textContent=m?[m.model.replace(/^Bambu Lab /,''),m.nozzle+' mm',p.plate,p.process.split(' @')[0],p.filament.split(' @')[0]].filter(Boolean).join(' · '):'Choose printer settings'
  }
  hint.textContent=bambu?'Bambu Studio arranges the parts. Review placement and supports before slicing.':originalHint
  save.disabled=!count||busy||loading||(bambu&&!Object.values(p).every(Boolean))
  save.textContent=busy?'Saving…':loading?'Loading…':'Save '+(bambu?'project':format.value==='3mf'?'3MF':count>1?'STL files (.zip)':'STL')
  status.textContent=message||(inputs.length?'':'This edit has no printable parts.')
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
  find('small').textContent=snapshot.title+' · Edit '+edit
  list.replaceChildren()
  inputs=snapshot.names.map(name=>{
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
  format.value='3mf'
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
   format.value=prefs.format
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
  if(save.disabled)return
  busy=cancel.disabled=find('fieldset').disabled=true
  refresh()
  try{
   const {file,reveal:handle,preferenceError}=await api('export',{v:edit,format:format.value,parts:chosen(),profile:format.value==='bambu'?profile():undefined})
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
