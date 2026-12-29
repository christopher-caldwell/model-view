// Reserve saturated turquoise for picks. Large bodies get quieter colors.
// Allocate per instance so a local edit that splits a shared shape retains its color.
const palette=[0x849eb9,0xe7a358,0x8078b5,0xd77463,0x669357,0x507db0,
               0xc484a4,0xc2a34b,0x65718b,0xb78362,0x96ab61,0x9c74a0]
export function componentColors({instances,shapes}, previous=new Map()){
 const colors=new Map(),sizes=new Map()
 function size(shape){
  if(!sizes.has(shape)){
   const lo=[Infinity,Infinity,Infinity],hi=lo.map(()=>-Infinity)
   for(const [,vertices] of Object.values(shapes[shape])){
    for(let i=0;i<vertices.length;i++){
     const a=i%3
     lo[a]=Math.min(lo[a],vertices[i]);hi[a]=Math.max(hi[a],vertices[i])
    }
   }
   sizes.set(shape,Math.hypot(...hi.map((n,i)=>n-lo[i])))
  }
  return sizes.get(shape)
 }
 const keys=Object.keys(instances).sort((a,b)=>size(instances[b].shape)-size(instances[a].shape)||a.localeCompare(b))
 for(const id of keys)if(previous.has(id))colors.set(id,previous.get(id))
 const used=new Set(colors.values())
 let index=0
 for(const id of keys){
  if(colors.has(id))continue
  let color
  do{
   const n=index++
   color=palette[n]??extraColor(n-palette.length)
  }while(used.has(color))
  colors.set(id,color)
  used.add(color)
 }
 return colors
}

function extraColor(n){
 // Cycle through warm and cool hues outside the highlight band.
 const h=(n*137.508)%300
 const hue=(h<145?h:h+60)/60
 const light=.51+.04*(Math.floor(n/200)%6)
 const channel=k=>Math.round(255*(light-.22*Math.max(-1,Math.min(1,Math.abs((k+hue)%6-3)-1))))
 return (channel(0)<<16)|(channel(4)<<8)|channel(2)
}
