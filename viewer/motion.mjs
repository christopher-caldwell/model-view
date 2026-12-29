import * as T from 'three'

// The part's bind pose stays immutable. Rotation pivots and axes are part-local.
export function rotor(root, spec) {
 const base = root.matrix.clone()
 if(spec.travelMm){
  const home=root.position.clone()
  const direction=new T.Vector3().fromArray(spec.axis).normalize().applyQuaternion(root.quaternion)
  return seconds=>{
   const fraction=1-Math.abs((seconds/spec.seconds)%2-1)
   root.position.copy(home).addScaledVector(direction,fraction*spec.travelMm)
   root.updateMatrixWorld(true)
  }
 }
 const pivot = new T.Vector3().fromArray(spec.pivot)
 const center = pivot.clone().applyMatrix4(base)
 const axis = new T.Vector3().fromArray(spec.axis).normalize()
 const q0 = root.quaternion.clone()
 const forward = axis.clone().applyQuaternion(q0)
 const delta = new T.Quaternion()
 return seconds => {
  const turns = spec.angleDeg
    ? spec.angleDeg / 360 * (1 - Math.abs((seconds / spec.seconds) % 2 - 1))
    : (seconds * spec.rpm / 60) % 1
  root.quaternion.copy(q0).multiply(delta.setFromAxisAngle(axis,turns*2*Math.PI))
  root.position.copy(pivot).applyQuaternion(root.quaternion).negate().add(center).addScaledVector(forward,turns*(spec.pitchMm||0))
  root.updateMatrixWorld(true)
 }
}
