"use strict";
window.mindView = function({$,esc,btn,field,opts,node,state,change,showDialog,toast}) {
 const names={branch:"分支",relation:"关系",dependency:"依赖"}
 const directions=[["right","向右生长"],["both","左右发散"],["down","向下生长"]]
 let mode="branch"
 const edit=args=>change("mind",args)
 function tools(){
  return '<select id="mapDirection" aria-label="布局方向">'+opts(directions,state().layouts?.[0]?.direction||"right")+'</select>'+
   '<select id="linkMode" title="选择拖动连接点时创建的连线" aria-label="连线类型">'+opts(Object.entries(names).map(([k,v])=>[k,v+"线"]),mode)+'</select>'
 }
 document.addEventListener("change",e=>{
  if(e.target.id==="linkMode")mode=e.target.value
 })
 function annotate(src,dst){
  const item=state().relations.find(r=>r.src===src&&r.dst===dst)
  showDialog("自由关系线",'<p>'+esc(node(src).title)+' ↝ '+esc(node(dst).title)+'</p>'+
   field("说明",'<input id="relLabel" maxlength="80" placeholder="例如，共用安装孔" value="'+esc(item?.label)+'">')+
   field("线条颜色",'<input type="color" id="relColor" value="'+(item?.color||"#8471d6")+'">')+
   field("弯曲程度",'<input type="range" min="-250" max="250" id="relBend" value="'+(item?.bend??72)+'">'),
   ()=>edit({action:"relation",src,dst,label:$("relLabel").value,color:$("relColor").value,bend:+$("relBend").value}))
 }
 async function connect(src,dst){
  if(src===dst)return
  if(mode==="relation")return annotate(src,dst)
  if(mode==="dependency")return edit({action:"dependency",src,dst})
  const n=node(dst)
  const move=()=>edit({action:"parent",n:dst,parent:src})
  if(n.parent&&n.parent!==src)return showDialog("移动分支","将「"+esc(n.title)+"」移到「"+esc(node(src).title)+"」下？",move,"移动")
  if(n.parent!==src)await move()
 }
 function convert(n){
  const links=state().edges.filter(e=>e.src===n.id||e.dst===n.id)
  const kind=n.kind==="task"?"idea":"task"
  const save=()=>edit({action:"convert",n:n.id,kind,confirm:true})
  if(kind==="idea"&&links.length){
   return showDialog("转为想法","将解除以下任务依赖，保留文件和验收记录。"+
    links.map(e=>'<p>'+esc(node(e.src).title)+' → '+esc(node(e.dst).title)+'</p>').join(""),save,"解除并转换")
  }
  return save()
 }
 function typePanel(n){
  const idea=n.kind==="idea"
  return '<div class="mind-type row between"><span>'+(idea?"想法":n.summary?"汇总任务":"任务")+'</span>'+
   btn("convertMind","",idea?"转为任务":"转为想法","outline")+'</div>'+
   (!idea?btn("countMind","",n.summary?"计入项目进度":"设为汇总任务","mind-text"):"")
 }
 function links(n){
  const id=n.id,rows=[]
  if(n.parent)rows.push('<div class="row between">父级 · '+esc(node(n.parent).title)+btn("detachMind","x","解除父级")+'</div>')
  for(const [action,items] of [["dependency",state().edges],["relation",state().relations]]){
   for(const {src,dst,label} of items){
    if(src!==id&&dst!==id)continue
    const attrs='data-src="'+src+'" data-dst="'+dst+'" data-type="'+action+'"'
    const title=(action==="dependency"?(src===id?"后置 · ":"前置 · "):"关联 · ")+node(src===id?dst:src).title
    rows.push('<div class="row between"><span class="truncate">'+esc(title)+(label?' / '+esc(label):'')+'</span>'+
     (action==="relation"?btn("editRelation","pencil","编辑关系线","ib",attrs):"")+
     btn("removeMind","x","断开"+names[action]+"线","ib",attrs)+'</div>')
   }
  }
  return '<div class="section">节点关系</div>'+ (rows.join("")||'<small>从节点两侧拖出连线，在工具栏切换类型</small>')
 }
 function wires(nodes,path){
  const byId=new Map(nodes.map(n=>[n.id,n]))
  const edgeSet=new Set(state().edges.map(e=>e.src+"/"+e.dst))
  const branches=nodes.filter(n=>n.parent).map(n=>({src:n.parent,dst:n.id,type:"branch"}))
  const all=branches.concat(state().edges.filter(e=>byId.get(e.dst)?.parent!==e.src).map(e=>({...e,type:"dependency"})),
    state().relations.map(e=>({...e,type:"relation"})))
  const spanning=new Set(branches.filter(e=>byId.get(e.dst).x-byId.get(e.src)?.x>422).map(e=>e.src))
  return all.map(({src,dst,type,label,color,bend})=>{
   const a=byId.get(src),b=byId.get(dst)
   if(!a||!b)return ""
   const dep=type==="dependency",rel=type==="relation",both=type==="branch"&&edgeSet.has(src+"/"+dst)
   const vertical=Math.abs(a.x-b.x)<215
   const dir=vertical?Math.sign(b.y-a.y):Math.sign(b.x-a.x)
   const height=n=>n.preview_file||state().binds.some(link=>link.n===n.id&&/\.(png|jpe?g|gif|webp|bmp)$/i.test(state().files.find(f=>f.id===link.f)?.name||""))?180:125
   let x=a.x+105+(vertical?0:dir*106),y=a.y+65+(vertical?(dir>0?height(a)-65:-65):0)
   let u=b.x+105-(vertical?0:dir*106),v=b.y+65+(vertical?(dir>0?-65:height(b)-65):0)
   const mx=(x+u)/2,my=(y+v)/2
   const arc=rel?bend:dep?-48:0
   const cx=mx+(vertical?arc:0),cy=my+(vertical?0:arc)
   let d=type==="branch"?(vertical?'M'+x+' '+y+' C'+x+' '+my+' '+u+' '+my+' '+u+' '+v:
     dir>0?window.ink.cord(path(a,b,nodes,spanning.has(src)),src+dst):
     'M'+x+' '+y+' C'+mx+' '+y+' '+mx+' '+v+' '+u+' '+v):
     'M'+x+' '+y+' Q'+cx+' '+cy+' '+u+' '+v
   const ink=color||(dep?"#dc8057":a.wire_color)
   const attrs='data-type="'+type+'" data-src="'+src+'" data-dst="'+dst+'"'
   const angle=Math.atan2(v-cy,u-cx)*180/Math.PI
   const arrow=dep||both?'<polygon points="0,0 -12,-5 -9,0 -12,5" fill="#dc8057" transform="translate('+u+' '+v+') rotate('+angle+')"/>':""
   const text=label?'<text '+attrs+' x="'+((mx+cx)/2)+'" y="'+((my+cy)/2-6)+'" text-anchor="middle" fill="'+ink+'">'+esc(label)+'</text>':""
   return '<path '+attrs+' style="stroke:'+ink+'" stroke-dasharray="'+(dep?"7 5":rel?"3 5":"none")+'" d="'+d+'"><title>'+names[type]+(both?" · 含任务依赖":"")+'线 · 右键编辑</title></path>'+arrow+text
  }).join("")
 }
 function menu({src,dst,type}){
  const items=[]
  if(type==="branch")items.push(["解除父级",()=>edit({action:"parent",n:dst,parent:null})])
  if(type==="relation")items.push(["编辑关系线",()=>annotate(src,dst)],["移除关系线",()=>edit({action:type,src,dst,remove:true})])
  if(type==="dependency"||type==="branch"&&state().edges.some(e=>e.src===src&&e.dst===dst))
   items.push(["解除任务依赖",()=>edit({action:"dependency",src,dst,remove:true})])
  return items
 }
 return {tools,connect,convert,annotate,typePanel,links,wires,menu}
}
