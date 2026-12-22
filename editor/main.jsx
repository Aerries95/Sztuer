import React from "react"
import {createRoot} from "react-dom/client"
import {Excalidraw, CaptureUpdateAction as Capture, convertToExcalidrawElements as convert,
 exportToBlob,viewportCoordsToSceneCoords as coords,newElementWith,restoreElements} from "@excalidraw/excalidraw"
import "@excalidraw/excalidraw/index.css"

window.EXCALIDRAW_ASSET_PATH=new URL("editor/",location.href).href
const host=parent.flowHost, board=host.board, root=createRoot(document.getElementById("root"))
let api,timer,dirty=false,loading=true,serial=Promise.resolve(),last="",viewKey="",counter=0
const shapes=["rectangle","ellipse","diamond"]
const scene=()=>api.getSceneElements()
const view=({scrollX,scrollY,zoom,viewBackgroundColor,gridSize})=>({scrollX,scrollY,zoom,viewBackgroundColor,gridSize})
const meta=e=>e?.customData?.project===board.p?e.customData:{}
const find=(id,es=scene())=>es.find(e=>e.id===id)
const label=(e,es=scene())=>es.find(t=>t.type==="text"&&t.containerId===e.id)
const task=e=>host.node(meta(e).task)
const format=n=>n.title+"\n· "+n.status+" ·"
const color={"待开始":"#64748b","进行中":"#2575b5","审核":"#ae6b16","完成":"#358451","搁置":"#a14952"}
const update=(elements,appState={},captureUpdate=Capture.IMMEDIATELY)=>api.updateScene({elements,appState,captureUpdate})
const pick=(e,es=scene())=>e?.containerId?find(e.containerId,es):e
function info(e,es=scene()){
 if(!e)return null
 const src=task(find(e.startBinding?.elementId,es))?.id,dst=task(find(e.endBinding?.elementId,es))?.id
 return {id:e.id,shape:shapes.includes(e.type),title:label(e,es)?.text||"",n:task(e)?.id,f:meta(e).file,stale:!!meta(e).task&&!task(e),
         edge:e.type==="arrow"&&src&&dst&&e.endArrowhead&&!e.startArrowhead?{src,dst}:null}
}
function sync(){
 if(!api)return
 const es=scene(), extra=[]
 const result=es.map(e=>{
  const n=task(e)
  if(n&&shapes.includes(e.type)){
   if(!label(e,es)){
    const text=convert([{type:"text",text:format(n),x:e.x,y:e.y,fontFamily:5,fontSize:19}])[0]
    extra.push({...text,x:e.x+(e.width-text.width)/2,y:e.y+(e.height-text.height)/2,containerId:e.id,textAlign:"center",verticalAlign:"middle"})
    return newElementWith(e,{boundElements:[...(e.boundElements||[]).filter(b=>b.type!=="text"),{id:text.id,type:"text"}],strokeColor:color[n.status]})
   }
   if(e.strokeColor!==color[n.status])return newElementWith(e,{strokeColor:color[n.status]})
  }
  if(e.type==="text"&&e.containerId){
   const linked=task(find(e.containerId,es))
   if(linked&&e.originalText!==format(linked))return newElementWith(e,{text:format(linked),originalText:format(linked)})
  }
  if(e.type==="arrow"){
   const pair=info(e,es).edge,dep=meta(e).dependency
   if(dep&&(!pair||dep!==pair.src+":"+pair.dst||!host.linked(pair))){
    return newElementWith(e,{customData:{...meta(e),dependency:null},strokeColor:meta(e).oldColor||"#343a40",strokeWidth:2})
   }
  }
  return e
 })
 if(extra.length||result.some((e,i)=>e!==es[i]))update([...result,...extra],{},Capture.NEVER)
 render()
}
const sent=new Set(Object.keys(board.files))
function payload(){
 const files={}
 for(const [id,item] of Object.entries(api.getFiles()))if(!sent.has(id))files[id]=item
 const elements=scene().map(e=>{
  if(e.customData?.project&&e.customData.project!==board.p)return {...e,customData:undefined}
  return e
 })
 return {action:"save",p:board.p,id:board.id,rev:board.rev,elements,view:view(api.getAppState()),files}
}
function flush(){
 clearTimeout(timer)
 serial=serial.catch(()=>{}).then(async()=>{
  if(!dirty||!api)return
  const tick=counter,args=payload()
  if(last===signature(scene())&&!Object.keys(args.files).length){args.action="view";delete args.elements}
  const result=await host.request(args)
  board.rev=result.rev
  if(result.conflict){board.id=result.id;await host.conflict(result.id)}
  Object.keys(args.files).forEach(id=>sent.add(id))
  last=args.action==="save"?signature(args.elements):last
  if(counter===tick){dirty=false;host.status("已保存")}
 })
 return serial.catch(err=>{host.status("重试保存");throw err})
}
const signature=es=>es.map(e=>e.id+":"+e.version+":"+e.versionNonce).join("|")
let latest="",previousSelection
function onChange(es,state){
 if(!api||loading)return
 const keep=es.filter(e=>!e.isDeleted),key=signature(keep),v=JSON.stringify(view(state))
 if(key!==latest||viewKey!==v){
  latest=key;viewKey=v;dirty=true;counter++
  host.status("保存中");clearTimeout(timer)
  timer=setTimeout(()=>flush().catch(host.error),350)
 }
 const ids=Object.keys(state.selectedElementIds).filter(k=>state.selectedElementIds[k])
 const target=ids.length===1?pick(find(ids[0],keep),keep):null
 const item=info(target,keep),next=JSON.stringify(item)
 if(next!==previousSelection){previousSelection=next;host.select(item)}
}
function add(elements){
 const first=elements[0]
 update([...scene(),...elements],{selectedElementIds:{[first.id]:true}})
}
function dropTask(id,point){
 const n=host.node(id)
 if(!n)return
 let {x,y}=point||coords({clientX:innerWidth/2,clientY:innerHeight/2},api.getAppState())
 if(!point){while(hit({x,y})){x+=42;y+=65}}
 const items=convert([{type:"rectangle",x:x-104,y:y-48,width:208,height:96,roundness:{type:3},roughness:1,
  strokeColor:color[n.status],backgroundColor:"#dbe4ff",fillStyle:"hachure",label:{text:format(n),fontSize:19,fontFamily:5}}])
 items[0].customData={project:board.p,task:id}
 add(items)
}
async function fileDrop(id,pt,target){
 const f=host.file(id)
 if(!f)return
 if(target)return host.bind(target,id)
 if(host.image(f)){
  const blob=await (await fetch(host.media(f))).blob(),image=await createImageBitmap(blob)
  const fileId=crypto.randomUUID().replaceAll("-",""),reader=new FileReader()
  const dataURL=await new Promise((ok,no)=>{reader.onload=()=>ok(reader.result);reader.onerror=no;reader.readAsDataURL(blob)})
  api.addFiles([{id:fileId,dataURL,mimeType:blob.type,created:Date.now()}])
  const scale=Math.min(1,420/image.width,320/image.height),width=image.width*scale,height=image.height*scale
  image.close()
  add(restoreElements([{id:crypto.randomUUID(),type:"image",fileId,status:"saved",x:pt.x-width/2,y:pt.y-height/2,width,height,customData:{project:board.p,file:id}}],null))
 }else{
  const items=convert([{type:"rectangle",x:pt.x-110,y:pt.y-36,width:220,height:72,roughness:1,label:{text:f.name,fontSize:19,fontFamily:5}}])
  items[0].customData={project:board.p,file:id}
  add(items)
 }
}
function hit(pt){
 return [...scene()].reverse().find(e=>shapes.includes(e.type)&&pt.x>=e.x&&pt.x<=e.x+e.width&&pt.y>=e.y&&pt.y<=e.y+e.height)
}
for(const name of ["dragover","drop"])window.addEventListener(name,e=>{
 if(!api)return
 const t=e.dataTransfer,own=host.dragged(),node=t.types.includes("application/x-sztuer-task")
 const pt=coords(e,api.getAppState()),n=task(hit(pt))
 if(!own&&!node&&(!n||!t.files.length&&name==="drop"))return
 e.preventDefault();e.stopImmediatePropagation()
 if(name!=="drop"){t.dropEffect="copy";return}
 if(node)dropTask(t.getData("application/x-sztuer-task"),pt)
 else if(own)fileDrop(own,pt,n?.id).catch(host.error)
 else host.importFiles(n.id,Array.from(t.files))
},true)
window.addEventListener("contextmenu",e=>{
 if(!api||e.target.closest("input,textarea,[contenteditable]"))return
 const state=api.getAppState(),pt=coords(e,state)
 const el=hit(pt)||scene().find(item=>item.type==="arrow"&&item.points.slice(1).some(([x,y],i)=>{
  const [a,b]=item.points[i],u=pt.x-item.x,v=pt.y-item.y
  const t=Math.max(0,Math.min(1,((u-a)*(x-a)+(v-b)*(y-b))/((x-a)**2+(y-b)**2||1)))
  return Math.hypot(a+t*(x-a)-u,b+t*(y-b)-v)<9/state.zoom.value
 }))
 const item=info(el)
 if(item&&(item.shape||item.edge)&&!e.shiftKey){
  e.preventDefault();e.stopImmediatePropagation()
  api.updateScene({appState:{selectedElementIds:{[el.id]:true}},captureUpdate:Capture.NEVER})
  host.menu(item,e.clientX,e.clientY)
 }
},true)
// The upstream link includes a callback to the private local editor.
window.addEventListener("click",event=>{
 if(!event.target.closest?.("a.library-menu-browse-button"))return
 event.preventDefault()
 window.open("https://libraries.excalidraw.com/?theme=light&sort=default","_blank","noopener,noreferrer")
},true)
window.addEventListener("pointerdown",()=>host.dismiss(),true)
window.addEventListener("pagehide",()=>{if(dirty&&api)host.finalSave(payload())})
function mark(id,props){
 update(scene().map(e=>e.id===id?newElementWith(e,props):e),{},Capture.NEVER)
}
function sketch(onlySelection){
 const targets=new Set(Object.keys(api.getAppState().selectedElementIds).filter(id=>api.getAppState().selectedElementIds[id]))
 if(onlySelection&&!targets.size)return false
 const elements=scene().map(e=>{
  if(onlySelection&&!targets.has(e.id)&&!targets.has(e.containerId))return e
  if(e.type==="text")return newElementWith(e,{fontFamily:5,lineHeight:1.25})
  if(shapes.includes(e.type)||e.type==="line"||e.type==="arrow")return newElementWith(e,{roughness:1})
  return e
 })
 update(restoreElements(elements,null,{refreshDimensions:true}))
 return true
}
async function png(){
 if(!scene().length)throw Error("请先绘制内容")
 const blob=await exportToBlob({elements:scene(),files:api.getFiles(),appState:{...api.getAppState(),exportBackground:true,viewBackgroundColor:"#ffffff",exportWithDarkMode:false},mimeType:"image/png",exportPadding:28})
 return new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(",")[1]);r.onerror=no;r.readAsDataURL(blob)})
}
function ready(value){
 if(!value||api)return
 api=value
 requestAnimationFrame(()=>requestAnimationFrame(()=>{
  loading=false;last=latest=signature(scene());viewKey=JSON.stringify(view(api.getAppState()))
  host.ready({sketch,remove:id=>update(scene().filter(e=>e.id!==id&&e.containerId!==id),{selectedElementIds:{}}),flush,dropTask,sync,png,scene,mark,fit:()=>api.scrollToContent(scene(),{fitToContent:true}),
   dependency:(id,pair,on)=>mark(id,on?{strokeColor:"#278452",strokeWidth:4,customData:{project:board.p,dependency:pair.src+":"+pair.dst,oldColor:find(id).strokeColor}}:{strokeColor:meta(find(id)).oldColor||"#343a40",strokeWidth:2,customData:{}})
  })
  sync()
 }))
}
const initial={elements:board.elements,files:board.files,appState:{currentItemRoughness:1,currentItemFontFamily:5,currentItemFontSize:20,viewBackgroundColor:"transparent",...board.view}}
function render(){
 root.render(<Excalidraw langCode="zh-CN" theme={host.dark()?"dark":"light"} initialData={initial}
  excalidrawAPI={ready} onChange={onChange} detectScroll={false}
  UIOptions={{canvasActions:{loadScene:false,saveToActiveFile:false,export:false,saveAsImage:false}}}
  onLinkOpen={(element,event)=>event.preventDefault()} />)
}
render()
