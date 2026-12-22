"use strict";
function createFlow(h){
 const {$,esc,icon,api,toast,field,opts,showDialog,promptName,data,change,node,file}=h
 let editor=null,board=null,frame=null,selection=null,tab=false,busy=false
 const strip=document.createElement("div"),popup=document.createElement("div")
 strip.id="flowBar"
 strip.innerHTML='<div class="modes"><button id="mapSwitch" aria-pressed="true">'+icon("list-tree")+'思维导图</button><button id="flowSwitch" disabled aria-pressed="false">'+icon("workflow")+'流程图</button></div><div id="sheetTools" hidden><button id="sheets"></button><button id="flowSave"></button><button id="penStyle" title="为选中内容或整张画板应用手写字体与手绘线条">'+icon("pencil")+'手绘</button><button id="flowFit" title="适应画板">'+icon("scan")+'</button><button id="flowCopy" title="复制流程图">'+icon("files")+'</button><button id="flowImage" title="导出 PNG">'+icon("image")+'</button><div id="flowActs"></div></div>'
 $("workspace").append(strip)
 popup.id="flowPopup";popup.hidden=true;document.body.append(popup)
 const error=e=>toast(e.message||String(e)),call=fn=>(...args)=>Promise.resolve().then(()=>fn(...args)).catch(error)
 const request=args=>api("flow",args)
 const linked=({src,dst})=>node(dst)?.parent===src||data().edges.some(e=>e.src===src&&e.dst===dst)
 const status=s=>$("flowSave").textContent=s
 const flush=async()=>{if(editor)await editor.flush()}
 const dismiss=()=>popup.hidden=true
 function popupAt(x,y){
  popup.hidden=false
  popup.style.left=Math.max(6,Math.min(x,innerWidth-popup.offsetWidth-8))+"px"
  popup.style.top=Math.max(6,Math.min(y,innerHeight-popup.offsetHeight-8))+"px"
 }
 document.addEventListener("pointerdown",e=>{if(!popup.contains(e.target))dismiss()},true)
 function button(container,name,fn,active=false){
  const b=document.createElement("button");b.type="button";b.textContent=name;b.classList.toggle("picked",active)
  b.onclick=call(async()=>{dismiss();await fn()})
  container.append(b);return b
 }
 function sheets(){
  if(!board)return
  popup.replaceChildren()
  for(const s of board.boards)button(popup,s.name,()=>mount("open",{id:s.id}),s.id===board.id)
  popup.append(document.createElement("hr"))
  button(popup,"＋ 新建画板",()=>promptName("新建画板","流程图 "+(board.boards.length+1),name=>mount("new",{name})))
  button(popup,"复制画板",()=>mount("copy"))
  button(popup,"重命名",()=>promptName("画板名称",board.name,name=>mount("rename",{name})))
  button(popup,"删除画板",()=>showDialog("删除画板","删除「"+esc(board.name)+"」？项目任务、文件和正式依赖都会保留。",()=>mount("delete"),"删除"))
  const r=$("sheets").getBoundingClientRect();popupAt(r.left,r.bottom+7)
 }
 function list(){
  const side=$("sidebar")
  side.classList.toggle("flowTasks",!!board&&tab)
  side.querySelector(".flowTabs")?.remove()
  side.querySelector(".flowList")?.remove()
  if(!board)return
  const tabs=document.createElement("div"),items=document.createElement("div")
  tabs.className="flowTabs";items.className="flowList"
  side.querySelector(".side-title").before(tabs)
  side.querySelector(".tree").after(items)
  button(tabs,"项目文件",()=>{tab=false;list()},!tab)
  button(tabs,"项目节点",()=>{tab=true;list()},tab)
  if(!tab)return
  const input=document.createElement("input");input.placeholder="搜索节点，拖入或点击添加";items.append(input)
  const rows=document.createElement("div");items.append(rows)
  function filter(){
   rows.replaceChildren()
   for(const n of data().nodes.filter(n=>n.title.toLowerCase().includes(input.value.trim().toLowerCase()))){
    const b=button(rows,n.title,()=>editor?.dropTask(n.id))
    b.draggable=true;b.title=n.title+" · "+n.status
    b.ondragstart=e=>{e.dataTransfer.setData("application/x-sztuer-task",n.id);e.dataTransfer.effectAllowed="copy"}
    b.insertAdjacentHTML("afterbegin",icon("waypoints"))
   }
   if(!rows.children.length)rows.textContent="暂无匹配节点"
  }
  input.oninput=filter;filter()
 }
 function reset(){
  editor=null;board=null;window.flowHost=null;frame?.remove();frame=null;selection=null
  document.body.classList.remove("flowActive");$("sheetTools").hidden=true
  $("flowSwitch").setAttribute("aria-pressed","false");$("mapSwitch").setAttribute("aria-pressed","true")
  $("flowActs").replaceChildren();dismiss();list()
 }
 async function leave(){await flush();reset();h.clear()}
 async function mount(action="open",args={}){
  if(busy)return
  busy=true
  try{
   await flush()
   const p=data().p
   const remembered=localStorage.getItem("sheet:"+p)
   if(action==="open"&&!board&&!args.id&&remembered){
    const boards=await request({action:"list",p})
    if(boards.some(s=>s.id===remembered))args.id=remembered
   }
   const result=await request({action,id:board?.id,rev:board?.rev,...args,p})
   localStorage.setItem("sheet:"+p,result.id)
   if(p!==data().p)return
   const first=!board
   if(first)tab=true
   if(action==="delete")await h.reload()
   reset();h.clear()
   board=result
   document.body.classList.add("flowActive")
   $("sheetTools").hidden=false
   $("flowSwitch").setAttribute("aria-pressed","true");$("mapSwitch").setAttribute("aria-pressed","false")
   $("sheets").textContent=board.name+"  ⌄";status("载入中")
   list()
   frame=document.createElement("iframe");frame.id="flowFrame";frame.title="流程图编辑器"
   window.flowHost={board,request,linked,status,node,file,media:h.media,image:h.image,dragged:h.dragged,error,dismiss,
    dark:()=>document.body.classList.contains("dark"),
    bind:(n,f)=>change("bind",{n,f},"已关联文件"),
    importFiles:(n,files)=>window.chrome?.webview?.postMessageWithAdditionalObjects("dropPaths:"+p+"::"+n,files),
    ready:ed=>{if(board!==result)return;editor=ed;status("已保存")},
    conflict:async id=>{board.boards=await request({action:"list",p});board.name=board.boards.find(s=>s.id===id).name;$("sheets").textContent=board.name+" ⌄";toast("已另存冲突副本，原画板保留")},
    finalSave:args=>{const xhr=new XMLHttpRequest();xhr.open("POST","api",false);xhr.setRequestHeader("X-Atlas","desktop");xhr.send(JSON.stringify({op:"flow",...args}))},
    select:item=>{
     selection=item;actions($("flowActs"),item)
     if(item?.n)h.openNode(item.n)
     else if(item?.f&&file(item.f))h.openFile(item.f)
     else h.clear()
    },
    menu:(item,x,y)=>{
     const r=frame.getBoundingClientRect()
     actions(popup,item);popupAt(x+r.left,y+r.top)
    }}
   frame.src="editor.html";$("workspace").prepend(frame)
   setTimeout(()=>{if(board===result&&!editor)status("重新载入")},8000)
  }finally{busy=false}
 }
 function convert(item){
  const key="flow-parent:"+board.p
  const rows=[["","项目根级"],...data().nodes.map(n=>[n.id,n.title])]
  showDialog("转为项目节点",field("任务名称",'<input id="flowTitle" required maxlength="150" value="'+esc(item.title)+'">')+
   field("选择父节点",'<input id="flowSearch" placeholder="搜索父节点"><select id="flowParent" size="5">'+opts(rows,localStorage.getItem(key))+'</select>'),async()=>{
     const parent=$("flowParent").value,title=$("flowTitle").value
     await flush()
     const res=await request({action:"convert",shape:item.id,parent,title,id:board.id,rev:board.rev})
     board.rev=res.rev;localStorage.setItem(key,parent)
     await h.reload()
     editor.mark(item.id,{customData:{project:board.p,task:res.node}})
     editor.sync();await flush();h.openNode(res.node);toast("已加入思维导图")
   },"转换")
  $("flowSearch").oninput=e=>{$("flowParent").innerHTML=opts(rows.filter(([,name])=>name.includes(e.target.value)),"");$("flowParent").selectedIndex=0}
 }
 function actions(container,item){
  container.replaceChildren();if(!item)return
  if(item.n){
   button(container,"定位任务",async()=>{await leave();h.openNode(item.n,true)})
   if(container===popup)button(container,"删除项目节点",()=>{h.openNode(item.n);return h.remove()})
  }else if(item.shape){
   if(item.stale){
    button(container,"解除失效引用",()=>editor.mark(item.id,{customData:{}}))
    button(container,"重新绑定",()=>showDialog("重新绑定",field("项目节点",'<select id="relink">'+opts(data().nodes.map(n=>[n.id,n.title]),"")+'</select>'),()=>{
     if(!$("relink").value)throw Error("请选择项目节点")
     editor.mark(item.id,{customData:{project:board.p,task:$("relink").value}});editor.sync()
    }))
   }
   button(container,"转为项目节点",()=>convert(item))
  }
  if(item.edge){
   const pair=item.edge,exists=linked(pair)
   button(container,exists?"解除项目依赖":"设为前置依赖",async()=>{
    await change(exists?"disconnect":"connect",{...pair,flow:true},exists?"已解除依赖":"已设置前置依赖")
    editor.dependency(item.id,pair,!exists)
    actions($("flowActs"),item)
   })
  }
  if(container===popup)button(container,"移除画板图形",()=>editor.remove(item.id))
 }
 function sync(){$("flowSwitch").disabled=false;if(board){list();editor?.sync();actions($("flowActs"),selection)}}
 $("flowSwitch").onclick=call(()=>!board&&mount())
 $("mapSwitch").onclick=call(()=>board&&leave())
 $("flowSave").onclick=call(()=>editor?flush():mount())
 $("sheets").onclick=sheets
 $("penStyle").onclick=()=>{
  if(!editor)return
  if(editor.sketch(true))return
  showDialog("整张画板改为手绘风格","将画板中文字换成手写体，图形和箭头换成手绘线条。保留颜色、位置和项目关联。可在画布上按 Ctrl+Z 撤销。",()=>editor.sketch(false),"应用手绘")
 }
 $("flowFit").onclick=()=>editor?.fit()
 async function png(copy){
  if(!editor)return
  const image=await editor.png()
  if(await api("flowPNG",{copy,image}))toast(copy?"流程图已复制":"流程图已导出")
 }
 $("flowCopy").onclick=call(()=>png(true));$("flowImage").onclick=call(()=>png(false))
 return {sync,flush,reset,leave,mount,active:()=>!!board,refresh:async()=>{if(!board)return;const boards=await request({action:"list"});await mount("open",{id:boards.find(s=>s.id===board.id)?.id})}}
}
