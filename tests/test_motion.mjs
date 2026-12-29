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
