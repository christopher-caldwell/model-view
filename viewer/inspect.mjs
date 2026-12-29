import * as T from 'three'
import {rotor} from './motion.mjs'

const $=s=>document.querySelector(s)
const el=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text})
const label=id=>id.replace(/[_.-]+/g,' ')
const vector=()=>new T.Vector3()

// Inspection runs in a temporary scene, leaving selectable meshes and model poses untouched.
export function inspection({scene,cam,orbit,renderer,api,render,state,prepare}){
 const trigger=$('#viewTools'),menu=$('#viewMenu'),dock=$('#dock'),controls=$('#controls'),info=$('#readout')
 const group=new T.Group()
 scene.add(group)
 let current=null,gen=0
 const active=()=>!!current
 function hide(){
  menu.hidden=true
  trigger.setAttribute('aria-expanded','false')
 }
 function clear(){
  group.traverse(m=>{
   if(m.userData.owned)m.geometry.dispose()
   m.material?.dispose()
  })
  group.clear()
 }
 function close(){
  hide()
  if(!current)return
  current.listeners?.abort()
  gen++
  $('#overlayPhoto')?.remove()
  renderer.localClippingEnabled=false
  clear()
  current.assembly.visible=current.markers.visible=current.evidence.visible=true
  cam.clearViewOffset()
  cam.zoom=current.zoom
  cam.updateProjectionMatrix()
  current=null
  dock.hidden=true
  document.body.classList.remove('inspecting')
  render()
  trigger.focus({preventScroll:true})
 }
 $('#finish').onclick=close
 function button(text,fn,parent=controls){
  const b=el('button',text)
  b.onclick=fn;parent.append(b);return b
 }
 function options(items,change){
  const row=el('div','')
  row.className='segments'
  controls.append(row)
  const select=index=>{
   Array.from(row.children).forEach((b,i)=>b.setAttribute('aria-pressed',String(index===i)))
   change(index)
  }
  items.forEach((name,i)=>button(name,()=>select(i),row))
  return select
 }
 function slider(name,value,fn){
  const range=Object.assign(el('input',''),{type:'range',min:0,max:100,step:0.5,value})
  range.setAttribute('aria-label',name)
  range.oninput=()=>fn(+range.value/100)
  controls.append(range)
  return range
 }
 function draw(part,geometry,material,owned=true){
  const m=new T.Mesh(geometry,material)
  m.userData.owned=owned
  part.add(m)
  return m
 }
 function geometry(points,indices){
  const g=new T.BufferGeometry()
  g.setAttribute('position',new T.Float32BufferAttribute(points,3))
  if(indices)g.setIndex(indices)
  return g
 }
 function copyParts(){
  const clones=new Map()
  for(const [id,root] of current.parts){
   const part=new T.Group()
   root.userData.rest.decompose(part.position,part.quaternion,part.scale)
   for(const m of root.children){
    const material=m.material.clone()
    material.color.set(m.userData.color)
    const clone=draw(part,m.geometry,material,false)
    clone.userData.face=m.userData.f
    const edge=m.children[0]
    clone.add(new T.LineSegments(edge.geometry,edge.material.clone()))
   }
   group.add(part);clones.set(id,part)
  }
  return clones
 }
 function ghost(root,opacity){
  root.traverse(m=>{
   if(!m.material)return
   m.material.transparent=true;m.material.depthWrite=false
   m.material.opacity=m.isLine?opacity*.6:opacity
  })
 }
 function section(){
  const clones=copyParts()
  const bounds=new T.Box3().setFromObject(group)
  const plane=new T.Plane()
  const caps=[]
  // Count front/back crossings per part, then fill only inside its cut contour.
  let order=0
  renderer.localClippingEnabled=true
  for(const root of clones.values()){
   const stencil=new T.Group()
   stencil.renderOrder=++order
   group.add(stencil)
   for(const mesh of root.children){
    mesh.material.clippingPlanes=[plane]
    mesh.children[0].material.clippingPlanes=[plane]
    for(const side of [T.BackSide,T.FrontSide]){
     const op=side===T.BackSide?T.IncrementWrapStencilOp:T.DecrementWrapStencilOp
     const mask=draw(stencil,mesh.geometry,new T.MeshBasicMaterial({
      side,depthWrite:false,depthTest:false,colorWrite:false,stencilWrite:true,
      stencilFunc:T.AlwaysStencilFunc,stencilZPass:op,clippingPlanes:[plane]
     }),false)
     mask.position.copy(root.position);mask.quaternion.copy(root.quaternion)
    }
   }
   const size=bounds.getSize(vector()).length()*2
   const cap=draw(stencil,new T.PlaneGeometry(size,size),new T.MeshBasicMaterial({
    side:T.DoubleSide,color:root.children[0].material.color.clone().lerp(new T.Color(0xffffff),.18),
    stencilWrite:true,stencilRef:0,stencilFunc:T.NotEqualStencilFunc,
    stencilFail:T.ZeroStencilOp,stencilZFail:T.ZeroStencilOp,stencilZPass:T.ZeroStencilOp
   }))
   cap.renderOrder=1
   caps.push(cap)
  }
  let axis=2,flip=1
  function cut(){
   const low=bounds.min.getComponent(axis),high=bounds.max.getComponent(axis)
   const at=low+(high-low)*Number(range.value)/100
   plane.normal.set(0,0,0).setComponent(axis,-flip);plane.constant=at*flip
   for(const cap of caps){
    bounds.getCenter(cap.position).setComponent(axis,at)
    cap.quaternion.setFromUnitVectors(new T.Vector3(0,0,1),plane.normal)
   }
   info.textContent='XYZ'[axis]+' = '+at.toFixed(2)+' mm'
   render()
  }
  const select=options(['X','Y','Z'],i=>{axis=i;cut()})
  const range=slider('Cut position',50,cut)
  button('Flip',()=>{flip*=-1;cut()})
  select(2)
 }
 function explode(){
  const clones=copyParts()
  const bounds=new T.Box3().setFromObject(group),center=bounds.getCenter(vector())
  const scale=bounds.getSize(vector()).length()
  const items=[...clones.values()].map((p,i)=>{
   const d=new T.Box3().setFromObject(p).getCenter(vector()).sub(center)
   if(d.length()<scale*.01)d.set(0,0,0)
   return {p,home:p.position.clone(),d:d.normalize(),i}
  })
  const spread=t=>{
   for(const {p,home,d,i} of items){
    const delta=axis===0?d:vector().setComponent(axis-1,(i-(items.length-1)/2)*2/(items.length-1))
    p.position.copy(home).addScaledVector(delta,scale*t)
   }
   cam.zoom=current.zoom/(1+1.5*t);cam.updateProjectionMatrix()
   info.textContent='Spacing · '+Math.round(t*100)+'%'
   render()
  }
  let axis=0
  const select=options(['Auto','X','Y','Z'],i=>{axis=i;spread(range.value/100)})
  const range=slider('Spacing',40,spread)
  select(items.some((a,i)=>items.slice(i+1).some(b=>b.d.distanceTo(a.d)<.05))?1:0)
 }
 function parts(){
  const clones=copyParts()
  const search=el('input','')
  search.type='search';search.placeholder='Find a part';search.setAttribute('aria-label','Find a part')
  const list=el('div','');list.className='partList'
  controls.append(search,list)
  let picked=null,context=false
  const subset=el('select','')
  subset.setAttribute('aria-label','Part section')
  controls.append(subset)
  const sections=id=>current.features[current.parts.get(id).children[0].userData.shape]||{}
  subset.onchange=update
  function choose(id){
   picked=picked===id?null:id
   subset.replaceChildren(new Option('Entire part',''))
   if(picked){
    const nodes=sections(id)
    for(const [key,node] of Object.entries(nodes)){
     if(node.faces.length===clones.get(id).children.length)continue
     let text=node.label
     for(let parent=node.parent;parent;parent=nodes[parent].parent)text=nodes[parent].label+' › '+text
     subset.add(new Option(text,key))
    }
   }
   update()
  }
  const surrounding=button('Show context',()=>{context=!context;update()})
  function update(){
   subset.hidden=subset.length<2
   const faces=subset.value?new Set(sections(picked)[subset.value].faces):null
   surrounding.hidden=!picked
   surrounding.setAttribute('aria-pressed',String(context))
   for(const [id,root] of clones){
    root.visible=!picked||context||picked===id
    for(const child of root.children){
     const outside=picked===id&&faces&&!faces.has(child.userData.face)
     child.visible=!outside||context
     const faded=context&&picked&&(picked!==id||outside)
     child.traverse(m=>{
     if(!m.material)return
     m.material.transparent=!!faded||!!m.isLine
     m.material.opacity=faded?.12:m.isLine?.29:1
     m.material.depthWrite=!faded
     })
    }
   }
   for(const b of list.children)b.setAttribute('aria-pressed',String(picked===b.dataset.id))
   info.textContent=picked?(context?'Highlighted · ':'Isolated · ')+label(picked)+(subset.value?' › '+subset.selectedOptions[0].text:''):clones.size+' parts · choose one to isolate'
   render()
  }
  for(const id of clones.keys()){
   const b=button(label(id),()=>choose(id),list)
   b.dataset.id=id
   b.textContent=b.textContent[0].toUpperCase()+b.textContent.slice(1)
  }
  search.oninput=()=>{
   for(const b of list.children)b.hidden=!b.textContent.toLowerCase().includes(search.value.trim().toLowerCase())
   info.textContent=list.querySelector('button:not([hidden])')?'':'No matching parts'
  }
  update()
 }
 function compare(){
  const {v,rows,source}=current
  const entries=rows.filter(r=>r.v!==v).sort((a,b)=>b.v-a.v)
  const dropdown=el('select','')
  dropdown.setAttribute('aria-label','Compare from')
  for(const r of entries)dropdown.add(new Option('Edit '+r.v+' · '+r.note,r.v))
  dropdown.value=(entries.find(r=>r.v<v)||entries[0]).v
  controls.append(dropdown)
  let data,previous,loading,mode
  const switchTo=options(['Before','Changes','After'],i=>{mode=i;refresh()})
  function refresh(){
   clear()
   if(mode===2){copyParts();info.textContent='Edit '+v;render();return}
   if(mode===0&&previous){
    for(const [id,inst] of Object.entries(previous.instances)){
     const pose=source?null:previous.assembly?.[id]
     const part=new T.Group()
     part.position.fromArray(pose?.originMm||inst.origin)
     part.rotation.set(...(pose?.rotationDeg||[0,0,inst.yaw]).map(x=>x*Math.PI/180),'ZYX')
     group.add(part)
     for(const [,points,ids] of Object.values(previous.shapes[inst.shape])){
      const g=geometry(points,ids);g.computeVertexNormals()
      draw(part,g,new T.MeshStandardMaterial({color:current.parts.get(id)?.children[0].userData.color??0x879fb4,side:T.DoubleSide}))
     }
    }
    info.textContent='Edit '+dropdown.value;render();return
   }
   copyParts()
   if(!data||mode===0){info.textContent=loading;render();return}
   ghost(group,.12)
   const count=new Set()
   info.replaceChildren()
   for(const [key,color] of [['added',0x059669],['removed',0xe34557]]){
    let volume=0
    for(const patch of data[key]){
     volume+=patch.volumeMm3;count.add(patch.part)
     const g=geometry(patch.points,patch.indices)
     draw(group,g,new T.MeshStandardMaterial({color,flatShading:true,side:T.DoubleSide}))
    }
    if(volume===0)continue
    const tag=el('span',(key==='added'?'+':'−')+Number(volume.toPrecision(4))+' mm³ '+key)
    tag.className=key;info.append(tag)
   }
   info.append(el('div',data.skipped.length?'Incomplete · '+data.skipped.length+' parts unavailable':count.size?count.size+' changed · '+data.unchanged+' unchanged':'No solid difference'))
   render()
  }
  dropdown.onchange=async()=>{
   const key=++gen,before=+dropdown.value
   data=previous=null;loading='Comparing placed parts…'
   switchTo(1)
   try{
    const old=await api('scene',{v:before})
    if(key!==gen)return
    previous=old
    if(mode===0)refresh()
    const result=await api('compare',{before,v,source})
    if(key!==gen)return
    data=result
   }catch{if(key!==gen)return;loading='Comparison unavailable · use Before and After'}
   refresh()
  }
  dropdown.onchange()
 }
 function motion(){
  const clones=copyParts()
  const drives=Object.entries(current.motion).map(([id,spec])=>{
   const root=clones.get(id);root.updateMatrix()
   return rotor(root,spec)
  })
  let first=Object.keys(current.motion)[0],second
  const ids=[...clones.keys()]
  let spec,seconds,time=0,highlight=null,check,sweep,limit=1
  const reset=()=>{
   gen++
   if(highlight){group.remove(highlight);highlight.geometry.dispose();highlight.material.dispose();highlight=null}
   if(check)check.disabled=sweep.disabled=false
  }
  const move=t=>{
   reset()
   t=Math.min(limit,Math.max(0,t))
   range.value=t*100
   range.setAttribute('aria-valuetext',(t*seconds).toFixed(2)+' seconds')
   time=t*seconds;drives.forEach(d=>d(time))
   const angle=t*(spec.angleDeg||360*Math.sign(spec.rpm))
   const travel=spec.pitchMm?angle/360*spec.pitchMm:t*spec.travelMm
   const position=spec.travelMm?travel.toFixed(1)+' mm':Math.round(angle)+'°'+(spec.pitchMm?' · '+travel.toFixed(2)+' mm':'')
   info.textContent=time.toFixed(2)+' s · '+position+(limit<1?' · limited by sampled overlap':' · drag moving part horizontally')
   render()
  }
  const configure=()=>{
   spec=current.motion[first]
   seconds=spec.seconds||60/Math.abs(spec.rpm)
   limit=1
   if(sweep)sweep.textContent='Check travel'
   move(0)
  }
  if(ids.length>2||Object.keys(current.motion).length>1){
   const pick=el('select','')
   pick.setAttribute('aria-label','Moving part')
   for(const id of Object.keys(current.motion))pick.add(new Option(label(id),id))
   const other=el('select','')
   other.setAttribute('aria-label','Check against')
   other.onchange=()=>{second=other.value;configure()}
   pick.onchange=()=>{
    first=pick.value;other.replaceChildren()
    for(const id of ids)if(id!==first)other.add(new Option((pick.length>1?'Against ':label(first)+' against ')+label(id),id))
    other.onchange()
   }
   if(pick.length>1)controls.append(pick)
   else other.setAttribute('aria-label','Check '+label(first)+' against')
   controls.append(other)
   queueMicrotask(()=>{if(other.isConnected)pick.onchange()})
  }
  second=ids.find(id=>id!==first)
  const range=slider('Motion position',0,move)
  const canvas=renderer.domElement,ray=new T.Raycaster()
  const signal=current.listeners.signal
  let drag
  canvas.addEventListener('pointerdown',e=>{
   if(!e.isPrimary||e.button!==0||e.shiftKey)return
   const r=canvas.getBoundingClientRect()
   ray.setFromCamera(new T.Vector2((e.clientX-r.left)*2/r.width-1,1-(e.clientY-r.top)*2/r.height),cam)
   const hit=ray.intersectObjects([...clones.values()].flatMap(p=>p.children),false)[0]
   if(hit?.object.parent!==clones.get(first))return
   e.stopImmediatePropagation()
   drag={id:e.pointerId,x:e.clientX,t:time/seconds,width:Math.min(320,r.width*.55)}
   canvas.setPointerCapture(e.pointerId)
  },{capture:true,signal})
  canvas.addEventListener('pointermove',e=>{
   if(drag?.id===e.pointerId)move(drag.t+(e.clientX-drag.x)/drag.width)
  },{signal})
  canvas.addEventListener('lostpointercapture',()=>{drag=null},{signal})
  if(second)check=button('Check pose',async()=>{
   reset()
   const request=gen
   check.disabled=true
   info.textContent='Checking this position…'
   try{
    const {closestSample:row}=await api('pose-check',{v:current.v,at:time,parts:[first,second],motion:current.motion})
    if(request!==gen)return
    info.textContent=time.toFixed(2)+' s · '+(row.overlapMm3>1e-8?'Overlap ≈ '+Number(row.overlapMm3.toPrecision(4))+' mm³':
       'Surface gap ≈ '+Number(row.surfaceGapMm.toPrecision(4))+' mm'+(row.overlapMm3===undefined?' · solid overlap unknown':''))
    if(row.intersection){
     highlight=draw(group,geometry(row.intersection.points,row.intersection.indices),new T.MeshBasicMaterial({color:0xe11d48,side:T.DoubleSide,depthTest:false,transparent:true,opacity:.8}))
    }else if(row.nearestMm){
     highlight=new T.Line(geometry(row.nearestMm.flat()),new T.LineBasicMaterial({color:0xdb2777,depthTest:false,transparent:true}))
     highlight.userData.owned=true;group.add(highlight)
    }
    if(highlight)highlight.renderOrder=12
    render()
   }catch(err){if(gen===request)info.textContent=err.message}
   finally{if(gen===request)check.disabled=false}
  })
  if(second)sweep=button('Check travel',async()=>{
   if(limit<1){limit=1;sweep.textContent='Check travel';move(time/seconds);return}
   reset()
   const request=gen
   sweep.disabled=true
   info.textContent='Checking 41 positions…'
   try{
    const result=await api('travel-check',{v:current.v,parts:[first,second],motion:current.motion})
    if(request!==gen)return
    if(result.firstOverlapSec!=null){
     limit=(result.previousSampleSec??0)/seconds
     sweep.textContent='Unlock travel'
     move(limit)
     info.textContent=(result.previousSampleSec==null?'Overlap at start':'Stopped at '+time.toFixed(2)+' s · overlap at '+result.firstOverlapSec.toFixed(2)+' s')+' · 41 samples'
    }else{
     move(result.closestSample.timeSec/seconds)
     info.textContent='41 samples · min gap ≈ '+Number(result.closestSample.surfaceGapMm.toPrecision(4))+' mm · '+result.interference
    }
   }catch(err){if(request===gen)info.textContent=err.message}
   finally{if(request===gen)sweep.disabled=false}
  })
  configure()
 }
 async function study(kind){
  const key=gen
  info.textContent='Loading review…'
  const data=await api('reviews',{v:current.v,kind})
  if(gen!==key)return
  if(kind==='photos'){
   const picture=el('img','')
   picture.id='overlayPhoto';picture.alt='Reference with projected model outline'
   document.body.append(picture)
   const choice=el('select','')
   choice.setAttribute('aria-label','Reference view')
   data.forEach((v,i)=>choice.add(new Option('View '+(i+1),i)))
   controls.append(choice)
   choice.onchange=()=>{
    const view=data[choice.selectedIndex]
    picture.src='data:image/jpeg;base64,'+view.image
    info.textContent='Red · projected outline'+(view.change==null?'':(view.change>0?' · error increased by ':' · error reduced by ')+Math.abs(view.change)+' px')
   }
   choice.onchange();return
  }
  const clones=copyParts(),target=clones.get(data.part)
  for(const other of clones.values())if(other!==target)ghost(other,.08)
  for(const child of target.children)child.visible=false
  const {points,indices,stress,displacements,labels}=data.surface
  const peak=data.maxVonMisesMPa,deflection=data.maxDisplacementMm
  const g=geometry(indices.flatMap(f=>f.flatMap(i=>points[i])))
  const pos=g.getAttribute('position')
  const mat=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide})
  const mesh=draw(target,g,mat)
  mesh.frustumCulled=false
  const colors=stress.map(v=>new T.Color().setHSL(.62*(1-Math.min(1,v/(peak||1))),.78,.49))
  const spec=data.inputs
  const load=spec.forceN?spec.forceN.join(', ')+' N':spec.pressureMPa+' MPa inward'
  // Show a resultant only for a specified force. Pressure can act in many directions.
  let arrow
  if(spec.forceN){
   const patch=new T.Box3()
   indices.forEach((face,i)=>{if(labels[i]===3)for(const j of face)patch.expandByPoint(vector().fromArray(points[j]))})
   const direction=vector().fromArray(spec.forceN).normalize()
   if(!patch.isEmpty()&&direction.lengthSq()){
    g.computeBoundingSphere()
    const length=g.boundingSphere.radius*.6
    arrow=new T.ArrowHelper(direction,patch.getCenter(vector()).addScaledVector(direction,-length),length,0xea580c)
    target.add(arrow)
   }
  }
  function move(t){
   const factor=t
   indices.forEach((f,i)=>f.forEach((k,j)=>{
    pos.setXYZ(i*3+j,...points[k].map((x,a)=>x+displacements[k][a]*factor))
   }))
   pos.needsUpdate=true
   info.textContent=label(data.part)+' · peak '+Number(peak.toPrecision(4))+' MPa · max displacement '+Number(deflection.toPrecision(3))+' mm × '+factor
   const key=el('div','0 MPa');key.append(el('span','Peak'))
   key.className='gradient'
   info.append(key,el('div','Surface stress · linear estimate only'))
   render()
  }
  const select=options(['Stress','Loads'],i=>{
   const palette=i?labels.map(l=>new T.Color(l===2?0x0d9488:l===3?0xea580c:0xcbd5e1)):colors
   g.setAttribute('color',new T.Float32BufferAttribute(palette.flatMap(c=>Array(3).fill(c.toArray()).flat()),3))
   if(arrow)arrow.visible=!!i
   range.hidden=!!i
   move(i?0:+range.value)
   if(i)info.textContent='Teal · fixed     Orange · load ('+load+') · local axes'
  })
  const range=slider('Deformation multiplier',1,move)
  Object.assign(range,{min:1,max:50,step:1,oninput:()=>move(+range.value)})
  range.title='Exaggerate deformation'
  select(0)
 }
 const modes={'Stress':()=>study('stress'),'Photo overlays':()=>study('photos'),'Section':section,'Explode':explode,'Parts':parts,'Compare':compare,'Motion':motion}
 const picker=$('#modeName')
 function available(s){
  return ['Section','Explode','Parts','Motion','Compare'].filter(name=>
   !((name==='Compare'&&s.rows.length<2)||(['Explode','Parts'].includes(name)&&s.parts.size<2)||(name==='Motion'&&!s.motion)))
 }
 function reviewNames(s,add){
  api('reviews',{v:s.v}).then(kinds=>{
   if(s.v===state().v)for(const k of kinds)add(k==='stress'?'Stress':'Photo overlays')
  }).catch(()=>{})
 }
 function frameView(){
  if(!current)return
  const height=dock.offsetHeight+18
  cam.setViewOffset(innerWidth,innerHeight,0,height/2,innerWidth,innerHeight)
  render()
 }
 new ResizeObserver(frameView).observe(dock)
 window.addEventListener('resize',frameView)
 function switchMode(name){
  current.listeners?.abort()
  current.listeners=new AbortController()
  const key=++gen
  clear()
  renderer.localClippingEnabled=false
  $('#overlayPhoto')?.remove()
  cam.zoom=current.zoom;cam.updateProjectionMatrix()
  controls.replaceChildren();info.replaceChildren()
  picker.value=name
  Promise.resolve(modes[name]()).catch(()=>{if(key===gen)info.textContent='Review unavailable'})
  frameView()
 }
 picker.onchange=()=>switchMode(picker.value)
 function open(name){
  hide()
  if(!prepare())return
  current={...state(),zoom:cam.zoom}
  const snapshot=current
  current.assembly.visible=false
  picker.replaceChildren()
  const add=name=>{
   if(current!==snapshot||[...picker.options].some(opt=>opt.value===name))return
   picker.add(new Option(name==='Compare'?'Compare to edit '+current.v:name,name))
  }
  available(current).forEach(add);add(name);reviewNames(current,add)
  dock.hidden=false
  document.body.classList.add('inspecting')
  switchMode(name)
  if(trigger.matches(':focus-visible'))picker.focus({preventScroll:true})
 }
 trigger.onclick=()=>{
  if(!menu.hidden)return hide()
  const s=state()
  menu.replaceChildren()
  const add=name=>{
   if(![...menu.children].some(b=>b.textContent===name))button(name,()=>open(name),menu)
  }
  available(s).forEach(add)
  menu.hidden=false;trigger.setAttribute('aria-expanded','true')
  reviewNames(s,name=>{if(!menu.hidden)add(name)})
 }
 document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target)&&!trigger.contains(e.target))hide()})
 return {active,close,hide,open,menu}
}
