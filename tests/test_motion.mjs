import assert from 'node:assert/strict'
import {Group,Vector3} from 'three'
import {rotor} from '../viewer/motion.mjs'
for (const axis of [[1,0,0],[0,0,1],[1,2,3]]) {
 const root=new Group()
 root.rotation.z=.7;root.position.set(10,20,-5);root.updateMatrix()
 const pivot=[2,1,3], point=new Vector3(3,4,5)
 const initial=root.localToWorld(point.clone())
 const center=root.localToWorld(new Vector3(...pivot))
 const drive=rotor(root,{axis,pivot,rpm:15})
 drive(1)
 assert(root.localToWorld(new Vector3(...pivot)).distanceTo(center)<1e-8)
 const moved=root.localToWorld(point.clone())
 assert(moved.distanceTo(initial)>0.01)
 assert(root.worldToLocal(moved.clone()).distanceTo(point)<1e-8)
 drive(4000)
 assert(root.localToWorld(point.clone()).distanceTo(initial)<1e-8)
}
console.log('Off-center pivots, nonvertical axes, inverse picks and 1000 turns passed')

{
 const group=new Group()
 group.rotation.z=Math.PI/2
 group.position.set(3,4,5)
 group.updateMatrix()
 const slide=rotor(group,{axis:[2,0,0],travelMm:12,seconds:3})
 for(const [t,y] of [[0,4],[1.5,10],[3,16],[4.5,10],[6,4]]){
  slide(t)
  assert(group.position.distanceTo(new Vector3(3,y,5))<1e-7)
 }
}
{
 const group=new Group()
 const hinge=rotor(group,{axis:[0,0,1],pivot:[1,0,0],angleDeg:90,seconds:2})
 hinge(2)
 assert(group.localToWorld(new Vector3(2,0,0)).distanceTo(new Vector3(1,1,0))<1e-7)
 hinge(4)
 assert(group.localToWorld(new Vector3(2,0,0)).distanceTo(new Vector3(2,0,0))<1e-7)
}
{
 const screw=new Group()
 screw.rotation.y=Math.PI/2
 screw.updateMatrix()
 const drive=rotor(screw,{axis:[0,0,2],pivot:[0,0,0],angleDeg:-900,pitchMm:2,seconds:5})
 drive(5)
 assert(screw.position.distanceTo(new Vector3(-5,0,0))<1e-7)
 drive(10)
 assert(screw.position.length()<1e-7)
}
