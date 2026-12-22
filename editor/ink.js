import rough from "roughjs/bundled/rough.esm.js"

// Seed each stroke from the object identity so dragging never re-rolls the paper.
const pen=rough.generator(),cache=new Map()
function seedOf(id){
 let v=731
 for(const c of id)v=(Math.imul(v,31)+c.charCodeAt(0))>>>0
 return (v&0x7fffffff)||17
}
function stroke(path,seed,width,roughness){
 return pen.toPaths(pen.path(path,{seed,roughness,strokeWidth:width,bowing:.82,disableMultiStroke:false}))[0]?.d||path
}
function paper(id,tall){
 const h=tall?180:125,s=seedOf(id)%23+1,key=h+"-"+s
 if(!cache.has(key)){
  const outline="M12 1 Q94 0 201 2 Q210 2 210 12 L209 "+(h-11)+" Q210 "+(h-1)+" 197 "+(h-1)+" L11 "+(h-2)+" Q1 "+h+" 2 "+(h-13)+" L1 12 Q1 2 12 1 Z"
  const shape=stroke(outline,s,.95,.94)
  cache.set(key,'<svg class="ink-card" aria-hidden="true" viewBox="0 0 211 '+h+'" preserveAspectRatio="none"><path class="ink-paper" d="'+outline+'"/><path class="ink-line" d="'+shape+'"/></svg>')
 }
 return cache.get(key)
}
function cord(path,id){return stroke(path,seedOf(id),1.4,1.1)}
window.ink={paper,cord}
