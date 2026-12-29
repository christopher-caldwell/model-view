// Capture the displayed revision and part list together, even if a new edit arrives.
export function setupExport(api, current) {
 const dialog=document.querySelector('#exportDialog')
 const find=s=>dialog.querySelector(s)
 const list=find('#exportParts'),format=find('select'),save=find('.primary')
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
 const chosen=()=>inputs.filter(i=>i.checked).map(i=>i.value)
 function refresh(message){
  const count=chosen().length
  toggle.textContent=count===inputs.length?'Clear all':'Select all'
  toggle.hidden=inputs.length<2
  save.disabled=!count||busy
  save.textContent=busy?'Saving…':'Save '+(format.value==='3mf'?'3MF':count>1?'STL files (.zip)':'STL')
  status.textContent=message||(inputs.length?'':'This edit has no printable parts.')
 }
 dialog.onchange=()=>refresh()
 toggle.onclick=()=>{
  const all=chosen().length===inputs.length
  for(const input of inputs)input.checked=!all
  refresh()
 }
 document.querySelector('#export').onclick=()=>{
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
  refresh()
  dialog.showModal()
 }
 dialog.oncancel=e=>{if(busy)e.preventDefault()}
 cancel.onclick=()=>dialog.close()
 save.onclick=async()=>{
  if(busy||!chosen().length)return
  busy=cancel.disabled=find('fieldset').disabled=true
  refresh()
  try{
   const {file,reveal:handle}=await api('export',{v:edit,format:format.value,parts:chosen()})
   save.hidden=find('fieldset').hidden=true
   cancel.textContent='Done'
   key=handle
   reveal.hidden=!key
   receipt='Saved '+file+' in Downloads → Model View.'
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
