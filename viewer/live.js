import {inspection} from './inspect.mjs'
import {setupExport} from './export.mjs'
import {rotor} from './motion.mjs'
import {componentColors} from './appearance.mjs'
import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'

const $=s=>document.querySelector(s), scene=new T.Scene(),cam=new T.OrthographicCamera(-70,70,70,-70,1,800)
cam.up.set(0,0,1);cam.position.set(89,-165,162)
const renderer=new T.WebGLRenderer({alpha:true,antialias:true,stencil:true})
renderer.setPixelRatio(Math.min(devicePixelRatio,2))
const canvas=document.body.appendChild(renderer.domElement),orbit=new OrbitControls(cam,canvas)
orbit.target.set(0,0,5);orbit.enablePan=true;orbit.screenSpacePanning=true;orbit.minZoom=.45;orbit.maxZoom=8;orbit.update()
scene.add(new T.HemisphereLight(0xffffff,0xd4e1ef,1.65))
for(const [x,y,z,i] of [[-70,-60,110,2.1],[80,50,55,1.1]]){
 const light=new T.DirectionalLight(0xffffff,i);light.position.set(x,y,z);scene.add(light)
}
const faces=[], ray=new T.Raycaster(), geometries=new Map(), markers=new T.Group()
scene.add(markers)
const ruler=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(),new T.Vector3()]),new T.LineBasicMaterial({color:0x0f766e,depthTest:false,transparent:true}))
ruler.frustumCulled=false;ruler.renderOrder=12
scene.add(ruler)
function drawDistance(){
 const tag=$('#distance')
 ruler.visible=!$('#dimensions').hidden&&selected.length>1&&!document.body.classList.contains('inspecting')
 tag.hidden=!ruler.visible
 if(!ruler.visible)return
 const [a,b]=selected.slice(-2).map(anchor)
 ruler.geometry.setFromPoints([a,b])
 tag.textContent=(elapsed?'Shown · ':'')+a.distanceTo(b).toFixed(2)+' mm'
 const mid=a.lerp(b,.5).project(cam)
 tag.style.left=(mid.x+1)*innerWidth/2+'px'
 tag.style.top=(1-mid.y)*innerHeight/2+'px'
}
const assembly=new T.Group()
scene.add(assembly)
let prefix='',span=68,center=new T.Vector3(),viewed=0,head=0,rows=[],modelId,standalone=true,sequence=0
let colors=new Map(),pickable=[]
const parts=new Map()
const hiddenParts=new Set()
const play=$('#play')
let drives=[],elapsed=0,frame=0,previousTime=0
function pause(){
 cancelAnimationFrame(frame);frame=0
 play.textContent='▶';play.title='Play motion';play.setAttribute('aria-label',play.title)
}
function tick(now){
 elapsed+=Math.min(100,now-previousTime)/1000;previousTime=now
 drives.forEach(move=>move(elapsed))
 renderer.render(scene,cam);placeMarks()
 frame=requestAnimationFrame(tick)
}
play.onclick=()=>{
 if(frame)return pause()
 if(selected.length||pending||!drives.length)return
 hover=null;render()
 play.textContent='Ⅱ';play.title='Pause motion';play.setAttribute('aria-label',play.title)
 previousTime=performance.now();frame=requestAnimationFrame(tick)
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()})
function anchor(pick){
 const root=parts.get(pick.ref.split('/')[2])
 return new T.Vector3().fromArray(pick.localMm).applyMatrix4(root.matrixWorld)
}
let printable=[],importInfo,plates
let sourceParts,placements,motion,layout='source',preferredLayout='assembly'
const layouts=$('#layouts')
function applyPose(id,root){
 const instance=sourceParts[id]
 const pose=layout==='assembly'?placements[id]:null
 root.position.fromArray(pose?.originMm||instance.origin)
 const [x,y,z]=pose?.rotationDeg||[0,0,instance.yaw]
 root.rotation.set(x*Math.PI/180,y*Math.PI/180,z*Math.PI/180,'ZYX')
 root.updateMatrixWorld(true)
 root.userData.rest=root.matrix.clone()
 if(motion?.[id]&&(!placements||layout==='assembly'))drives.push(rotor(root,motion[id]))
}
function layoutControls(){
 layouts.hidden=!placements
 $('#assembled').setAttribute('aria-pressed',String(layout==='assembly'))
 $('#sourceLayout').setAttribute('aria-pressed',String(layout==='source'))
 play.hidden=!drives.length
}
function switchLayout(next){
 if(!placements||layout===next||pending||changing||saving||dragging)return
 preferredLayout=layout=next
 pause();elapsed=0;drives=[];hover=null
 for(const [id,root] of parts)applyPose(id,root)
 layoutControls()
 const bounds=new T.Box3().setFromObject(assembly)
 const previous=center.clone(),oldSpan=span
 bounds.getCenter(center)
 span=Math.max(.01,bounds.getSize(new T.Vector3()).length()*.65)
 // Transfer the user's viewing direction, relative pan and zoom to the other layout.
 for(const point of [cam.position,orbit.target])point.sub(previous).multiplyScalar(span/oldSpan).add(center)
 cam.near=span*.001;cam.far=span*12
 for(const pick of selected){
  const rest=parts.get(pick.ref.split('/')[2]).userData.rest
  pick.layout=layout
  for(const hit of [pick,origins.get(pick)].filter(Boolean)){
   hit.assemblyMm=round(new T.Vector3().fromArray(hit.localMm).applyMatrix4(rest))
  }
 }
 orbit.update();resize();update(null,true)
}
$('#assembled').onclick=()=>switchLayout('assembly')
$('#sourceLayout').onclick=()=>switchLayout('source')
setupExport(api,()=>({edit:viewed,title:rows.find(x=>x.v===viewed).title,names:printable,importInfo,plates}))
function display(model,v,keepView){
 const hadAssembly=!!placements
 sourceParts=model.instances;placements=model.assembly;motion=model.motion
 layout=placements?preferredLayout:'source'
 importInfo=model.importInfo
 plates=Object.fromEntries(Object.entries(model.instances).map(([k,v])=>[k,v.plate]))
 printable=Object.keys(model.instances).filter(id=>model.instances[id].printable!==false)
 pause();drives=[];elapsed=0;play.hidden=!model.motion
 colors=componentColors(model,colors)
 parts.clear()
 hiddenParts.clear()
 features=model.features||{}
 surfaceLabels=model.surfaceLabels||{}
 shapes=model.shapes
 multipleParts=Object.keys(model.instances).length>1
 const previous=span
 const wasOpen=!!viewed
 for(const m of faces){m.material.dispose();m.children[0].material.dispose()}
 for(const pair of geometries.values())pair.forEach(g=>g.dispose())
 faces.length=0;geometries.clear();assembly.clear()
 prefix=modelId+'/'+v+'/'
 for(const [p,{shape}] of Object.entries(model.instances)){
 const root=new T.Group()
 parts.set(p,root)
 applyPose(p,root)
 assembly.add(root)
 const color=colors.get(p)
 for(const [f,[type,vertices,index]] of Object.entries(model.shapes[shape])){
  const key=shape+'/'+f
  if(!geometries.has(key)){
   const g=new T.BufferGeometry()
   g.setAttribute('position',new T.Float32BufferAttribute(vertices,3))
   g.setIndex(index)
   g.computeVertexNormals()
   geometries.set(key,[g,new T.EdgesGeometry(g,32)])
  }
  const [g,edges]=geometries.get(key)
  const mesh=new T.Mesh(g,new T.MeshStandardMaterial({color,flatShading:type==="MESH",side:T.DoubleSide,roughness:.52,metalness:.16}))
  mesh.userData={p,f,color,type,shape}
  faces.push(mesh)
  root.add(mesh)
  mesh.add(new T.LineSegments(edges,new T.LineBasicMaterial({color:0x152d42,transparent:true,opacity:.29})))
 }
}
 layoutControls();syncVisibility()
 const bounds=new T.Box3().setFromObject(assembly)
 const old=center.clone()
 bounds.getCenter(center)
 span=Math.max(.01,bounds.getSize(new T.Vector3()).length()*.65)
 if(keepView)span=previous
 else if(wasOpen&&(placements||hadAssembly)){
  for(const point of [cam.position,orbit.target])point.sub(old).multiplyScalar(span/previous).add(center)
 }
 else if(!wasOpen||span>previous*3||span<previous/3){
  cam.position.copy(center).addScaledVector(new T.Vector3(89,-165,162).normalize(),span*3)
  orbit.target.copy(center);cam.zoom=1
 }else{
  const delta=center.clone().sub(old)
  cam.position.add(delta);orbit.target.add(delta)
  // Translate camera and target together so a refresh preserves the pan and viewing angle.
  span=previous
 }
 cam.near=span*.001;cam.far=span*12
 viewed=v;selected=[];down=null
 review=null;rebuildMarks()
 if(!keepView)orbit.update()
 resize();update()
}
const panel=document.querySelector('meta[name="panel"]')?.content
const action=$('#copy'),editor=$('aside'),note=$('#comment'),pin=$('#pin')
let saving=false
function positionEditor(){
 if(editor.hidden||!selected.length)return
 const point=anchor(selected.at(-1)).project(cam)
 const x=(point.x+1)*innerWidth/2,y=(1-point.y)*innerHeight/2
 const w=editor.offsetWidth,h=editor.offsetHeight
 const above=y-22-h,below=y+22
 const top=below+h<innerHeight-54||above<70&&below+h<innerHeight-10?below:above
 const left=x+w+32<innerWidth?x+22:x-w-32>0?x-w-22:x-w/2
 pin.style.left=x+'px';pin.style.top=y+'px'
 editor.style.left=Math.max(10,Math.min(left,innerWidth-w-10))+'px'
 editor.style.top=Math.max(!layouts.hidden&&innerHeight>h+115?104:10,Math.min(top,innerHeight-h-10))+'px'
}
// The visibility controls affect only this view, never the saved scene or attachment scope.
function syncVisibility(){
 for(const [id,root] of parts)root.visible=!hiddenParts.has(id)
 // Three's raycaster also intersects invisible meshes.
 pickable=faces.filter(mesh=>mesh.parent.visible)
 $('#showAll').hidden=!hiddenParts.size
 $('#showAll span').textContent=hiddenParts.size+' hidden'
}
function selectedParts(){
 return new Set(selected.map(p=>p.ref.split('/')[2]))
}
function visibilityControls(){
 const targets=selectedParts()
 const available=parts.size-hiddenParts.size
 $('#visibility').hidden=!multipleParts||!targets.size||targets.size>=available||
   selected.some(p=>p.scope==='assembly')
 const label=targets.size>1?targets.size+' parts':'part'
 for(const [id,verb] of [['#hidePart','Hide'],['#isolate','Isolate']]){
  const button=$(id)
  button.textContent=verb+' '+label
  button.disabled=saving||!!note.value.trim()
  button.title=button.disabled?'Save or cancel this note first':verb+' '+[...targets].map(id=>id.replace(/[_.-]+/g,' ')).join(', ')
 }
}
function setVisibility(isolate){
 if(blocked()||$('#visibility').hidden)return
 const targets=selectedParts()
 for(const id of parts.keys())if(targets.has(id)!==isolate)hiddenParts.add(id)
 syncVisibility()
 choose(null,false,true)
}
$('#hidePart').onclick=()=>setVisibility(false)
$('#isolate').onclick=()=>setVisibility(true)
$('#showAll').onclick=()=>{
 hiddenParts.clear()
 syncVisibility()
 update()
}
function buttonLabel(){
 visibilityControls()
 action.textContent=(note.value.trim()?'Add note':'Attach only')
}
note.oninput=buttonLabel
note.onkeydown=e=>{
 if(e.isComposing)return
 if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();action.click()}
}
let surfaceLabels={},shapes={},multipleParts=false,features={}, selected=[], hover, down

const round=v=>v.toArray().map(n=>+n.toFixed(5))
const ref=(d,scope)=>prefix+d.p+(scope==='face'?'/'+d.f:'')
let drafts=[],review=null,serial=0,generation=0,reading=false,queued=null
const layer=$('#marks'),card=$('#review')
function rebuildMarks(){
 layer.replaceChildren()
 const items=review&&!review.draft?[review]:drafts
 for(const item of items){
  if(item.edit!==viewed)continue
  for(const pick of item.picks){
   const b=document.createElement('button')
   b.className='primary'
   b.textContent=item.number
   b.title=item.comment||'Annotation '+item.number
   b.setAttribute('aria-label','Annotation '+item.number+' · '+b.title)
   b.setAttribute('aria-pressed',String(review?.key===item.key))
   b.pick=pick
   b.onclick=()=>inspect(item,drafts.includes(item))
   layer.append(b)
  }
 }
 card.hidden=!review
 $('#review span').textContent=review?review.number+' · '+(review.comment||'Selected geometry'):''
 $('#hint').hidden=!viewed||!!selected.length||!!review
}
function placeMarks(){
 const used=[]
 for(const b of layer.children){
  const p=anchor(b.pick).project(cam)
  b.hidden=hiddenParts.has(b.pick.ref.split('/')[2])||Math.max(Math.abs(p.x),Math.abs(p.y),Math.abs(p.z))>1
  if(b.hidden)continue
  const x=(1+p.x)*innerWidth/2,y=(1-p.y)*innerHeight/2
  let u,v
  for(let i=0;i<96;i++){
   const r=21+29*Math.floor(i/8),a=(i-1)*Math.PI/4
   u=Math.max(14,Math.min(innerWidth-14,x+r*Math.cos(a)))
   v=Math.max(14,Math.min(innerHeight-14,y+r*Math.sin(a)))
   if(used.every(([s,t])=>Math.hypot(s-u,t-v)>27))break
  }
  used.push([u,v])
  b.style.transform='translate('+(u-12.5)+'px,'+(v-12.5)+'px)'
 }
}
function dismiss(){
 review=null;rebuildMarks();render()
}
$('#review button').onclick=dismiss
async function inspect(item,draft){
 if(pending||changing||blocked())return
 if(viewed!==item.edit)await show(item.edit,true)
 if(viewed!==item.edit||pending)return
 if(selected.length)choose(null,false,true)
 pause()
 review={...item,draft}
 hover=null;msg.textContent=''
 rebuildMarks();render()
 if(!layer.querySelector('button[aria-pressed=true]:not([hidden])')){
  msg.textContent=item.picks.every(p=>hiddenParts.has(p.ref.split('/')[2]))?'Selection hidden. Use Show all.':'Selection outside the view.'
 }
}
async function readMarks(){
 if(inspector.active())return
 if(standalone||!viewed||reading||pending||changing||dragging)return
 reading=true
 try{
  const next=queued||await api('marks',{serial})
  if(next.serial===serial)return
  if(inspector.active()||pending||changing||dragging){queued=next;return}
  queued=null
  serial=next.serial;drafts=next.notes
  if(review?.draft){
   const match=drafts.find(n=>n.key===review.key)
   review=match?{...match,draft:true}:null
  }
  rebuildMarks();render()
  if(next.generation!==generation){
   generation=next.generation
   if(next.missing){dismiss();msg.textContent='This annotation is unavailable.'}
   else if(next.review)await inspect(next.review,drafts.some(n=>n.key===next.review.key))
  }
 }catch(e){report(e)}finally{reading=false}
}

function render(){
 const active=new Set()
 let all=false
 for(const pick of review?.picks||selected){
  if(pick.scope==='assembly')all=true
  else if(pick.scope==='feature'){
   for(const f of features[pick.shape][pick.feature].faces)active.add(pick.ref+'/'+f)
  }else active.add(pick.ref)
 }
 for(const m of faces){
  const d=m.userData
  const chosen=all||active.has(ref(d,'part'))||active.has(ref(d,'face'))
  m.material.color.set(chosen?0x00b8a8:ref(d,'part')===hover?.ref?0x7adcd4:d.color)
 }
 markers.children.forEach(m=>m.scale.setScalar(5*(cam.top-cam.bottom)/innerHeight/cam.zoom))
 drawDistance();renderer.render(scene,cam);placeMarks();positionEditor()
}
function resize(){
 const h=Math.max(span*1.1,span*innerHeight/innerWidth),w=h*innerWidth/innerHeight
 Object.assign(cam,{left:-w,right:w,top:h,bottom:-h});cam.updateProjectionMatrix()
 renderer.setSize(innerWidth,innerHeight);render()
}
orbit.addEventListener('change',render);onresize=resize;resize()
function hit(e){
 ray.setFromCamera({x:e.clientX/innerWidth*2-1,y:1-e.clientY/innerHeight*2},cam)
 const h=ray.intersectObjects(pickable,false)[0]
 if(!h)return
 const d=h.object.userData
 const local=h.object.worldToLocal(h.point.clone())
 // Keep the precise hit for narrowing the selection in the dropdown.
 return {...(placements?{layout}:{}),ref:ref(d,'part'),scope:'part',surface:d.f,shape:d.shape,localMm:round(local),
  assemblyMm:round(local.clone().applyMatrix4(h.object.parent.userData.rest)),right:round(new T.Vector3().setFromMatrixColumn(cam.matrixWorld,0)),
  towardViewer:round(new T.Vector3().setFromMatrixColumn(cam.matrixWorld,2))}
}
const dot=new T.SphereGeometry(1,16,12), ink=new T.MeshBasicMaterial({color:0xfff4ce})
function partName(pick){
 const id=pick.ref.split('/')[2]
 const original=importInfo?.sources?.find(s=>Object.hasOwn(s.instances,id))?.instances[id]
 const unique=original&&importInfo.sources.filter(s=>Object.values(s.instances).includes(original)).length===1
 const part=(unique?original:id).replace(/[_.-]+/g,' ').trim()||pick.shape
 return part[0].toUpperCase()+part.slice(1)
}
// Keep the clicked point separate from the current dropdown target.
const origins=new WeakMap()
function scopes(pick){
 const groups=features[pick.shape]||{},labels=surfaceLabels[pick.shape]||{}
 const surfaces=Object.keys(shapes[pick.shape])
 const original=origins.get(pick).surface
 const options=[{scope:'part',label:'Entire part'}]
 if(surfaces.length>1)options.push({scope:'face',surface:original,label:labels[original]||'Surface'})
 if(multipleParts)options.push({scope:'assembly',label:'Whole assembly'})
 const prefix=partName(pick)+' '
 const lineage=node=>{
  const names=[]
  while(node.parent){
   node=groups[node.parent]
   if(node.faces.length<surfaces.length)names.unshift(node.label)
  }
  return names.join(' › ')
 }
 const entries=Object.entries(groups).sort((a,b)=>lineage(a[1]).localeCompare(lineage(b[1])))
 for(const [feature,node] of entries){
  if(node.faces.length===surfaces.length)continue
  const label=node.label
  options.push({scope:'feature',feature,group:node.inferred?'Suggested sections':lineage(node)||'Sections',label:label.toLowerCase().startsWith(prefix.toLowerCase())?
   label[prefix.length].toUpperCase()+label.slice(prefix.length+1):label})
 }
 for(const surface of surfaces){
  if(surface!==original)options.push({scope:'face',surface,group:'Other faces',label:labels[surface]||surface})
 }
 return options
}
// A triangle center lies on the mesh even for curved or hollow sections.
function sectionPoint(pick,surfaces){
 const tri=new T.Triangle(),point=new T.Vector3()
 let largest=-1,surface
 for(const id of surfaces){
  const [geometry]=geometries.get(pick.shape+'/'+id)
  const {index,attributes:{position}}=geometry
  for(let i=0;i<index.count;i+=3){
   tri.setFromAttributeAndIndices(position,index.getX(i),index.getX(i+1),index.getX(i+2))
   const area=tri.getArea()
   if(area>largest){largest=area;surface=id;tri.getMidpoint(point)}
  }
 }
 const root=parts.get(pick.ref.split('/')[2])
 return {surface,localMm:round(point),assemblyMm:round(point.applyMatrix4(root.userData.rest))}
}
function setScope(pick,target){
 const original=origins.get(pick)
 const surfaces=target.feature?features[pick.shape][target.feature].faces:target.surface?[target.surface]:null
 Object.assign(pick,!surfaces||surfaces.includes(original.surface)?original:sectionPoint(pick,surfaces))
 pick.ref=pick.ref.split('/').slice(0,3).join('/')+(target.scope==='face'?'/'+pick.surface:'')
 pick.scope=target.scope
 if(target.feature)pick.feature=target.feature
 else delete pick.feature
 // Keep native option navigation and type-ahead intact while changing scope.
 $('#sectionName').textContent=target.label
 update(null,true)
}
function updateScope(pick){
 const select=$('#scopes')
 select.replaceChildren()
 if(!pick)return
 $('#target').textContent=partName(pick)
 if(!origins.has(pick))origins.set(pick,{surface:pick.surface,localMm:pick.localMm,assemblyMm:pick.assemblyMm})
 const options=scopes(pick)
 let group
 for(const option of options){
  const active=option.scope===pick.scope&&option.feature===pick.feature
   &&(!option.surface||option.surface===pick.surface)
  const label=option.label
  if(option.group&&option.group!==group?.label){
   group=document.createElement('optgroup')
   group.label=option.group
   select.append(group)
  }
  const value=option.feature?'feature:'+option.feature:option.group?'face:'+option.surface:option.scope
  ;(group||select).append(new Option(label,value,false,active))
  if(active)$('#sectionName').textContent=label
 }
 select.hidden=options.length<2
 $('#picker').classList.toggle('single',select.hidden)
 $('#count').hidden=selected.length<2
 $('#count').textContent=selected.length+' points'
 select.onchange=()=>{if(!saving&&select.selectedIndex>=0)setScope(pick,options[select.selectedIndex])}
}
const evidence=new T.Group()
scene.add(evidence)
const checkPair=$('#checkPair'),pairResult=$('#pairResult')
let checkSequence=0
function resetPair(){
 ++checkSequence
 for(const obj of evidence.children){obj.geometry.dispose();obj.material.dispose()}
 evidence.clear()
 checkPair.hidden=!placements||layout!=='assembly'||selectedParts().size!==2||
   selected.some(p=>p.scope==='assembly')
 checkPair.textContent=elapsed>0?'Check at rest':'Check fit'
 checkPair.disabled=false
 pairResult.hidden=true
 pairResult.textContent=''
}
function highlightPair(row){
 if(row.intersection){
  const g=new T.BufferGeometry()
  g.setAttribute('position',new T.Float32BufferAttribute(row.intersection.points,3))
  g.setIndex(row.intersection.indices)
  const region=new T.Mesh(g,new T.MeshBasicMaterial({color:0xe11d48,side:T.DoubleSide,depthTest:false,transparent:true,opacity:.8}))
  region.renderOrder=10
  evidence.add(region)
 }else if(row.nearestMm){
  const points=row.nearestMm.map(p=>new T.Vector3().fromArray(p))
  const g=new T.BufferGeometry().setFromPoints(points)
  const line=new T.Line(g,new T.LineBasicMaterial({color:0x0f172a,depthTest:false,transparent:true}))
  line.renderOrder=10
  evidence.add(line)
  const ends=new T.Points(g.clone(),new T.PointsMaterial({size:7,color:0xf59e0b,sizeAttenuation:false,depthTest:false,transparent:true}))
  ends.renderOrder=11
  evidence.add(ends)
 }
}
checkPair.onclick=async()=>{
 if(checkPair.hidden||checkPair.disabled)return
 if(elapsed>0){
  pause();elapsed=0
  drives.forEach(move=>move(0))
  markers.children.forEach((m,i)=>m.position.copy(anchor(selected[i])))
 }
 resetPair()
 const id=checkSequence,ids=[...selectedParts()]
 checkPair.disabled=true
 pairResult.hidden=false
 pairResult.textContent='Checking both parts at rest…'
 positionEditor();render()
 try{
  const result=await api('check-pair',{v:viewed,parts:ids})
  if(id!==checkSequence)return
  const row=result.closestSample
  const fmt=n=>Number(n.toPrecision(4))
  const label=result.interference==='overlap'?'Overlap · '+fmt(row.overlapMm3)+' mm³':
   row.overlapMm3===undefined?'Solid overlap unknown':'No volume overlap detected'
  const gap='Surface gap · '+fmt(row.surfaceGapMm)+' mm'
  const names=ids.map(id=>partName(selected.find(p=>p.ref.split('/')[2]===id)))
  pairResult.textContent=[names.join(' + '),'Whole parts at rest · mesh estimate',label,gap,
   row.intersection?'Red shows the intersecting volume.':row.nearestMm?'Amber marks the nearest points.':''].filter(Boolean).join('\n')
  highlightPair(row)
 }catch(err){if(id===checkSequence)pairResult.textContent=err.message}
 finally{if(id===checkSequence){checkPair.disabled=false;render()}}
}
let measurementRequest=0
function measurements(){
 const request=++measurementRequest
 const panel=$('#dimensions')
 if(!selected.length)panel.hidden=true
 $('#measure').setAttribute('aria-expanded',String(!panel.hidden))
 if(panel.hidden)return
 const pick=selected.at(-1),part=pick.ref.split('/')[2]
 const bounds=new T.Box3(),point=new T.Vector3()
 const subset=pick.scope==='feature'?new Set(features[pick.shape][pick.feature].faces):null
 for(const mesh of faces){
  const {p,f}=mesh.userData
  if(pick.scope!=='assembly'&&p!==part)continue
  if(subset&&!subset.has(f)||pick.scope==='face'&&f!==pick.surface)continue
  const {index,attributes:{position}}=mesh.geometry
  for(let i=0;i<index.count;i++)bounds.expandByPoint(point.fromBufferAttribute(position,index.getX(i)).applyMatrix4(mesh.parent.userData.rest))
 }
 const size=bounds.getSize(point).toArray().map(n=>n.toFixed(2))
 const lines=[(placements?(layout==='assembly'?'Assembly':'Source layout'):'Rest pose')+' · approximate mm','X '+size[0]+'   Y '+size[1]+'   Z '+size[2]]
 if(selected.length>=2){
  const [a,b]=selected.slice(-2).map(p=>new T.Vector3().fromArray(p.assemblyMm))
  lines.push((elapsed?'At rest · ':'Last two points · ')+a.distanceTo(b).toFixed(2)+' mm')
 }else lines.push('Shift-click a second point for distance')
 panel.textContent=lines.join('\n')
 if(!importInfo||selected.length!==1||pick.scope==='assembly')return
 const show=text=>{
  if(request!==measurementRequest||panel.hidden)return
  panel.textContent=lines.concat(text).join('\n')
  positionEditor()
 }
 show('Checking surface…')
 api('region-at',{v:viewed,part,face:pick.surface,point:pick.localMm}).then(result=>{
  if(result.match==='ambiguous')return show('At an edge · pick farther inside a surface')
  const region=result.regions[0]
  if(region?.kind==='cylinder')show('At pin · cylinder ≈ Ø'+region.diameterMm.toFixed(2)+' mm')
  else if(region?.kind==='plane')show('At pin · flat area ≈ '+region.areaMm2.toFixed(2)+' mm²')
  else show('Surface at pin unclassified')
 }).catch(()=>show('Surface check unavailable'))
}
$('#measure').onclick=()=>{
 $('#dimensions').hidden=!$('#dimensions').hidden
 measurements();render()
}
function update(message,scopeChanged=false){
 resetPair()
 hover=null
 markers.clear()
 for(const pick of selected){
  const marker=new T.Mesh(dot,ink)
  marker.position.copy(anchor(pick))
  markers.add(marker)
 }
 play.disabled=!!selected.length
 editor.hidden=pin.hidden=!selected.length
 $('#hint').hidden=!viewed||!!selected.length
 if(!scopeChanged)updateScope(selected.at(-1))
 measurements()
 if(message)msg.textContent=message
 if(!selected.length)note.value=''
 buttonLabel()
 render()
 if(selected.length&&(!scopeChanged||document.activeElement!==$('#scopes')))note.focus({preventScroll:true})
}
function choose(pick,add,discard=false){
 if(saving||pending||changing)return
 if(review)dismiss()
 if(!discard&&note.value.trim()&&(!add||!pick)){
  update('Save or cancel this note first.');return
 }
 msg.textContent=''
 if(!add)selected=[]
 if(pick){
  const i=selected.findIndex(x=>x.ref===pick.ref&&x.localMm.every((n,j)=>Math.abs(n-pick.localMm[j])<.01))
  if(i>=0&&selected.length===1&&note.value.trim())return update('Save or cancel this note first.')
  if(i>=0)selected.splice(i,1)
  else if(selected.length<16)selected.push(pick)
  else return update('Limit of 16 points per attachment')
 }
 update()
}
let dragging=false
canvas.onpointerdown=e=>{
 dragging=true
 down=e.button===0&&e.isPrimary?[e.clientX,e.clientY,e.shiftKey||e.metaKey]:null
 hover=null;canvas.style.cursor='grabbing';render()
}
canvas.onpointermove=e=>{
 if(e.buttons){if(down&&Math.hypot(e.clientX-down[0],e.clientY-down[1])>4)down=null;return}
 if(frame||inspector.active())return
 hover=note.value.trim()&&!e.shiftKey&&!e.metaKey?null:hit(e)
 if(standalone)$('#hint').textContent=hover?partName(hover):'Hover to identify · Drag to orbit · Shift-drag to pan'
 canvas.style.cursor=hover&&!standalone?'pointer':'grab';render()
}
canvas.onpointerleave=()=>{hover=null;render()}
function endGesture(){
 down=null;dragging=false;canvas.style.cursor='grab'
}
canvas.onpointercancel=endGesture
canvas.onpointerup=e=>{
 if(!inspector.active()&&!standalone&&viewed&&down&&e.button===0){
  const pick=hit(e)
  if(pick)pause()
  choose(pick,down[2]||e.shiftKey||e.metaKey)
 }
 endGesture()
}
$('#center').onclick=()=>{
 cam.position.add(center.clone().sub(orbit.target))
 orbit.target.copy(center)
 orbit.update();render()
}
$('#clear').onclick=()=>choose(null,false,true)
const edits=document.createElement('div')
edits.id='editActions'
for(const [id,text] of [['undo','Undo'],['redo','Redo']]){
 const button=document.createElement('button')
 button.id=id;button.textContent=text;edits.append(button)
}
$('section').append(edits)
const inspector=inspection({scene,cam,orbit,renderer,render,api,
 state:()=>({assembly,markers,evidence,parts,features,rows,v:viewed,source:layout==='source'&&!!placements,motion:drives.length?motion:null}),
 prepare:()=>{
  if(pending||changing||saving)return false
  closeMenu();pause();hover=null;markers.visible=evidence.visible=false
  return true
 }
})
const menu=$('section'),versions=$('#versions'),msg=$('#message')
function closeMenu(){menu.hidden=true;versions.setAttribute('aria-expanded','false')}
versions.onclick=()=>{
 inspector.hide()
 menu.hidden=!menu.hidden
 versions.setAttribute('aria-expanded',String(!menu.hidden))
}
onkeydown=e=>{if(e.key==='Escape'&&!e.isComposing&&!$('#exportDialog').open){if(inspector.active())inspector.close();else if(!inspector.menu.hidden)inspector.hide();else if(!menu.hidden)closeMenu();else choose(null,false,true)}}
document.addEventListener('pointerdown',e=>{if(!e.target.closest('header'))closeMenu()})
async function api(route,data={}){
 const resp=await fetch('/'+route,{method:'POST',headers:{'X-Panel':panel,'Content-Type':'application/json'},body:JSON.stringify(data)})
 const value=await resp.json()
 if(!resp.ok)throw Error(value.error||'Request rejected')
 return value
}
function report(err){msg.textContent=err.message||'Connection interrupted'}
let state={published:[],edits:[]}
function badge(v){
 const release=state.published.find(r=>r.edit===v)
 if(release)return 'v'+release.number
 if(v!==head)return 'Earlier edit'
 return state.baseVersion?'v'+state.baseVersion+' · Modified':'Draft'
}
function labels(){
 const item=rows.find(x=>x.v===viewed)
 $('main').hidden=!!item
 $('nav').hidden=versions.hidden=!item
 if(!item)return
 $('b').textContent=state.designName||item.title
 $('header small').textContent=item.note
 versions.dataset.edit=viewed
 versions.textContent=badge(viewed)+' ▾'
 $('#undo').disabled=viewed!==head||!state.canUndo
 $('#redo').disabled=viewed!==head||!state.canRedo
 $('#historyActions').hidden=viewed===head
 $('#historyActions span').textContent='Viewing '+badge(viewed)
 $('#latest').textContent='Back to current'
 $('#restore').textContent='Restore'
 menu.replaceChildren(edits)
 edits.hidden=standalone||rows.length<2
 const ctx=document.createElement('button')
 ctx.textContent='Add model context to draft'
 ctx.onclick=()=>attach(ctx,[])
 if(!standalone)menu.append(ctx)
 if(rows.length>1){
  const compare=document.createElement('button')
  compare.textContent='Compare edits'
  compare.onclick=()=>inspector.open('Compare')
  menu.append(compare)
 }
 for(const id of ['#undo','#redo','#restore'])$(id).hidden=standalone
 function heading(text){
  const h=document.createElement('h3');h.textContent=text;menu.append(h)
 }
 const base=head
 if(!standalone&&viewed===head&&!state.published.some(r=>r.edit===head)){
  const form=document.createElement('form'),input=document.createElement('input'),button=document.createElement('button')
  button.className='primary'
  input.placeholder='Name this version';input.maxLength=160;input.required=true
  input.setAttribute('aria-label','Version name')
  button.textContent='Publish v'+(state.published.length+1)
  form.onsubmit=e=>{e.preventDefault();if(input.value.trim())change('publish',{label:input.value.trim(),base})}
  form.append(input,button);menu.append(form)
 }
 function entry(v,label,detail){
  const btn=document.createElement('button'),date=document.createElement('span')
  date.textContent=detail+(v===head?' · Current':'')
  btn.append(date,label)
  btn.dataset.edit=v
  btn.setAttribute('aria-current',String(viewed===v))
  btn.onclick=()=>show(v).catch(report)
  menu.append(btn)
 }
 if(state.published.length)heading('Published versions')
 for(const r of state.published)entry(r.edit,r.label,'v'+r.number)
 heading('Local edit history')
 for(const r of rows)entry(r.v,r.note,new Date(r.created.replace(' ','T')+'Z').toLocaleString())
}
let pending=false
function blocked(){
 if(!saving&&!note.value.trim())return false
 closeMenu();update('Save or cancel this note first.');return true
}
async function show(v,keepView=false){
 if(blocked())return
 closeMenu()
 const seq=++sequence
 pending=true
 try{
  const scene=await api('scene',{v})
  if(seq!==sequence)return
  display(scene,v,keepView);labels();msg.textContent=''
 }finally{if(seq===sequence)pending=false}
}
let polling=false,changing=false
async function poll(force=false){
 if(inspector.active()||polling||pending||changing)return
 polling=true
 const seq=sequence
 try{
  const next=await api('history')
  if(seq!==sequence||changing)return
  if(!next.edits)throw Error('Close and reopen Model View to update.')
  standalone=!next.annotations;modelId=next.model
  $('#start').hidden=standalone
  if(next.designName&&!next.head){
   $('main h2').textContent=next.designName
   $('main h2').style.overflowWrap='anywhere'
  }
  if(standalone){
   $('main h2').textContent='Open a model'
   $('main p').textContent='Drop STL or 3MF files here, or choose files. STL dimensions use millimeters.'
   $('#hint').textContent='Hover to identify · Drag to orbit · Shift-drag to pan'
  }
  if(dragging||inspector.active())return
  const follow=force||!viewed||(head===viewed&&!selected.length&&!review)
  const changed=head!==next.head
  if(viewed&&viewed===next.head&&!changed&&state.motionStamp!==next.motionStamp){
   const scene=await api('scene',{v:viewed})
   if(seq!==sequence||changing)return
   pause();elapsed=0;drives=[];motion=scene.motion
   for(const [id,root] of parts){
    root.userData.rest.decompose(root.position,root.quaternion,root.scale)
    root.updateMatrixWorld(true)
    if(motion?.[id]&&(!placements||layout==='assembly'))drives.push(rotor(root,motion[id]))
   }
   play.hidden=!drives.length
   markers.children.forEach((m,i)=>m.position.copy(anchor(selected[i])))
   render()
  }
  const refresh=changed||force||state.published.length!==next.published.length||state.edits.length!==next.edits.length
  state=next;rows=state.edits;head=state.head
  if(head&&follow&&(changed||!viewed||force))await show(head)
  else if(refresh||!head)labels()
  if(changed&&viewed!==head)msg.textContent='The design changed. Your selection is still on the previous edit.'
 }catch(e){report(e)}finally{polling=false}
}
async function change(route,extra={}){
 if(changing||pending||blocked())return
 changing=true
 ++sequence
 closeMenu()
 try{
  await api(route,{base:head,...extra})
  const latest=await api('history')
  state=latest;rows=state.edits;head=state.head
  if(viewed!==head)await show(head)
  else {labels();msg.textContent=''}
 }catch(e){report(e)}finally{changing=false}
}
$('#latest').onclick=()=>show(head,true).catch(report)
$('#restore').onclick=()=>change('restore',{v:viewed})
for(const op of ['undo','redo'])$('#'+op).onclick=()=>change(op)
async function attach(button,picks){
 if(standalone)return
 button.disabled=true
 const v=viewed
 try{
  const comment=picks.length?note.value.trim():''
  if(picks.length){saving=true;note.readOnly=true}
  await api('draft',{v,picks,comment})
  if(v===viewed&&picks.length){
   selected=[];update()
   msg.textContent=comment?'Note added to draft':'Selection added to draft'
   const confirmation=msg.textContent
   setTimeout(()=>{if(msg.textContent===confirmation)msg.textContent=''},1800)
  }else if(v===viewed){
   button.textContent='Check draft';if(menu.contains(button))closeMenu()
  }
 }catch(e){report(e)}finally{
  if(picks.length){saving=false;note.readOnly=false}
  button.disabled=false
 }
}
$('#start').onclick=()=>attach($('#start'),[])
action.onclick=()=>attach(action,selected)
setInterval(readMarks,300)
poll();setInterval(()=>poll(),1200)

const importer=$('#importFile'),fileInput=$('#meshFile')
async function importMesh(files){
 if(head||changing||pending)return
 const status=$('#status')
 const batch=Array.from(files)
 if(!batch.length)return
 if(batch.length>32||batch.reduce((n,f)=>n+f.size,0)>32*1024*1024||
    batch.some(f=>!f.size||!/[.](stl|3mf)$/i.test(f.name)||/^\.env\./i.test(f.name))){
  status.textContent='Choose up to 32 STL or 3MF files totaling at most 32 MiB.';return
 }
 changing=importer.disabled=$('#start').disabled=true
 status.textContent='Importing locally…'
 try{
  const headers={'X-Panel':panel},single=batch.length===1
  if(single)headers['X-Filename']=encodeURIComponent(batch[0].name)
  const body=single?batch[0]:new Blob([JSON.stringify(batch.map(f=>[f.name,f.size]))+'\n',...batch])
  const response=await fetch(single?'/import':'/import-set',{method:'POST',headers,body})
  const result=await response.json()
  if(!response.ok)throw Error(result.error||'Import failed.')
  status.textContent=''
 }catch(err){status.textContent=err.message}
 finally{changing=importer.disabled=$('#start').disabled=false;fileInput.value=''}
 await poll(true)
}
importer.onclick=async()=>{
 if(!state.nativeImport)return fileInput.click()
 if(head||changing||pending)return
 changing=importer.disabled=$('#start').disabled=true
 $('#status').textContent=''
 try{await api('choose-mesh')}
 catch(err){$('#status').textContent=err.message}
 finally{changing=importer.disabled=$('#start').disabled=false}
 await poll(true)
}
fileInput.onchange=()=>importMesh(fileInput.files)
document.ondragover=e=>{e.preventDefault();if(!head)$('main').classList.add('dragging')}
document.ondragleave=()=>$('main').classList.remove('dragging')
document.ondrop=e=>{
 e.preventDefault();$('main').classList.remove('dragging')
 if(head){msg.textContent='Open a new design to import another model.';return}
 importMesh(e.dataTransfer.files)
}
