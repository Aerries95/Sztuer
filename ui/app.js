(function(){
"use strict";
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icon=(name,cls="")=>`<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${glyphs[name]||glyphs.file}</svg>`;
const btn=(action,g,label,cls="ib",attrs="")=>`<button type="button" data-act="${action}" class="${cls}" aria-label="${esc(label)}" title="${esc(label)}" ${attrs}>${g?icon(g):""}${cls.split(" ").includes("ib")?"":esc(label)}</button>`;
const opts=(items,selected)=>items.map(([value,label])=>`<option value="${esc(value)}" ${value===(selected||"")?"selected":""}>${esc(label)}</option>`).join("");
const states=["待开始","进行中","审核","完成","搁置"];
let data,sel=null,expanded=new Set(),hidden=false,panMode=false,tx=0,ty=0,zoom=1,modalAction,entries=[],drag=null,toastTimer,skipClick=false;
let selectedNodes=new Set();
let indexedFiles,filesById,childrenByParent;
function indexFiles(){
 if(indexedFiles===data.files)return;
 filesById=new Map();childrenByParent=new Map();
 for(const f of data.files){
  filesById.set(f.id,f);
  if(!childrenByParent.has(f.parent))childrenByParent.set(f.parent,[]);
  childrenByParent.get(f.parent).push(f)
 }
 indexedFiles=data.files
}
const file=id=>{indexFiles();return filesById.get(id)},node=id=>data.nodes.find(n=>n.id===id);
const children=id=>{indexFiles();return childrenByParent.get(id)||[]};
const project=()=>data.projects.find(p=>p.id===data.p);
const visible=f=>!f.inTrash&&(hidden||!f.hidden);
const media=f=>`media/${data.p}/${f.id}`;
const isImage=f=>/\.(png|jpe?g|webp|gif|bmp)$/i.test(f.name);
const fileIcon=f=>f.dir?"folder":isImage(f)?"image":/\.(js|py|css|json|html|cs|cpp|ts)$/i.test(f.name)?"code":"file-text";
const directLinks=n=>data.binds.filter(b=>b.n===n.id).map(b=>file(b.f)).filter(visible);
function related(n){
 const links=directLinks(n),folders=new Set(links.filter(f=>f.dir).map(f=>f.id));
 return links.filter(f=>{for(let p=f.parent;p;p=file(p)?.parent)if(folders.has(p))return false;return true})
}
const unfoldedLinks=new Set();
const textFile=f=>/\.(txt|md|csv|log|json|js|ts|jsx|tsx|css|py|rs|html?|xml|yaml|yml|ini|c|cpp|h|cs|java|go|sh|sql|toml)$/i.test(f.name);
const bytes=n=>n<1024?n+" B":n<1048576?(n/1024).toFixed(1)+" KB":(n/1048576).toFixed(1)+" MB";
const parent=()=>sel?.kind==="f"?(file(sel.id).dir?sel.id:file(sel.id).parent):null;
function toast(message){$("toast").textContent=message;$("toast").className="show";clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").className="",3500)}
async function api(op,args={}){if(flow.active()&&["create","state","deleteProject","restoreProject","backup","undo","redo","rollback","applyPlan"].includes(op))await flow.flush();const r=await fetch("api",{method:"POST",headers:{"Content-Type":"application/json","X-Atlas":"desktop"},body:JSON.stringify({p:data?.p,op,...args})});const v=await r.json();if(!r.ok)throw Error(v);return v}
async function change(op,args={},message){const graphOnly=["mind","arrangeCanvas","pin","node","nodeText","moveNodes","dropNode","deleteNode","deleteNodes","connect","disconnect","bind","unbind","directoryMap"].includes(op);
 const result=await api(op,{...args,graphOnly});
 if(result.graphOnly){const old=data.nodes;Object.assign(data,{relations:result.relations,layouts:result.layouts,redo:result.redo,progress:result.progress,nodes:result.nodes,binds:result.binds,shortcuts:result.shortcuts,edges:result.edges,undo:result.undo});
  if(sel?.kind==="n"&&!node(sel.id))sel=null;
  for(const id of selectedNodes)if(!node(id))selectedNodes.delete(id);
  draw();inspect();syncPanels();updateGraphChrome();flow.sync();animateMind(old);if(message)toast(message);return result.selected
 }
 data=result;if(sel?.kind==="f"&&(!file(sel.id)||!visible(file(sel.id))))sel=null;if(sel?.kind==="n"&&!node(sel.id))sel=null;if(op==="undo"||op==="redo"||op==="rollback"){selectedNodes.clear();if(sel?.kind==="n")sel=null}else{for(const id of selectedNodes)if(!node(id))selectedNodes.delete(id)}render();if(op==="undo"||op==="redo"||op==="rollback")await flow.refresh();if(message)toast(message)}
function showDialog(title,html,submit,confirm="确定"){if($("modal").open)$("modal").close();modalAction=submit;$("modal").innerHTML=`<form id="form"><div class="row between"><h2>${esc(title)}</h2>${btn("closeModal","x","关闭")}</div><div class="modalbody">${html}</div>${submit?`<div class="dialogactions">${btn("closeModal","","取消","outline")}<button class="primary" type="submit">${esc(confirm)}</button></div>`:""}</form>`;$("modal").showModal();$("modal").querySelector("input,textarea")?.focus()}
function field(label,html){return `<label class="field">${label}${html}</label>`}
function promptName(title,initial,fn){showDialog(title,field("名称",`<input id="name" required maxlength="150" value="${esc(initial)}">`),()=>fn($("name").value.trim()))}
function projectCard(p,compact=false){
 const action=compact?'data-act="projects"':`data-switch="${p.id}"`;
 const sheets=p.preview.map((f,i)=>`<span aria-hidden="true" class="sheet sheet-${i}">${isImage(f)?`<img src="media/${p.id}/${f.id}" alt="" draggable="false">`:icon(fileIcon(f))}</span>`).join("");
 return `<button type="button" class="folder-card ${compact?"compact":""}" ${action} aria-label="${esc(compact?"我的项目":"打开 "+p.name)}" title="${esc(compact?"我的项目":p.name)}"><span class="folder-art"><span class="folder-back"></span>${sheets}<span class="folder-front"><span class="folder-label"><strong>${esc(p.name)}</strong><small><span class="project-state">${(compact?data.progress:p.progress).status}</span> · ${p.count} 个可见文件</small></span><span class="folder-key">${icon(compact?"chevrons-up-down":"arrow-up-right")}</span></span></span></button>`
}
async function projectGallery(){
 const projects=await api("projects");
 showDialog("我的项目",`<div class="gallery">${projects.map(p=>`<div>${projectCard(p)}${btn("deleteProject","trash-2","删除项目 "+p.name,"ib",`data-id="${p.id}"`)}</div>`).join("")}</div><div class="dialogactions">${btn("removedProjects","trash-2","项目回收站","outline")}${btn("create","plus","新建项目","primary")}</div>`);
}
let detailFolded=false;
function syncPanels(){
 const closed=document.body.classList.contains("closed");
 $("sidebar").inert=closed;
 $("treeOrb").hidden=!closed;
 $("treeOrb").innerHTML=icon("folder-tree");
 $("detailOrb").hidden=!sel||!detailFolded;
 $("detailOrb").innerHTML=icon(sel?.kind==="n"?"waypoints":"file-text");
 $("inspector").classList.toggle("folded",detailFolded);
 $("inspector").inert=detailFolded;
 document.querySelectorAll('[data-act="sidebar"]').forEach(b=>{b.setAttribute("aria-controls","sidebar");b.setAttribute("aria-expanded",String(!closed))});
 document.querySelectorAll('[data-act="detailFold"]').forEach(b=>b.setAttribute("aria-expanded",String(!detailFolded)));
}
let visibleFileCount=0,projectPreview=[];
function progressText(){
 const {status,done,total}=data.progress;
 if(!total)return "暂无任务";
 return `${status} · 已完成 ${done}/${total} 项任务`;
}
function updateGraphChrome(){
 const total=data.nodes.length;
 $("tools").querySelector('[data-act="arrangeCanvas"]').disabled=!total;
 const summary=$("heading").querySelector(".summary");
 summary.textContent=progressText();
 $("sidebar").querySelector(".project-state").textContent=data.progress.status;
 const undo=$("header").querySelector('[data-act="undo"]');undo.disabled=!data.undo?.length;
 undo.title=data.undo?.length?"撤销："+data.undo[0].name:"暂无可撤销操作";undo.setAttribute("aria-label",undo.title)
}
function render(){
 const modes=document.querySelector(".modes");
 $("sidebar").classList.toggle("show-hidden",hidden);
 applyAppearance(data.appearance);
 const files=data.files.filter(f=>!f.inTrash&&!f.dir);
 const shown=files.filter(f=>!f.hidden).sort((a,b)=>Number(isImage(b))-Number(isImage(a)));
 visibleFileCount=shown.length;projectPreview=shown.slice(0,3);
 $("header").innerHTML=`${window.chrome?.webview?"":btn("sidebar",document.body.classList.contains("closed")?"panel-left-open":"panel-left-close","切换文件树")}<div class="spacer"></div><button ${window.chrome?.webview?"hidden":""} class="searchbar" data-act="search">${icon("search")}<span>搜索项目</span><kbd>Ctrl K</kbd></button>${btn("undo","undo-2",data.undo?.length?"撤销："+data.undo[0].name:"暂无可撤销操作","ib",data.undo?.length?"":"disabled")}${btn("settings","settings-2","设置")}${btn("theme",document.body.classList.contains("dark")?"sun":"moon","切换主题")}${btn("export","download","导出项目","primary export")}`;
 $("header").querySelector(".spacer").before(modes);
 window.chrome?.webview?.postMessage("project:"+project().name);window.chrome?.webview?.postMessage(document.body.classList.contains("dark")?"theme:dark":"theme:light");
 $("sidebar").innerHTML=`${btn("sidebar","panel-left-close","收纳文件树","ib tree-collapse")}${projectCard({...project(),count:shown.length,preview:shown.slice(0,3)},true)}<div class="side-title">项目文件 <span class="spacer"></span>${btn("newFile","file-plus-2","新建文件")}${btn("folder","folder-plus","新建文件夹")}${btn("importMenu","upload","导入文件或文件夹")}${btn("refresh","rotate-ccw","刷新文件")}</div><div class="drop-root" data-root>项目根目录</div><div class="tree">${tree(null,0)||'<div class="empty">项目目录为空</div>'}</div><div class="side-bottom">${btn("hidden",hidden?"eye":"eye-off",hidden?"已显示隐藏项":"显示隐藏项",hidden?"active":"side") }<button data-act="recycle">${icon("trash-2")}回收站<b>${data.files.filter(f=>f.trash).length}</b></button></div>`;
 $("heading").innerHTML=`<div><h1>流程画布</h1><div class="summary">${progressText()}</div></div><button class="newnode" data-act="newNode" aria-label="新建节点" title="新建节点">${icon("plus")}<span>新建节点</span></button>`;
 $("tools").innerHTML=`<div class="floating glass">${btn("pointer","mouse-pointer-2","选择节点 · 拖动空白处框选","ib "+(!panMode?"active":""))}${btn("hand","hand","平移画布","ib "+(panMode?"active":""))}<i class="vsep"></i>${btn("minus","minus","缩小")}<span class="scale"></span>${btn("plus","plus","放大")}<i class="vsep"></i>${mind.tools()}${btn("arrangeCanvas","list-tree","自动整理导图","ib",data.nodes.length?"":"disabled")}${btn("directoryMap","folder-tree","按目录生成导图")}${btn("copyGraphPng","files","复制导图到剪贴板")}${btn("graphPng","image","导出完整导图为 PNG")}${btn("fit","scan","适应画布")}</div>`;
 $("sidebar").querySelector(".side-bottom").insertAdjacentHTML("afterbegin",btn("inbox","files","未关联文件","side")+btn("impacts","workflow","文件变更影响","side"));
 const count=impactRows().length;
 $("sidebar").querySelector(".side-bottom").insertAdjacentHTML("afterbegin",btn("timeline","workflow","项目时间线","side"));
 if(count)$("sidebar").querySelector('[data-act="impacts"]').insertAdjacentHTML("beforeend",`<b>${count} 待复核</b>`);
 if(focusId)$("heading").insertAdjacentHTML("beforeend",btn("exitFocus","arrow-up-right","退出分支专注","outline"));
 draw();inspect();syncPanels();flow.sync()
}
const savingVisibility=new Set();
function updateBoundCards(ids){
 const affected=new Set();
 for(const b of data.binds)if(ids.has(b.f))affected.add(b.n);
 for(const s of data.shortcuts||[])if(ids.has(s.f))affected.add(s.n);
 for(const id of affected){
  const card=$("board").querySelector(`[data-node="${id}"]`);
  if(!card)continue;
  card.outerHTML=nodeCard(node(id));
  loadExcerpts($("board").querySelector(`[data-node="${id}"]`))
 }
 return affected
}
function updateVisibility(mode,item,value){
 const changed=new Set(),parents=new Set(),pending=[item];
 let countChange=0;
 item[mode]=mode==="soft"?Number(value):!!value;
 while(pending.length){
  const f=pending.pop(),next=!!(f.soft||f.system||file(f.parent)?.hidden);
  if(next!==f.hidden){
   changed.add(f.id);parents.add(f.parent);f.hidden=next;
   if(!f.dir&&!f.inTrash)countChange+=next?-1:1;
   for(const child of children(f.id))pending.push(child)
  }
 }
 const row=document.getElementById("file-"+item.id);
 if(row){
  const updateRow=(el,f)=>{
   el.classList.toggle("hiddenfile",!!f.hidden);
   el.querySelector(".row-eye").outerHTML=visibilityButton(f)
  };
  updateRow(row,item);
  let el=row.nextElementSibling;
  const indent=parseInt(row.style.paddingLeft);
  while(el?.matches(".tree-row")&&parseInt(el.style.paddingLeft)>indent){
   updateRow(el,file(el.dataset.file));el=el.nextElementSibling
  }
 }
 if(countChange){
  visibleFileCount+=countChange;
  const card=$("sidebar").querySelector(".folder-card");
  if(!value||projectPreview.some(f=>changed.has(f.id))){
   const shown=data.files.filter(f=>!f.dir&&!f.inTrash&&!f.hidden);
   const images=shown.filter(isImage).slice(0,3);
   const preview=images.concat(shown.filter(f=>!isImage(f)).slice(0,3-images.length));
   if(preview.map(f=>f.id).join()!==projectPreview.map(f=>f.id).join()){
    projectPreview=preview;
    card.outerHTML=projectCard({...project(),count:visibleFileCount,preview},true)
   }
  }
  $("sidebar").querySelector(".folder-label small").textContent=visibleFileCount+" 个可见文件"
 }
 const affected=hidden?new Set():updateBoundCards(changed);
 if(sel?.kind==="f"&&(!visible(file(sel.id))||sel.id===item.id||parents.has(sel.id))){
  if(!visible(file(sel.id)))sel=null;
  inspect();syncPanels()
 }else if(sel?.kind==="n"&&(affected.has(sel.id)||directLinks(node(sel.id)).some(f=>f.dir&&unfoldedLinks.has(sel.id+"/"+f.id)))){
  inspect()
 }
}
async function visibilityChange(mode,id,message){
 const p=data.p,key=p+"/"+id;
 if(savingVisibility.has(key))return;
 savingVisibility.add(key);
 const original=file(id),old=!!original[mode],selection=sel;
 try{
  if(mode==="soft")updateVisibility(mode,original,!old);
  const result=await api(mode,{p,f:id,delta:true});
  if(data.p!==p||!file(id))return;
  if(!!file(id)[mode]!==result.value)updateVisibility(mode,file(id),result.value);
  data.undo=result.undo;
  const undo=$("header").querySelector('[data-act="undo"]');undo.disabled=false;
  undo.title="撤销："+result.undo[0].name;undo.setAttribute("aria-label",undo.title);
  toast(message)
 }catch(err){
  if(mode==="soft"&&data.p===p&&file(id)===original){
   updateVisibility(mode,original,old);
   if(!sel&&selection?.kind==="f"&&visible(file(selection.id)))openFile(selection.id)
  }
  throw err
 }finally{savingVisibility.delete(key)}
}
function toggleHiddenView(){
 hidden=!hidden;
 $("sidebar").classList.toggle("show-hidden",hidden);
 const button=$("sidebar").querySelector('[data-act="hidden"]');
 button.outerHTML=btn("hidden",hidden?"eye":"eye-off",hidden?"已显示隐藏项":"显示隐藏项",hidden?"active":"side");
 updateBoundCards(new Set(data.files.filter(f=>f.hidden).map(f=>f.id)));
 if(sel?.kind==="f"&&!visible(file(sel.id)))sel=null;
 inspect();syncPanels()
}
function visibilityButton(f){
 const inherited=f.parent&&file(f.parent)?.hidden;
 const reason=inherited?"请先显示上级文件夹":f.system?"请在详情中关闭系统隐藏":"";
 const label=reason||(f.soft?"显示":"隐藏")+"「"+f.name+"」";
 return btn("rowVisibility",f.hidden?"eye-off":"eye",label,"ib row-eye",`data-id="${f.id}" ${reason?"disabled":""}`);
}
function toggleFolder(id){
 const row=document.getElementById("file-"+id);if(!row)return;
 const indent=parseInt(row.style.paddingLeft);
 if(expanded.delete(id)){
  let el=row.nextElementSibling;
  while(el?.matches(".tree-row")&&parseInt(el.style.paddingLeft)>indent){const next=el.nextElementSibling;el.remove();el=next}
 }else{expanded.add(id);row.insertAdjacentHTML("afterend",tree(id,1+(indent-3)/14))}
 row.querySelector(".twist").innerHTML=icon(expanded.has(id)?"chevron-down":"chevron-right")
}
function tree(pid,depth){return children(pid).filter(f=>!f.inTrash).map(f=>`<div class="tree-row ${sel?.id===f.id?"selected":""} ${f.hidden?"hiddenfile":""}" tabindex="0" role="button" draggable="true" id="file-${f.id}" data-file="${f.id}" style="padding-left:${depth*14+3}px" title="${esc(f.name)}">${f.dir?btn("twist",expanded.has(f.id)?"chevron-down":"chevron-right","展开或折叠","ib twist",`data-id="${f.id}"`):'<i style="width:16px"></i>'}${icon(fileIcon(f),f.dir?"type-folder":isImage(f)?"type-image":"type-text")}<span>${esc(f.name)}</span>${visibilityButton(f)}</div>${f.dir&&expanded.has(f.id)?tree(f.id,depth+1):""}`).join("")}
let foldedNodes=new Set(),focusId=null,previousView=null;
function viewState(){return {tx,ty,zoom,folds:[...foldedNodes],focusId}}
function restoreView(v){
 tx=v.tx;ty=v.ty;zoom=v.zoom;focusId=node(v.focusId)?.id||null;
 foldedNodes=new Set(v.folds.filter(id=>node(id)));
 localStorage.setItem("fold:"+data.p,JSON.stringify([...foldedNodes]));
 render()
}
function focusBranch(id){
 if(!focusId)previousView=viewState();
 focusId=id;foldedNodes.delete(id);selectedNodes.clear();sel=null;render();fit()
}
function exitFocus(){
 const v=previousView;previousView=null;focusId=null;
 if(v)restoreView({...v,focusId:null});else{render();fit()}
}
function visibleGraph(){
 const blocked=new Set(),byParent=new Map();
 for(const n of data.nodes){
  if(!byParent.has(n.parent))byParent.set(n.parent,[]);
  byParent.get(n.parent).push(n.id)
 }
 const pending=[...foldedNodes];
 while(pending.length){
  for(const id of byParent.get(pending.pop())||[])if(!blocked.has(id)){blocked.add(id);pending.push(id)}
 }
 let branch=null;
 if(focusId&&node(focusId)){
  branch=new Set();const queue=[focusId];
  while(queue.length){const id=queue.pop();if(branch.has(id))continue;branch.add(id);queue.push(...(byParent.get(id)||[]))}
  for(let id=focusId;id;id=node(id)?.parent)blocked.delete(id);
 }
 return data.nodes.filter(n=>!blocked.has(n.id)&&(!branch||branch.has(n.id)))
}
const mind=window.mindView({$,esc,btn,field,opts,node,state:()=>data,change,showDialog,toast})
function animateMind(old){
 if(matchMedia("(prefers-reduced-motion: reduce)").matches||data.nodes.length>350)return
 const before=new Map(old.map(n=>[n.id,n]))
 const moving=[]
 for(const card of $("board").querySelectorAll("[data-node]")){
  const id=card.dataset.node,n=node(id),start=before.get(id)
  if(!start){card.animate([{opacity:0,scale:.85},{opacity:1,scale:1}],{duration:190});continue}
  if(n.x!==start.x||n.y!==start.y)moving.push({card,n,start})
 }
 if(!moving.length)return
 const svg=$("board").querySelector(".wire"),time=performance.now()
 function tick(now){
  if(!svg.isConnected||drag)return
  const t=Math.max(0,1-(now-time)/210)**3
  const temp=new Map()
  for(const {card,n,start} of moving){
   const dx=(start.x-n.x)*t,dy=(start.y-n.y)*t
   card.style.translate=t?dx+"px "+dy+"px":""
   temp.set(n.id,{...n,x:n.x+dx,y:n.y+dy})
  }
  svg.innerHTML=edges(visibleGraph().map(n=>temp.get(n.id)||n))
  if(t)requestAnimationFrame(tick)
 }
 requestAnimationFrame(tick)
}
function coordinates(){let ns=visibleGraph();if(!ns.length)return [0,0,600,350];return [Math.min(...ns.map(n=>n.x)),Math.min(...ns.map(n=>n.y)),Math.max(...ns.map(n=>n.x+211)),Math.max(...ns.map(n=>n.y+180))]}
function fit(){const [x,y,r,b]=coordinates(),w=$("board").clientWidth,h=$("board").clientHeight;
 zoom=Math.max(.15,Math.min(1.25,(w-75)/(r-x),(h-200)/(b-y)));tx=(w-(r-x)*zoom)/2-x*zoom;ty=110+(h-190-(b-y)*zoom)/2-y*zoom;transform()}
function transform(){const world=$("board").querySelector(".world");if(world)world.style.transform=`translate(${tx}px,${ty}px) scale(${zoom})`;$("tools").querySelector(".scale").textContent=Math.round(zoom*100)+"%"}
function scale(factor,x=$("board").clientWidth/2,y=$("board").clientHeight/2){const old=zoom;zoom=Math.min(2.5,Math.max(.15,zoom*factor));tx=x-(x-tx)*zoom/old;ty=y-(y-ty)*zoom/old;transform()}
function wirePath(source,target,nodes,branched){
 const x=source.x+211,y=source.y+65,ex=target.x,ey=target.y+65;
 if(ex-x>211){
  const obstacles=nodes.filter(n=>n.x>=x && n.x+211<=ex).sort((a,b)=>a.y-b.y);
  if(obstacles.length){
   let lane=y,top=Infinity,bottom=-Infinity;
   for(const n of obstacles){
    if(n.y-6>bottom){top=n.y-6;bottom=n.y+186}
    else bottom=Math.max(bottom,n.y+186);
    if(top<=y && y<=bottom)lane=y-top<bottom-y?top:bottom;
   }
   return `M${x},${y} h24 V${lane} H${ex-24} V${ey} H${ex}`;
  }
 }
 if(branched && ex-x>=48)return `M${x},${y} h24 V${ey} H${ex}`;
 const bend=ex<x?Math.min(32,(x-ex)/2):Math.max(20,(ex-x)*.52);
 return `M${x},${y} C${x+bend},${y} ${ex-bend},${ey} ${ex},${ey}`;
}
function edges(nodes=visibleGraph()){return mind.wires(nodes,wirePath)}
function previewBody(f){
 if(textFile(f))return `<pre class="point-text" data-excerpt="${f.id}"></pre>`;
 return `<button class="item" data-openf="${f.id}">${icon(fileIcon(f))}<span>查看文件</span></button>`
}
function shortcutButtons(n){
 const items=(data.shortcuts||[]).filter(s=>s.n===n.id).map(s=>{
  const f=file(s.f);if(!f||!visible(f))return "";
  let a=f;while(a&&a.id!==s.anchor)a=file(a.parent);
  if(!a)return "";
  return `<button type="button" data-act="launchShortcut" data-id="${f.id}" title="${esc(filePath(f))}" aria-label="打开 ${esc(f.name)}">${icon(fileIcon(f))}<span class="truncate">${esc(f.name)}</span>${icon("arrow-up-right")}</button>`
 }).join("");
 return items?`<div class="node-shortcuts">${items}</div>`:""
}
function nodeCard(n){const links=related(n),preview=directLinks(n).find(f=>f.id===n.preview_file),img=preview?(isImage(preview)?preview:null):links.find(isImage);return `<div class="node ${n.kind} tone${states.indexOf(n.status)} ${selectedNodes.has(n.id)?"chosen":""} ${img?"with-art":""} ${preview?"preview-point":""} ${!n.parent?"root":""} ${!data.nodes.some(c=>c.parent===n.id)?"leaf":""}" data-node="${n.id}" role="button" aria-pressed="${selectedNodes.has(n.id)}" tabindex="0" style="left:${n.x}px;top:${n.y}px">${window.ink.paper(n.id,!!(img||preview))}${img?`<img draggable="false" src="${media(img)}" alt="${esc(img.name)}">`:preview?previewBody(preview):""}<button class="port left" data-port="left" aria-label="输入连接点"></button><button class="port right" data-port="right" aria-label="输出连接点"></button><span class="status">${preview?"文件预览":n.kind==="idea"?"想法":esc(n.status)}</span><strong class="truncate" title="${esc(n.title)}">${esc(n.title)}</strong><small>${icon("link-2")}${links.length} 个关联项</small>${data.nodes.some(c=>c.parent===n.id)?btn("foldNode",foldedNodes.has(n.id)?"chevron-right":"chevron-down",foldedNodes.has(n.id)?"展开分支":"折叠分支","ib branch-toggle",`data-id="${n.id}" aria-expanded="${!foldedNodes.has(n.id)}"`):""}${shortcutButtons(n)}</div>`}
function loadExcerpts(root){
 for(const pre of root.querySelectorAll("[data-excerpt]")){
  api("text",{f:pre.dataset.excerpt}).then(t=>{pre.textContent=t.slice(0,700)}).catch(()=>{pre.textContent="无法读取预览"})
 }
}
function draw(){
 $("board").classList.toggle("hand-mode",panMode);
 const ns=visibleGraph(),wires=edges(ns);
 $("board").innerHTML=`<div class="world"><svg class="wire" width="1" height="1">${wires}</svg>${ns.map(nodeCard).join("")}</div>${ns.length?"":'<div class="board-empty">还没有流程节点<br>'+btn("newNode","plus","新建节点","outline")+'</div>'}`;
 loadExcerpts($("board"));
 const [x,y,r,b]=coordinates();$("minimap").innerHTML=`<svg viewBox="${x-28} ${y-28} ${r-x+56} ${b-y+56}"><g fill="none" stroke="#8cab98" stroke-width="7">${wires}</g>${ns.map(n=>`<rect x="${n.x}" y="${n.y+24}" width="211" height="78" rx="8" fill="${["#a5b0a7","#c48c5e","#a7a0bd","#83ab91","#b69da7"][states.indexOf(n.status)]}"/>`).join("")}</svg>`;$("minimap").title="居中显示全部流程";transform()
}
function openFile(id){
 const f=file(id);if(!f||!visible(f))return;
 const row=document.querySelector(`[data-file="${id}"]`);
 selectedNodes.clear();detailFolded=false;sel={kind:"f",id};
 if(row){
  document.querySelector(".tree-row.selected")?.classList.remove("selected");row.classList.add("selected");
  paintSelection();inspect();syncPanels()
 }else{let p=f.parent;while(p){expanded.add(p);p=file(p).parent}render()}
 document.querySelector(`[data-file="${id}"]`)?.scrollIntoView({block:"nearest"})
}
$("sidebar").addEventListener("dblclick",e=>{
 const row=e.target.closest("[data-file]");if(!row||e.target.closest("button"))return;
 const f=file(row.dataset.file);
 if(f.dir)toggleFolder(f.id);
 else api("openFile",{f:f.id}).catch(err=>toast(err.message))
});
function openNode(id,center=false){selectedNodes=new Set([id]);detailFolded=false;sel={kind:"n",id};if(center){const n=node(id);for(let p=n.parent;p;p=node(p)?.parent)foldedNodes.delete(p);localStorage.setItem("fold:"+data.p,JSON.stringify([...foldedNodes]));tx=($("board").clientWidth-Math.min(355,$("board").clientWidth*.45))/2-(n.x+105)*zoom;ty=$("board").clientHeight/2-(n.y+64)*zoom}if(center)render();else{paintSelection();inspect();syncPanels();document.querySelector(".tree-row.selected")?.classList.remove("selected")}}
function filePath(f){const parts=[f.name];while(f.parent){f=file(f.parent);parts.unshift(f.name)}return parts.join(" / ")}
function linkedRow(n,f,direct){
 const open=unfoldedLinks.has(n+"/"+f.id);
 const toggle=f.dir?btn("toggleLink",open?"chevron-down":"chevron-right","展开或折叠关联目录","ib twist",`data-id="${f.id}" aria-expanded="${open}"`):"";
 const remove=direct?btn("unbind","x","解除绑定","ib",`data-id="${f.id}"`):"";
 const pinned=(data.shortcuts||[]).some(s=>s.n===n&&s.f===f.id);
 const pin=btn("pin","pin",(pinned?"取消固定 ":"固定到节点旁 ")+f.name,"ib link-pin",`data-id="${f.id}" aria-pressed="${pinned}"`);
 let html=`<div class="row linked-row">${toggle}<button class="item" data-openf="${f.id}" title="${esc(f.name)}">${icon(fileIcon(f))}<span class="truncate">${esc(f.name)}</span></button>${pin}${remove}</div>`;
 if(f.dir&&open){
  const children=data.files.filter(c=>c.parent===f.id&&visible(c));
  html+='<div class="linked-children">'+(children.map(c=>linkedRow(n,c,false)).join("")||'<small>空文件夹</small>')+'</div>'
 }
 return html
}
async function quickNode(parent,point,after){
 const board=$("board")
 let x=point?.x??(parent?parent.x+280:Math.round((board.clientWidth*.4-tx)/zoom-105))
 let y=point?.y??(parent?parent.y:Math.round((board.clientHeight*.5-ty)/zoom-62))
 if(!point)while(data.nodes.some(n=>Math.abs(n.x-x)<220&&Math.abs(n.y-y)<180))y+=210
 return mindInput({x,y,parent:parent?.id||null,after,manual:!!point})
}
function startFile(){
 const pid=parent();
 if(pid){expanded.add(pid);render()}
 const tree=$("sidebar").querySelector(".tree"),row=document.createElement("div"),input=document.createElement("input");
 row.className="new-file-row";input.placeholder="文件名";input.setAttribute("aria-label","新文件名");
 row.innerHTML=icon("file-plus-2");row.append(input);
 const anchor=pid?tree.querySelector(`[data-file="${pid}"]`):null;
 if(anchor){anchor.after(row);row.style.paddingLeft=14+parseInt(anchor.style.paddingLeft)+"px"}else tree.prepend(row);
 let done=false;
 async function save(){
  if(done)return;done=true;
  if(!input.value.trim()){row.remove();return}
  try{
   await change("newFile",{parent:pid,name:input.value});
   openFile(data.created)
  }catch(err){
   toast(err.message);done=false;
   if(row.isConnected){input.focus();input.select()}
  }
 }
 input.onblur=save;
 input.onkeydown=e=>{
  if(e.isComposing)return;
  if(e.key==="Escape"){e.stopPropagation();done=true;row.remove()}
  if(e.key==="Enter"){e.preventDefault();e.stopPropagation();save()}
 };
 input.focus()
}
function editNodeText(key){
 const n=sel?.kind==="n"?node(sel.id):null;
 const host=$("inspector").querySelector(`[data-edit-node="${key}"]`);
 if(!n||!host||host.querySelector("input,textarea"))return;
 const input=document.createElement(key==="title"?"input":"textarea");
 if(key==="title")input.maxLength=100;
 input.value=n[key]||"";input.setAttribute("aria-label",key==="title"?"节点名称":"节点说明");
 host.replaceChildren(input);let done=false;
 async function save(){
  if(done)return;done=true;
  const value=input.value;
  if(value===n[key]||key==="title"&&!value.trim()){inspect();return}
  try{
   const result=await api("nodeText",{n:n.id,field:key,value,graphOnly:true});
   if(result.p!==data.p)return;
   Object.assign(data,{nodes:result.nodes,undo:result.undo});draw();inspect();flow.sync();
   const undo=document.querySelector('[data-act="undo"]');
   if(undo&&data.undo?.length){undo.disabled=false;undo.title="撤销："+data.undo[0].name;undo.setAttribute("aria-label",undo.title)}
  }catch(err){toast(err.message);inspect()}
 }
 input.onblur=save;
 input.onkeydown=e=>{
  if(e.isComposing)return;
  if(e.key==="Escape"){e.stopPropagation();done=true;inspect()}
  if(e.key==="Enter"&&(key==="title"||!e.shiftKey)){e.preventDefault();e.stopPropagation();save()}
 };
 input.focus();input.select()
}
$("inspector").addEventListener("dblclick",e=>{const field=e.target.closest("[data-edit-node]");if(field)editNodeText(field.dataset.editNode)});
$("board").addEventListener("dblclick",e=>{const title=e.target.closest(".node strong");if(title)editNodeText("title");else if(e.target.closest(".node")&&!e.target.closest("button"))focusBranch(e.target.closest(".node").dataset.node)});
function inspect(){
 const el=$("inspector");el.hidden=!sel;if(!sel){el.innerHTML="";return}
 const nodeView=sel.kind==="n";let html=`<div class="row between muted"><span>${nodeView?"流程节点":"文件详情"}</span><div class="row">${btn("detailFold","minus","收纳详情")}${btn("dismiss","x","关闭详情")}</div></div>`;
 if(nodeView){const n=node(sel.id),links=related(n);
 html+=`<h2 class="detailtitle" data-edit-node="title" title="双击编辑名称">${esc(n.title)}</h2>${mind.typePanel(n)}${n.kind==="task"?statusGroup(n.status,"status"):""}<div class="section">节点说明</div><p data-edit-node="note" title="双击编辑说明">${esc(n.note)||"暂无说明"}</p><div class="row between section">关联文件${btn("bindMenu","plus","绑定文件")}</div>${links.map(f=>linkedRow(n.id,f,true)).join("")||'<p class="empty">暂无关联文件</p>'}${mind.links(n)}<div class="row wrap section">${btn("editNode","pencil","编辑节点","outline")}${btn("child","git-branch","添加后续节点","outline")}${btn("deleteNode","trash-2","删除节点","danger")}</div>`;
 if(n.kind==="task")html+=nodeRecords(n);
 }else{const f=file(sel.id);const links=data.binds.filter(b=>b.f===f.id).map(b=>node(b.n));
 html+=`<h2 class="detailtitle">${esc(f.name)}</h2><small>${esc(filePath(f))} ${f.dir?"":" · "+bytes(f.size)}</small><div class="section">预览</div>`;
 if(f.dir)html+=`<div class="muted">${data.files.filter(c=>c.parent===f.id&&visible(c)).length} 个直接子项</div>`;
 else if(isImage(f))html+=`<img class="previewimg" src="${media(f)}" alt="${esc(f.name)}">`;
 else if(/\.pdf$/i.test(f.name))html+=`<iframe class="pdfpreview" title="PDF 预览" src="${media(f)}"></iframe>`;
 else if(/\.(txt|md|csv|log|json|js|ts|jsx|tsx|css|py|rs|html?|xml|yaml|yml|ini|c|cpp|h|cs|java|go|sh|sql|toml)$/i.test(f.name)){
 html+='<pre id="textcontent" class="textpreview"></pre>';if(f.size>262144)html+='<small>显示前 256 KB</small>';
 api("text",{f:f.id}).then(t=>{if(sel?.id===f.id&&$("textcontent"))$("textcontent").textContent=t}).catch(e=>toast(e.message))
 }else html+='<p class="empty">此格式暂无内置预览</p>';
 html+=field("备注",`<textarea id="note" placeholder="添加文件说明">${esc(f.note)}</textarea>`)+btn("saveNote","check","保存备注","outline")+`<div class="section">关联节点</div>${links.map(n=>`<button class="item" data-openn="${n.id}">${icon("waypoints")}<span>${esc(n.title)}</span>${icon("arrow-up-right")}</button>`).join("")||'<p class="muted">暂无关联节点</p>'}<div class="section">可见性</div><div class="row wrap">${btn("soft",f.soft?"eye-off":"eye",f.soft?"已软隐藏":"软件内隐藏","outline "+(f.soft?"active":""))}${btn("system","hard-drive",f.system?"已系统隐藏":"系统隐藏","outline "+(f.system?"active":""))}</div><div class="section row wrap">${btn("rename","pencil","重命名","outline")}${btn("moveMenu","folder","移动","outline")}${btn("trash","trash-2","移入回收站","danger")}</div>`

 }el.innerHTML=html
}
function selectProject(s){flow.reset();if(chatProject!==s.p){closeAssistant();assistantSession++;chatProject=null}focusId=null;previousView=null;data=s;foldedNodes=new Set(JSON.parse(localStorage.getItem("fold:"+s.p)||"[]"));selectedNodes.clear();sel=null;expanded=new Set(data.files.filter(f=>f.dir&&!f.parent).map(f=>f.id));render();fit()}
function editNode(existing,predecessor){const list=[["","无"],...data.nodes.filter(n=>n.id!==existing?.id).map(n=>[n.id,n.title])];
 showDialog(existing?"编辑节点":"新建节点",field("节点名称",`<input id="title" required maxlength="100" value="${esc(existing?.title)}">`)+field("父级分支",`<select id="pred">${opts(list,existing?.parent||predecessor)}</select>`)+(existing?.kind==="idea"?"":statusGroup(existing?.status||states[0],"ns"))+field("说明",`<textarea id="nn">${esc(existing?.note)}</textarea>`),async()=>{
 const p=node($("pred").value);let x=existing?.x??(p?p.x+284:0),y=existing?.y??(p?p.y:0);
 if(!existing)while(data.nodes.some(n=>Math.abs(n.x-x)<220&&Math.abs(n.y-y)<180))y+=215;
 await change("node",{id:existing?.id,title:$("title").value,parent:p?.id||null,status:$("ns")?.dataset.value||existing?.status||states[0],note:$("nn").value,x,y});if(!existing)fit()
 })}
function search(){showDialog("搜索项目",`<input id="query" placeholder="文件名、备注或节点文字"><div id="results" class="scroll"></div>`);const results=()=>{const q=$("query").value.trim().toLowerCase();const hits=[...data.files.filter(f=>visible(f)&&(f.name+" "+f.note).toLowerCase().includes(q)).map(f=>[f.name,filePath(f),"openf",f.id,fileIcon(f)]),...data.nodes.filter(n=>(n.title+" "+n.note).toLowerCase().includes(q)).map(n=>[n.title,"流程节点","openn",n.id,"network"])];$("results").innerHTML=hits.map(([label,sub,key,id,g])=>`<button class="item" data-${key}="${id}" title="${esc(sub)}">${icon(g)}<span class="truncate">${esc(label)}</span></button>`).join("")||'<p class="empty">没有匹配项</p>'};$("query").oninput=results;results()}
function statusGroup(value,id){
 return `<div class="field"><span>节点状态</span><div class="status-buttons" role="group" aria-label="节点状态" id="${id}" data-value="${esc(value)}">${states.map((v,i)=>`<button type="button" class="tone${i}" aria-pressed="${v===value}" data-act="setStatus" data-value="${v}">${v===value?icon("check"):""}${v}</button>`).join("")}</div></div>`
}
function applyAppearance(p){
 if(!p)return;
 const style=document.body.style;
 style.setProperty("--wallpaper",p.background?`url("background/${data.p}/${p.background}")`:"none");
 style.setProperty("--wall-alpha","1");
 style.setProperty("--brightness",p.brightness+"%");
 style.setProperty("--glass-blur",p.blur+"px");
 style.setProperty("--glass-alpha",p.glass+"%");
}
async function settings(tab="appearance"){
 const config=await api("config");
 const versions=await api("versions"),p=data.appearance;
 const slider=(k,label,min,max,unit)=>field(label,`<div class="row"><input type="range" id="${k}" min="${min}" max="${max}" value="${p[k]}"><output>${p[k]}${unit}</output></div>`);
 const panels={appearance:btn("theme",document.body.classList.contains("dark")?"sun":"moon","切换主题","outline")+`<h3>画布背景</h3><div class="row wrap">${btn("wallpaper","image","选择图片","outline")}${btn("clearWallpaper","rotate-ccw","默认背景","outline")}</div>`+slider("brightness","明度",30,160,"%")+slider("blur","毛玻璃模糊",0,40,"px")+slider("glass","面板不透明度",20,100,"%")+btn("saveAppearance","check","保存外观","primary"),versions:`<div class="section row between"><h3>项目版本</h3>${btn("backup","plus","保存版本","outline")}</div><div class="scroll">${versions.map(v=>`<div class="row"><span class="spacer">${esc(v.name)}<br><small>${new Date(v.created*1000).toLocaleString()}</small></span>${btn("rollback","rotate-ccw","回退","outline",`data-id="${v.id}"`)}</div>`).join("")||'<p class="empty">尚无备份</p>'}</div>`,canvas:field("目录导图",`<label><input type="checkbox" id="mapHidden" ${config.mapHidden?"checked":""}> 包含隐藏项</label>`),deepseek:field("API Key",`<input id="apiKey" type="password" autocomplete="off" placeholder="${config.configured?"已配置 · 输入新密钥可替换":"输入 DeepSeek API Key"}">`)+field("模型",`<select id="aiModel">${opts([["deepseek-v4-flash","DeepSeek V4 Flash"],["deepseek-v4-pro","DeepSeek V4 Pro"]],config.model)}</select>`)+`<div class="row">${btn("saveAI","check","保存","primary")}${btn("clearAI","trash-2","清除本地密钥","outline")}</div><p class="empty">使用助手时向 DeepSeek 发送需求、可见目录清单和流程节点。</p>`};
 if(tab==="chatgpt"){
  const link=await api("chatgptInfo");
  panels.chatgpt=`<h3>${esc(project().name)}</h3>${field("允许 MCP 客户端写入讨论节点",`<input type="checkbox" id="chatgptEnabled" ${link.endpoint?"checked":""}>`)}${link.endpoint?field("允许读取节点名称和层级",`<input type="checkbox" id="chatgptOutline" ${link.readOutline?"checked":""}>`)+field("允许读取流程图文字、创建、追加和整理画板",`<input type="checkbox" id="chatgptFlow" ${link.flow?"checked":""}>`)+field("Streamable HTTP 连接地址",`<input readonly id="mcpEndpoint" value="${esc(link.endpoint)}">`)+btn("copyMcp","files","复制地址","outline"):""}`;
 }
 const tabs=[["appearance","外观"],["canvas","画布"],["deepseek","DeepSeek"],["chatgpt","MCP"],["versions","项目版本"]];
 showDialog("设置",`<div class="settings-layout"><nav>${tabs.map(([id,name])=>btn("settingsTab","",name,id===tab?"active":"tab",`data-tab="${id}"`)).join("")}</nav><section>${panels[tab]}</section></div>`);
 if(tab==="canvas")$("mapHidden").onchange=()=>api("configure",{model:config.model,mapHidden:$("mapHidden").checked}).catch(e=>toast(e.message));
 if($("chatgptFlow"))$("chatgptFlow").onchange=async e=>{
  const box=e.target;box.disabled=true;
  try{await api("chatgptFlow",{enabled:box.checked})}
  catch(err){box.checked=!box.checked;toast(err.message)}finally{box.disabled=false}
 };
 if($("chatgptOutline"))$("chatgptOutline").onchange=async e=>{
  const box=e.target;box.disabled=true;
  try{await api("chatgptOutline",{enabled:box.checked})}
  catch(err){box.checked=!box.checked;toast(err.message)}finally{box.disabled=false}
 };
 if(tab==="chatgpt")$("chatgptEnabled").onchange=async e=>{
  const box=e.target;box.disabled=true;
  try{const link=await api("chatgptLink",{enabled:box.checked});data.chatgptEnabled=!!link.endpoint;await settings("chatgpt")}
  catch(err){box.checked=!box.checked;box.disabled=false;toast(err.message)}
 };
 if(tab!=="appearance")return;
 for(const k of ["brightness","blur","glass"])$(k).oninput=()=>{
  $(k).nextElementSibling.textContent=$(k).value+(k==="blur"?"px":"%");
  applyAppearance({...p,...Object.fromEntries(["brightness","blur","glass"].map(key=>[key,Number($(key).value)]))})
 };
}
$("modal").addEventListener("close",()=>{if(data)applyAppearance(data.appearance)});
async function exportDialog(){showDialog("导出项目",field("导出格式",`<select id="format">${opts([["zip","ZIP 压缩包"],["7z","7z 压缩包"],["folder","普通文件夹"]],"zip")}</select>`)+field("隐藏项范围",`<select id="mode">${opts([["visible","排除隐藏项"],["all","包含隐藏项"],["hidden","仅导出隐藏项"]],"visible")}</select>`)+`<div class="section" id="count"></div><div id="manifest" class="scroll"></div><small>随包附带 MD5 校验清单</small>`,async()=>{const dest=await api("export",{mode:$("mode").value,format:$("format").value,entries});if(!dest)return false;toast("已导出至 "+dest)},"选择位置并导出");
 async function update(){const mode=$("mode").value;const list=await api("manifest",{mode});if($("mode")?.value!==mode)return;entries=list;$("count").textContent=`导出清单 · ${entries.length} 项`;$("manifest").innerHTML=entries.map(i=>`<div class="manifest">${icon(i.dir?"folder":"file")}<span>${esc(i.path)}</span><span class="spacer"></span>${i.hidden?"<small>隐藏</small>":""}</div>`).join("")||'<p class="empty">无匹配项</p>'}
 $("mode").onchange=()=>update().catch(e=>toast(e.message));await update()
}
let proposal=null,assistantSession=0,attached=[],chatProject=null;
const dock=document.createElement("section");
dock.id="assistantDock";dock.hidden=true;$("workspace").append(dock);
function closeAssistant(){dock.hidden=true;$("orbBtn").setAttribute("aria-expanded","false")}
function chips(){
 $("docChips").innerHTML=attached.map(f=>btn("removeDoc","x",f.name,"attachment",`data-id="${esc(f.id)}"`)).join("")
}
async function loadChat(){
 const session=assistantSession,rows=await api("chatHistory");
 if(session!==assistantSession||!$("chatLog"))return;
 $("chatLog").innerHTML=rows.map(r=>`<article><small>你</small><p>${esc(r.prompt)}</p><small>${esc(JSON.parse(r.attachments).join(" · "))}</small><small>Sztuer</small><p>${esc(r.reply)}</p>${sourceList(r.sources)}</article>`).join("")||'<p class="empty">暂无对话记录</p>';
 $("chatLog").scrollTop=$("chatLog").scrollHeight
}
async function assistantPanel(){
 if(!dock.hidden){closeAssistant();return}
 if(chatProject!==data.p){
  chatProject=data.p;attached=[];proposal=null;assistantSession++;
  dock.innerHTML=`<div class="chat-glass"><div class="row between"><h3>对话记录</h3>${btn("closeAssistant","x","收起助手")}</div><div id="chatLog"></div><div id="agentResult" aria-live="polite"></div></div><div class="composer"><div id="docChips" class="row wrap"></div><textarea id="agentPrompt" aria-label="你的需求" placeholder="询问项目，或分析文档…" maxlength="4000"></textarea><div class="row">${btn("attachMenu","link-2","添加文档")}${btn("settingsTab","settings-2","助手设置","ib",'data-tab="deepseek"')}${btn("nodeFolders","folder-tree","按导图补建目录（优先处理选中节点）")}<span class="spacer"></span>${btn("askAgent","arrow-up-right","发送","ib send")}</div></div>`;
 }
 if(!$("searchScope"))$("docChips").insertAdjacentHTML("beforebegin",field("检索目录",'<select id="searchScope"></select>'));
 const scope=$("searchScope"),previous=scope.value;
 scope.innerHTML=opts([["","仅手动附件"],["root","整个项目"],...data.files.filter(f=>f.dir&&!f.hidden&&!f.inTrash).map(f=>[f.id,filePath(f)])],previous);
 dock.hidden=false;$("orbBtn").setAttribute("aria-expanded","true");$("agentPrompt").focus();await loadChat()
}
function addDocs(files){
 const items=new Map(attached.map(f=>[f.id,f]));
 for(const f of files)items.set(f.id,f);
 if(items.size>4){toast("每次最多附加四份文档");return}
 attached=[...items.values()];chips()
}
async function askAgent(){
 const session=assistantSession,target=$("agentResult"),send=dock.querySelector('[data-act="askAgent"]'),prompt=$("agentPrompt").value.trim();
 if(!prompt||send.disabled)return;
 const ids=attached.map(f=>f.id);
 proposal=null;send.disabled=true;
 target.innerHTML='<span class="thinking-dots" role="img" aria-label="思考中"><i></i><i></i><i></i></span>';
 try{
 await flow.flush();const result=await api("plan",{board:window.flowHost?.board.id,prompt,attachments:ids,scope:$("searchScope").value||null});
  if(session!==assistantSession)return;
  proposal=result;if($("agentPrompt").value.trim()===prompt)$("agentPrompt").value="";
  target.innerHTML=result.actions.length?`<div class="scroll">${result.actions.map(a=>`<div class="manifest">${esc(a.label)}</div>`).join("")}</div>${btn("applyAgent","check","应用方案","primary")}`:"";
  await loadChat()
 }catch(e){if(session===assistantSession)target.textContent=e.message}finally{send.disabled=false}
}
function sourceList(raw){
 return JSON.parse(raw||"[]").map(s=>{
  const f=file(s.id),page=s.page?" · 第 "+s.page+" 页":"",version=new Date(Number(s.version)/1e6).toLocaleString();
  const label="["+s.number+"] "+s.name+page+" · "+version;
  return `<details><summary>${esc(label)}</summary><blockquote>${esc(s.quote)}</blockquote>${f&&visible(f)?btn("sourceFile","link-2","查看原件","item",`data-id="${esc(s.id)}" data-page="${Number(s.page)||1}"`):""}</details>`
 }).join("")
}
function record(n,kind,args={}){return change("nodeRecord",{n,kind,...args})}
async function delivery(n){if(await api("branchDelivery",{n}))toast("分支已交付")}
function fileOptions(){return opts([["","无"],...data.files.filter(f=>!f.dir&&visible(f)).map(f=>[f.id,filePath(f)])],"")}
function nodeRecords(n){
 const checks=JSON.parse(n.checks||"[]"),decisions=JSON.parse(n.decisions||"[]");
 const checkRows=checks.map((c,i)=>btn("toggleCheck",c.done?"check":"circle",c.text,"item",`data-index="${i}" aria-pressed="${c.done}"`)).join("");
 const log=decisions.map(d=>`<article><small>${esc(d.date)}${d.version?" · 依据版本 "+esc(new Date(Number(d.version)/1e6).toLocaleString()):""}</small><p><strong>${esc(d.text)}</strong></p><p>${esc(d.reason)}</p>${file(d.file)&&visible(file(d.file))?btn("evidence","link-2",file(d.file).name,"item",`data-id="${d.file}"`):""}</article>`).join("");
 return `<div class="row between section">验收条件 ${checks.filter(c=>c.done).length}/${checks.length}${btn("addCheck","plus","添加验收条件")}</div>${checkRows}<div class="row between section">设计决策${btn("addDecision","plus","记录决策")}</div>${log}`;
}
function coverage(){
 const owners=new Map();
 for(const b of data.binds){if(!owners.has(b.f))owners.set(b.f,new Set());owners.get(b.f).add(b.n)}
 const result=new Map();
 for(const f of data.files.filter(f=>!f.dir&&!f.hidden&&!f.inTrash)){
  const ids=new Set();
  for(let item=f;item;item=file(item.parent))for(const id of owners.get(item.id)||[])ids.add(id);
  result.set(f.id,ids)
 }
 return result
}
function inbox(){
 const rows=[],normalize=s=>s.normalize("NFKC").trim().toLowerCase();
 for(const [id,owners] of coverage()){
  if(owners.size)continue;
  const f=file(id),stem=normalize(f.name.replace(/\.[^.]+$/,""));
  const matches=data.nodes.filter(n=>normalize(n.title).split(/[·•|]/).some(s=>s.trim()===stem||s.trim()===normalize(f.name)));
  rows.push(`<div class="field"><strong>${esc(filePath(f))}</strong><div class="row"><select aria-label="目标节点">${opts([["","选择节点"],...(matches.length?matches:data.nodes).map(n=>[n.id,n.title])],matches.length===1?matches[0].id:"")}</select>${btn("inboxBind","link-2","绑定","outline",`data-id="${id}"`)}</div></div>`)
 }
 showDialog("未关联文件",`<div class="scroll">${rows.join("")||"所有可见文件均已关联"}</div>`)
}
function impacts(){
 const rows=impactRows();
 showDialog("文件变更影响",`<div class="scroll">${rows.join("")||"暂无待复核节点"}</div>`)
}
function impactRows(){
 if(!data.nodes.some(n=>n.review_files))return [];
 const links=coverage(),current=new Map();
 for(const [fid,ids] of links){const f=file(fid);for(const id of ids){
  if(!current.has(id))current.set(id,{});current.get(id)[fid]=[f.name,f.modified??null,f.size]
 }}
 const rows=[];
 for(const n of data.nodes){
  if(!n.review_files)continue;
  const baseline=JSON.parse(n.review_files),now=current.get(n.id)||{};
  const changes=[...new Set([...Object.keys(baseline),...Object.keys(now)])].filter(id=>JSON.stringify(baseline[id])!==JSON.stringify(now[id]));
  if(changes.length)rows.push(`<div class="field"><strong>${esc(n.title)} · 待复核</strong><small>${changes.map(id=>esc((now[id]||baseline[id])[0])).join("、")}</small>${btn("reviewed","check","已复核","outline",`data-id="${n.id}"`)}</div>`)
 }
 return rows
}
function savedViews(){return api("canvasViews")}
function storeViews(views){return api("canvasViews",{views})}
async function viewsDialog(){showDialog("已存视角",(await savedViews()).map((v,i)=>`<div class="row">${btn("restoreView","workflow",v.name,"item",`data-index="${i}"`)}${btn("removeView","trash-2","删除视角","ib",`data-index="${i}"`)}</div>`).join("")||"暂无视角")}
async function action(a,el){
 const f=sel?.kind==="f"?file(sel.id):null,n=sel?.kind==="n"?node(sel.id):null;
 switch(a){
 case "convertMind":await mind.convert(n);break;
 case "countMind":await change("mind",{action:"convert",n:n.id,kind:"task",summary:!n.summary});break;
 case "detachMind":await change("mind",{action:"parent",n:n.id,parent:null});break;
 case "editRelation":mind.annotate(el.dataset.src,el.dataset.dst);break;
 case "removeMind":await change("mind",{action:el.dataset.type,src:el.dataset.src,dst:el.dataset.dst,remove:true});break;
 case "timeline":await openTimeline();break;
 case "sourceFile":{const f=file(el.dataset.id);openFile(f.id);const pdf=$("inspector").querySelector(".pdfpreview");if(pdf)pdf.src=media(f)+"#page="+Number(el.dataset.page);else await api("openFile",{f:f.id});break}
 case "saveView":promptName("保存当前视角","",async name=>{const views=(await savedViews()).filter(v=>v.name!==name);views.push({name,...viewState()});await storeViews(views);$("modal").close()});break;
 case "views":await viewsDialog();break;
 case "restoreView":{const v=(await savedViews())[Number(el.dataset.index)];if(v.focusId&&!focusId)previousView=viewState();restoreView(v);$("modal").close();break}
 case "removeView":await storeViews((await savedViews()).filter((_,i)=>i!==Number(el.dataset.index)));await viewsDialog();break;
 case "exitFocus":exitFocus();break;
 case "inbox":inbox();break;
 case "inboxBind":{const id=el.parentElement.querySelector("select").value;if(!id){toast("请选择节点");break}await change("bind",{n:id,f:el.dataset.id});inbox();break}
 case "impacts":await change("refresh");impacts();break;
 case "reviewed":await record(el.dataset.id,"review");impacts();break;
 case "toggleCheck":await record(n.id,"toggle",{index:Number(el.dataset.index)});break;
 case "addCheck":promptName("添加验收条件","",async text=>{await record(n.id,"check",{text});$("modal").close()});break;
 case "addDecision":showDialog("记录设计决策",field("决定",'<input id="decision" required>')+field("理由",'<textarea id="reason" required></textarea>')+field("依据文件",`<select id="evidence">${fileOptions()}</select>`),async()=>{await record(n.id,"decision",{text:$("decision").value,reason:$("reason").value,file:$("evidence").value||null});$("modal").close()});break;
 case "evidence":$("modal").close();openFile(el.dataset.id);break;
 case "settings":await settings();break;
 case "settingsTab":await settings(el.dataset.tab);break;
 case "saveAI":case "clearAI":{
  const cfg={model:$("aiModel").value};if(a==="clearAI"||$("apiKey").value.trim())cfg.key=a==="clearAI"?"":$("apiKey").value.trim();
  await api("configure",cfg);await settings("deepseek");toast("助手设置已保存");break
 }
 case "arrangeCanvas":if(data.nodes.length){
  const board=$("board"),aspect=Math.max(1,board.clientWidth-75)/Math.max(1,board.clientHeight-200);
  await change("arrangeCanvas",{aspect},"导图已整理");fit()
 }break;
 case "directoryMap":{
  const apply=async()=>{await change("directoryMap",{},"目录导图已生成");fit()}
  const changed=data.nodes.filter(n=>n.id.startsWith("dir-")&&(n.manual||n.reassigned))
  if(changed.length)showDialog("重新生成目录分支","将按目录重排这些手动移动的节点："+changed.map(n=>esc(n.title)).join("、"),apply,"重新生成")
  else await apply()
  break
 }
 case "foldNode":{
  const id=el.dataset.id;
  if(foldedNodes.has(id))foldedNodes.delete(id);else foldedNodes.add(id);
  localStorage.setItem("fold:"+data.p,JSON.stringify([...foldedNodes]));
  const shown=new Set(visibleGraph().map(n=>n.id));
  selectedNodes=new Set([...selectedNodes].filter(n=>shown.has(n)));
  if(sel?.kind==="n"&&!shown.has(sel.id))sel=null;
  draw();inspect();syncPanels();break
 }
 case "copyGraphPng":el.disabled=true;try{await api(a,{hidden});toast("导图已复制到剪贴板")}finally{el.disabled=false}break;
 case "graphPng":if(await api("graphPng",{hidden}))toast("导图已导出为 PNG");break;
 case "disconnect":await change("disconnect",{src:el.dataset.src,dst:el.dataset.dst});break;
 case "assistant":await assistantPanel();break;
 case "closeAssistant":closeAssistant();break;
 case "removeDoc":attached=attached.filter(f=>f.id!==el.dataset.id);chips();break;
 case "attachMenu":{
 const files=data.files.filter(f=>!f.inTrash&&!f.hidden&&!f.dir&&/\.(docx?|pdf)$/i.test(f.name));
 showDialog("添加文档",btn("pickDocs","folder-open","从电脑选择","outline")+`<div class="section">项目文档</div><div class="scroll">${files.map(f=>btn("attachDoc",fileIcon(f),filePath(f),"item",`data-id="${f.id}"`)).join("")||'<p class="empty">暂无 Word 或 PDF</p>'}</div>`);break
 }
 case "attachDoc":addDocs([file(el.dataset.id)]);$("modal").close();break;
 case "pickDocs":addDocs(await api("pickDocs"));$("modal").close();break;
 case "nodeFolders":{
  const nodes=selectedNodes.size?[...selectedNodes]:data.nodes.map(n=>n.id);
  if(!nodes.length){toast("画板上还没有节点");break}
  await change("nodeFolders",{nodes},"节点对应的目录已就绪");break
 }
 case "askAgent":await askAgent();break;
 case "applyAgent":if(proposal){el.disabled=true;try{await change("applyPlan",{proposal},"方案已应用");proposal=null;$("agentResult").textContent="方案已应用";if(data.flowResult)await flow.mount("open",{id:data.flowResult});else fit()}finally{el.disabled=false}}break;
 case "preset":$("agentPrompt").value=el.dataset.prompt;$("agentPrompt").focus();break;
 case "undo":if(data.undo?.length)await change("undo",{},"已撤销");break;
 case "backup":promptName("保存项目版本","",async name=>{await api("backup",{name});await settings("versions");return false});break;
 case "rollback":showDialog("恢复项目版本",`恢复「${esc(el.closest(".row").querySelector("span").firstChild.textContent)}」的文件和流程？本次恢复可撤销。`,async()=>{sel=null;await change("rollback",{id:Number(el.dataset.id)},"项目版本已恢复");fit()},"回退");break;
 case "wallpaper":case "clearWallpaper":await change("appearance",{pick:a==="wallpaper",clear:a==="clearWallpaper"});await settings();break;
 case "saveAppearance":await change("appearance",Object.fromEntries(["brightness","blur","glass"].map(k=>[k,Number($(k).value)])),"外观已保存");$("modal").close();break;
 case "setStatus":{
  const group=el.closest(".status-buttons"),value=el.dataset.value;
  if(group.id==="status"){if(n.status!==value)await change("node",{...n,status:value})}
  else group.outerHTML=statusGroup(value,"ns");
  break
 }
 case "sidebar":{
  const closed=document.body.classList.toggle("closed");
  syncPanels();
  (closed?$("treeOrb"):$("sidebar").querySelector('[data-act="sidebar"]')).focus({preventScroll:true});
  break
 }
 case "detailFold":{
  detailFolded=!detailFolded;
  syncPanels();
  (detailFolded?$("detailOrb"):$("inspector").querySelector('[data-act="detailFold"]')).focus({preventScroll:true});
  break
 }
 case "theme":document.body.classList.toggle("dark");await api("prefs",{dark:document.body.classList.contains("dark")});render();break;
 case "deleteProject":{
  const id=el.dataset.id,name=data.projects.find(p=>p.id===id)?.name;
  showDialog("删除项目",`将「${esc(name)}」移入项目回收站？`,async()=>{selectProject(await api("deleteProject",{id}));toast("项目已移入回收站")},"删除");break
 }
 case "removedProjects":{
  const rows=await api("removedProjects");
  showDialog("项目回收站",rows.map(p=>`<div class="row"><span class="spacer">${esc(p.name)}</span>${btn("restoreProject","rotate-ccw","恢复","outline",`data-id="${p.id}"`)}</div>`).join("")||'<p class="empty">项目回收站为空</p>');break
 }
 case "restoreProject":selectProject(await api("restoreProject",{id:el.dataset.id}));$("modal").close();toast("项目已恢复");break;
 case "projects":await projectGallery();break;
 case "copyMcp":await navigator.clipboard.writeText($("mcpEndpoint").value);toast("连接地址已复制");break;
 case "create":promptName("新建项目","",async name=>selectProject(await api("create",{name})));break;
 case "toggleLink":{const k=sel.id+"/"+el.dataset.id;if(unfoldedLinks.has(k))unfoldedLinks.delete(k);else unfoldedLinks.add(k);inspect();break}
 case "refresh":{
  if(el.disabled)break;el.disabled=true;
  try{const p=data.p,result=await api("refresh");if(data.p!==p)break;
   // Compare only after the scan, so actions completed during it are reflected in the view.
   if(JSON.stringify(data)!==JSON.stringify(result)){
    const scroll=$("sidebar").querySelector(".tree").scrollTop;
    data=result;if(sel?.kind==="f"&&(!file(sel.id)||!visible(file(sel.id))))sel=null;
    render();$("sidebar").querySelector(".tree").scrollTop=scroll
   }
   toast("文件已刷新")
  }finally{el.disabled=false}
  break
 }
 case "newFile":startFile();break;
 case "folder":promptName("新建文件夹","",async name=>{const pid=parent();if(pid)expanded.add(pid);await change("folder",{name,parent:pid})});break;
 case "importMenu":showDialog("导入到 "+(parent()?file(parent()).name:"项目根目录"),btn("import","file-plus-2","选择文件","item")+btn("importFolder","folder-open","选择整个文件夹","item"));break;
 case "import":case "importFolder":$("modal").close();if(parent())expanded.add(parent());await change(a,{parent:parent()});break;
 case "twist":toggleFolder(el.dataset.id);break;
 case "hidden":toggleHiddenView();break;
 case "search":search();break;
 case "recycle":showDialog("项目回收站",data.files.filter(f=>f.trash).map(f=>`<div class="row">${icon(fileIcon(f))}<span class="truncate">${esc(f.name)}</span><span class="spacer"></span>${btn("restore","rotate-ccw","恢复","outline",`data-id="${f.id}"`)}</div>`).join("")||'<p class="empty">回收站为空</p>');break;
 case "restore":await change("restore",{f:el.dataset.id},"已恢复");await action("recycle");break;
 case "newNode":await quickNode(null);break;
 case "editNode":editNode(n,null);break;
 case "child":await quickNode(n);break;
 case "deleteNode":showDialog("删除节点",`删除「${esc(n.title)}」？子分支将移到原父级。`,()=>change("deleteNode",{n:n.id}),"删除");break;
 case "dismiss":selectedNodes.clear();sel=null;render();break;
 case "pointer":case "hand":panMode=a==="hand";render();break;
 case "plus":scale(1.16);break;case "minus":scale(1/1.16);break;case "fit":fit();break;
 case "saveNote":await change("note",{f:f.id,note:$("note").value},"备注已保存");break;
 case "soft":case "system":await visibilityChange(a,f.id,"可见性已更新");break;
 case "rowVisibility":{
  const item=file(el.dataset.id);
  el.disabled=true;
  try {await visibilityChange("soft",item.id,item.soft?"已恢复显示":"已在项目中隐藏")}
  finally {el.disabled=false}
  break
 }
 case "trash":showDialog("移入回收站",`将「${esc(f.name)}」移入项目回收站？`,()=>change("trash",{f:f.id}),"移入回收站");break;
 case "rename":promptName("重命名",f.name,name=>change("move",{f:f.id,name,parent:f.parent}));break;
 case "moveMenu":showDialog("移动到",field("目标文件夹",`<select id="dest">${opts([["","项目根目录"],...data.files.filter(d=>d.dir&&visible(d)&&d.id!==f.id).map(d=>[d.id,filePath(d)])],f.parent)}</select>`),()=>change("move",{f:f.id,parent:$("dest").value||null}));break;
 case "bindMenu":{const list=data.files.filter(visible).filter(f=>!data.binds.some(b=>b.n===n.id&&b.f===f.id));if(!list.length){toast("没有可添加的文件或文件夹");return}showDialog("绑定项目文件",field("文件或文件夹",`<select id="binding">${opts(list.map(f=>[f.id,filePath(f)]))}</select>`),()=>change("bind",{n:n.id,f:$("binding").value}));break}
 case "pin":await change("pin",{n:n.id,f:el.dataset.id,enabled:el.getAttribute("aria-pressed")!=="true"});break;
 case "launchShortcut":await api("openFile",{f:el.dataset.id});break;
 case "unbind":await change("unbind",{n:n.id,f:el.dataset.id});break;
 case "export":await exportDialog();break;
 case "closeModal":$("modal").close();break;
 }}
document.addEventListener("submit",async e=>{e.preventDefault();if(!modalAction)return;const submit=e.submitter;submit.disabled=true;try{if(await modalAction()!==false)$("modal").close()}catch(err){toast(err.message)}finally{submit.disabled=false}});
document.addEventListener("click",async e=>{try{if(skipClick){skipClick=false;return}const el=e.target.closest("button,[data-file],[data-node],#minimap");if(!el)return;if(el.dataset.act)return await action(el.dataset.act,el);if(el.dataset.switch){$("modal").close();return selectProject(await api("state",{p:el.dataset.switch}))}if(el.dataset.openf||el.dataset.openn)$("modal").close();if(el.dataset.openf||el.dataset.file)return openFile(el.dataset.openf||el.dataset.file);if(el.dataset.openn||el.dataset.node)return openNode(el.dataset.openn||el.dataset.node,!!el.dataset.openn);if(el.id==="minimap")fit()}catch(err){toast(err.message)}});
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();search()}if(e.key==="Escape"&&!$("modal").open){cancelBoardDrag();selectedNodes.clear();sel=null;render()}if(e.key==="Enter"&&e.target.matches("[data-file],[data-node]"))e.target.click()});
$("board").addEventListener("wheel",e=>{e.preventDefault();const rect=$("board").getBoundingClientRect();scale(Math.exp(-e.deltaY*.0012),e.clientX-rect.left,e.clientY-rect.top)},{passive:false});
function paintSelection(){
 for(const el of $("board").querySelectorAll("[data-node]")){
  const chosen=selectedNodes.has(el.dataset.node);
  el.classList.toggle("chosen",chosen);
  el.setAttribute("aria-pressed",String(chosen))
 }
}
function positionGroup(d,dx,dy){
 for(const {item,el,x,y} of d.positions){
  item.x=x+dx;item.y=y+dy;
  if(el){el.style.left=item.x+"px";el.style.top=item.y+"px"}
 }
 $("board").querySelector(".wire").innerHTML=edges()
}
function cancelBoardDrag(){
 const d=drag;if(!d)return;
 drag=null;d.box?.remove();
 if(d.moved&&d.mode==="move")positionGroup(d,0,0);
 if(d.mode==="pan"){tx=d.tx;ty=d.ty;transform()}
 selectedNodes=d.previous;sel=d.inspected;render()
}
$("board").onpointerdown=e=>{
 if(drag||e.button>1||e.target.closest("button,input"))return;
 for(const el of $("board").querySelectorAll(".node"))el.style.translate=""
 const card=e.target.closest("[data-node]"),id=card?.dataset.node;
 const mode=panMode||e.button===1?"pan":card?"move":"marquee";
 drag={mode,id:e.pointerId,x:e.clientX,y:e.clientY,tx,ty,previous:new Set(selectedNodes),inspected:sel,moved:false,add:e.shiftKey};
 if(mode==="move"){
  const ids=selectedNodes.has(id)?new Set(selectedNodes):new Set([id])
  drag.roots=new Set(ids)
  if(ids.size===1){
   drag.root=id
   const children=new Map()
   for(const n of data.nodes){
    if(!children.has(n.parent))children.set(n.parent,[])
    children.get(n.parent).push(n.id)
   }
   for(const key of ids)for(const child of children.get(key)||[])ids.add(child)
  }
  const cards=new Map([...$("board").querySelectorAll("[data-node]")].map(el=>[el.dataset.node,el]))
  drag.candidates=[...cards.values()].filter(el=>!ids.has(el.dataset.node))
  drag.positions=data.nodes.filter(n=>ids.has(n.id)&&!n.locked).map(item=>({item,el:cards.get(item.id),x:item.x,y:item.y}))
  if(!drag.positions.length||node(id).locked)drag=null
 }
};
document.addEventListener("pointermove",e=>{
 const d=drag;if(!d||d.id!==e.pointerId||!(e.buttons&5))return;
 const dx=e.clientX-d.x,dy=e.clientY-d.y;
 if(!d.moved){
  if(Math.abs(dx)+Math.abs(dy)<4)return;
  d.moved=true;$("board").setPointerCapture(e.pointerId);
  if(d.mode==="marquee"){
   d.box=document.createElement("div");d.box.className="node-marquee";$("board").append(d.box);
   d.cards=[...$("board").querySelectorAll("[data-node]")].map(el=>({id:el.dataset.node,rect:el.getBoundingClientRect()}));
   sel=null;inspect();syncPanels()
  }else if(d.mode==="move"){
   selectedNodes=d.roots;
   if(!selectedNodes.has(sel?.id)){sel=null;inspect();syncPanels()}
   paintSelection()
  }
 }
 if(d.mode==="pan"){tx=d.tx+dx;ty=d.ty+dy;transform();return}
 if(d.mode==="move"){
  positionGroup(d,Math.round(dx/zoom),Math.round(dy/zoom))
  if(d.root){
   d.target?.classList.remove("mind-target")
   d.target=d.candidates.find(el=>{
    const r=el.getBoundingClientRect()
    return e.clientX>=r.left&&e.clientX<=r.right&&e.clientY>=r.top&&e.clientY<=r.bottom
   })
   d.target?.classList.add("mind-target")
  }
  return
 }
 const board=$("board").getBoundingClientRect(),left=Math.min(e.clientX,d.x),right=Math.max(e.clientX,d.x);
 const top=Math.min(e.clientY,d.y),bottom=Math.max(e.clientY,d.y);
 Object.assign(d.box.style,{left:(left-board.left)+"px",top:(top-board.top)+"px",width:(right-left)+"px",height:(bottom-top)+"px"});
 selectedNodes=new Set(d.add?d.previous:[]);
 for(const {id,rect} of d.cards){
  if(rect.left<=right&&rect.right>=left&&rect.top<=bottom&&rect.bottom>=top)selectedNodes.add(id)
 }
 paintSelection()
});
document.addEventListener("pointercancel",e=>{if(e.pointerId===drag?.id)cancelBoardDrag()});
window.addEventListener("blur",cancelBoardDrag);
let wireStart;
$("board").addEventListener("pointerdown",e=>{
 const port=e.target.closest("[data-port]");if(!port||e.button!==0)return;
 e.preventDefault();wireStart={id:port.closest("[data-node]").dataset.node,side:port.dataset.port,pointer:e.pointerId};
 port.setPointerCapture(e.pointerId);$("board").classList.add("wiring")
});
$("board").addEventListener("pointermove",e=>{
 if(!wireStart)return;
 const source=node(wireStart.id),rect=$("board").getBoundingClientRect(),x=source.x+(wireStart.side==="right"?211:0);
 document.querySelector(".wire").innerHTML=edges()+`<path stroke-dasharray="5 4" d="M${x},${source.y+65} L${(e.clientX-rect.left-tx)/zoom},${(e.clientY-rect.top-ty)/zoom}"/>`
});
function clearWire(){wireStart=null;$("board").classList.remove("wiring");const svg=document.querySelector(".wire");if(svg)svg.innerHTML=edges()}
$("board").addEventListener("pointercancel",clearWire);
$("board").addEventListener("pointerup",async e=>{
 if(!wireStart)return;const start=wireStart;clearWire();
 const end=document.elementFromPoint(e.clientX,e.clientY)?.closest("[data-port]");
 if(!end||end.dataset.port===start.side)return;
 const other=end.closest("[data-node]").dataset.node;
 try{await mind.connect(start.side==="right"?start.id:other,start.side==="right"?other:start.id)}catch(err){toast(err.message)}
});
document.addEventListener("pointerup",async e=>{
 const d=drag;if(!d||d.id!==e.pointerId)return;drag=null;
 if(!d.moved){
  if(d.mode==="marquee"&&!d.add){selectedNodes.clear();sel=null;render()}
  return
 }
 skipClick=true;setTimeout(()=>skipClick=false,0);
 if(d.mode==="marquee"){d.box.remove();render()}
 if(d.mode==="move"){
  const positions=d.positions.map(({item})=>({id:item.id,x:item.x,y:item.y}));
  try{
   if(d.target){
    const parent=d.target.dataset.node
    foldedNodes.delete(parent)
    await change("mind",{action:"parent",n:d.root,parent},"分支已移动")
   }else await change("mind",{action:"move",positions})
  }catch(err){positionGroup(d,0,0);render();toast(err.message)}
 }
});
function deleteSelection(){
 const ids=[...selectedNodes];if(!ids.length)return;
 return change("deleteNodes",{ids},ids.length===1?"节点已删除，可撤销":"已删除 "+ids.length+" 个节点，可撤销")
}
let draggedFile,nativeDrag=false,dragProject;
let pendingPath=null;
$("sidebar").addEventListener("pointerdown",e=>{
 const row=e.target.closest("[data-file]");if(!row||e.button!==0||!window.chrome?.webview)return;
 const id=row.dataset.file,p=data.p;
 pendingPath={id,p,path:api("dragPath",{f:id}).catch(()=>null)}
});
function finishFileDrag(){
 document.body.classList.remove("dragging");
 document.querySelectorAll(".dragover").forEach(el=>el.classList.remove("dragover"));
 draggedFile=null;nativeDrag=false;dragProject=null
}
document.addEventListener("dragstart",async e=>{
 const row=e.target.closest("[data-file]");if(!row)return;
 const id=row.dataset.file;draggedFile=id;dragProject=data.p;document.body.classList.add("dragging");
 if(window.chrome?.webview){
  e.preventDefault();nativeDrag=true;
  try{
   const path=await (pendingPath?.id===id&&pendingPath.p===dragProject?pendingPath.path:api("dragPath",{f:id}));
   if(path&&data.p===dragProject)window.chrome.webview.postMessage("dragFile:"+path);
   else{finishFileDrag();toast("文件路径已失效，请重新选择")}
  }catch(err){finishFileDrag();toast(err.message)}
 }else{e.dataTransfer.setData("text/plain",id);e.dataTransfer.effectAllowed="all"}
});
function destination(e){
 if($("modal").open)return null;
 return e.target.closest("[data-node],[data-root],#board,[data-file],[data-act='recycle'],.tree")
}
function importTarget(el){return el?.id==="board"||!!el?.dataset.node||el?.closest("#sidebar")&&!el.closest("[data-act='recycle']")}
document.addEventListener("dragover",e=>{
 const el=destination(e);if(!el)return;
 if(draggedFile){if(el.dataset.file&&!file(el.dataset.file).dir)return}
 else if(!importTarget(el)||!e.dataTransfer.types.includes("Files"))return;
 e.preventDefault();el.classList.add("dragover");
 e.dataTransfer.dropEffect=nativeDrag||!draggedFile?"copy":el.dataset.node?"link":"move"
});
document.addEventListener("dragleave",e=>destination(e)?.classList.remove("dragover"));
document.addEventListener("dragend",()=>{if(!nativeDrag)finishFileDrag()});
document.addEventListener("drop",async e=>{
 e.preventDefault();const el=destination(e),f=draggedFile;if(!el)return;
 el.classList.remove("dragover");
 try{
  if(!f){
   const paths=Array.from(e.dataTransfer.files);if(!importTarget(el)||!paths.length)return;
   const item=file(el.dataset.file),parent=item?(item.dir?item.id:item.parent):null;
   const board=$("board").getBoundingClientRect();
   const point=el.id==="board"?":"+Math.round((e.clientX-board.left-tx)/zoom)+":"+Math.round((e.clientY-board.top-ty)/zoom):"";
   window.chrome?.webview?.postMessageWithAdditionalObjects("dropPaths:"+data.p+":"+(parent||"")+":"+(el.dataset.node||"")+point,paths);
   return
  }
  if(data.p!==dragProject)return;
  if(el.id==="board"){
   const rect=el.getBoundingClientRect();
   await change("dropNode",{f,x:(e.clientX-rect.left-tx)/zoom,y:(e.clientY-rect.top-ty)/zoom},"已创建关联节点")
  }else if(el.dataset.act==="recycle")await change("trash",{f},"已移入回收站");
  else if(el.dataset.node)await change("bind",{f,n:el.dataset.node},"已关联到节点");
  else if(el.matches("[data-root],.tree")||file(el.dataset.file)?.dir){
   if(el.dataset.file)expanded.add(el.dataset.file);
   await change("move",{f,parent:el.dataset.file||null},"文件位置已更新")
  }
 }catch(err){toast(err.message)}
});
const menu=document.createElement("div");menu.className="context-menu";menu.setAttribute("role","menu");menu.hidden=true;
document.body.append(menu);
function closeMenu(){menu.hidden=true;menu.replaceChildren()}
document.addEventListener("pointerdown",e=>{if(!menu.contains(e.target))closeMenu()},true);
window.addEventListener("blur",closeMenu);
document.addEventListener("keydown",e=>{
 const input=e.target.closest("input,textarea,[contenteditable]");
 if(flow.active()&&e.key==="Delete"&&!e.target.closest("#sidebar"))return;
 if(e.key==="Delete"&&!input&&!e.target.closest("select,dialog,#assistantDock")&&!$("modal").open&&menu.hidden&&!drag&&sel?.kind==="f"){
  e.preventDefault();if(!e.repeat)change("trash",{f:sel.id},"已移入项目回收站").catch(err=>toast(err.message));return
 }
 if(e.key==="Delete"&&!input&&!e.target.closest("select,dialog,#assistantDock")&&!$("modal").open&&menu.hidden&&!drag&&selectedNodes.size){
  e.preventDefault();if(!e.repeat)deleteSelection().catch(err=>toast(err.message));return
 }
 if(e.target.id==="agentPrompt"&&e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();askAgent().catch(err=>toast(err.message));return}
 if(e.key==="Escape"&&!menu.hidden){e.stopImmediatePropagation();closeMenu();return}
 if(!input&&!$("modal").open&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="z"){
  e.preventDefault();if(!e.repeat)action("undo").catch(err=>toast(err.message))
 }
},true);
document.addEventListener("contextmenu",e=>{
 e.preventDefault();closeMenu();if(!data)return;
 const t=e.target, input=t.closest("textarea,input:not([type=range])"),row=t.closest("[data-file]"),card=t.closest("[data-node]"),detail=t.closest("#inspector");
 let items=[];
 const wire=t.closest("#board .wire [data-src]");
 if(wire){items=mind.menu(wire.dataset)}
 else if(input){items=[["全选",()=>input.select()],["撤销输入",()=>{input.focus();document.execCommand("undo")}]]}
 else if($("modal").open){
  const restore=t.closest(".row")?.querySelector('[data-act="restore"]');
  items=restore?[["恢复文件",()=>restore.click()]]:[["关闭窗口","closeModal"]]
 }else if(row||detail&&sel?.kind==="f"){
  const f=row?file(row.dataset.file):file(sel.id);if(row)openFile(f.id);
  items=[["重命名","rename"],["移动到…","moveMenu"],[f.soft?"取消软隐藏":"软件内隐藏","soft"],["移入回收站","trash"]];
  if(f.dir)items.unshift(["在资源管理器中打开",()=>api("openFile",{f:f.id})],["导入到此目录","importMenu"],["新建子目录","folder"])
 }else if(card||detail&&sel?.kind==="n"){
  if(card&&!selectedNodes.has(card.dataset.node))openNode(card.dataset.node);
  items=selectedNodes.size>1||!sel?[["删除所选节点（"+selectedNodes.size+"）",deleteSelection]]:[["编辑节点","editNode"],["添加后续节点","child"],["绑定文件","bindMenu"],["删除节点","deleteNode"]]
 }else if(t.closest('[data-act="recycle"]'))items=[["打开回收站","recycle"]];
 else if(t.closest("#sidebar"))items=[["新建文件","newFile"],["刷新文件","refresh"],["导入文件","importMenu"],["新建文件夹","folder"],["显示或收起隐藏项","hidden"],["切换项目","projects"]];
 else {const rect=$("board").getBoundingClientRect(),point={x:Math.round((e.clientX-rect.left-tx)/zoom),y:Math.round((e.clientY-rect.top-ty)/zoom)};
  items=[["新建节点",()=>quickNode(focusId?node(focusId):null,point)],["自动整理导图","arrangeCanvas"],["保存当前视角","saveView"],["已存视角","views"],["适应画布","fit"]]}
 if(card&&selectedNodes.size===1){const id=card.dataset.node,n=node(id);items.push(["专注此分支",()=>focusBranch(id)],[n.locked?"解除位置锁定":"锁定节点位置",()=>record(id,"lock")],[n.locked?"解锁整个分支":"锁定整个分支",()=>record(id,"lock",{branch:true})],["交付此分支",()=>delivery(id)])}
 if(!input&&!$("modal").open&&data.undo?.length)items.push(["撤销："+data.undo[0].name,"undo"]);
 ($("modal").open?$("modal"):document.body).append(menu);
 for(const [label,cmd] of items){const b=document.createElement("button");b.type="button";b.textContent=label;b.setAttribute("role","menuitem");b.onclick=async ev=>{ev.stopPropagation();closeMenu();try{if(typeof cmd==="function")await cmd();else await action(cmd,b)}catch(err){toast(err.message)}};menu.append(b)}
 menu.hidden=false;menu.style.left=Math.max(4,Math.min(e.clientX,innerWidth-menu.offsetWidth-4))+"px";menu.style.top=Math.max(4,Math.min(e.clientY,innerHeight-menu.offsetHeight-4))+"px";menu.firstChild?.focus()
});
window.chrome?.webview?.addEventListener("message",async e=>{
 if(e.data==="dragFinished"){finishFileDrag();return}
 if(e.data.startsWith("dragError:")){toast(e.data.slice(10));return}
 if(e.data.startsWith("dropPaths:")){
  const [address,...raw]=e.data.slice(10).split("|"),[p,parent,n,x,y]=address.split(":");
  if(data?.p!==p||!raw.length)return;
  const paths=raw.map(decodeURIComponent);
  const copy=async dest=>{if(dest)expanded.add(dest);await change("importDrop",{p,n,parent:dest||null,paths,x,y},"已复制到项目")};
  try{
   if(n&&!node(n))throw Error("目标节点已不存在");
   const dirs=n?directLinks(node(n)).filter(f=>f.dir):[];
   if(dirs.length>1)showDialog("选择关联文件夹",field("复制到",`<select id="dropFolder">${opts(dirs.map(f=>[f.id,filePath(f)]))}</select>`),()=>copy($("dropFolder").value),"复制");
   else await copy(dirs[0]?.id||parent)
  }
  catch(err){toast(err.message)}return
 }
 if(!data||$("modal").open||!["sidebar","projects","search"].includes(e.data))return;
 try {await action(e.data)} catch(error){toast(error.message)}
});
const orb=$("orbCanvas");
const animate=!matchMedia("(prefers-reduced-motion: reduce)").matches;
const mascot=window.LiveOrb?.createLiveOrb(orb,{variant:"custom",color:"#407752",eyeColor:"#f6fbeb",interactive:animate,blink:animate,onHasGl:ready=>orb.hidden=!ready});
if(!mascot)orb.hidden=true;
window.addEventListener("resize",()=>{if(data)fit()});
async function openTimeline(){
 const p=data.p;
 let events=await api("timeline");
 if(p!==data.p)return;
 showDialog("项目时间线",events.length?`<div class="row wrap"><button id="olderEvents">更早记录</button><button id="eventPrev">上一条</button><button id="eventPlay">播放</button><button id="eventNext">下一条</button></div><input type="range" id="eventSlider" aria-label="选择事件" style="width:100%"><article id="eventDetail" class="scroll"></article>`:"暂无活动记录");
 if(!events.length)return;
 const range=$("eventSlider"),play=$("eventPlay"),older=$("olderEvents");
 let cursor=events.length-1,timer=null;
 function paint(){
  const ev=events[events.length-1-cursor];
  range.min=0;range.max=events.length-1;range.value=cursor;
  $("eventPrev").disabled=cursor===0;$("eventNext").disabled=cursor===events.length-1;
  $("eventDetail").innerHTML=`<small>${esc(new Date(ev.created*1000).toLocaleString())} · ${cursor+1}/${events.length}</small><h3>${esc(ev.title)}</h3>${JSON.parse(ev.details).map(s=>`<p>${esc(s)}</p>`).join("")}`;
 }
 function stop(){clearInterval(timer);timer=null;play.textContent="播放"}
 range.oninput=()=>{stop();cursor=Number(range.value);paint()};
 $("eventPrev").onclick=()=>{stop();cursor--;paint()};
 $("eventNext").onclick=()=>{stop();cursor++;paint()};
 play.onclick=()=>{if(timer){stop();return}if(cursor===events.length-1)cursor=0;paint();play.textContent="暂停";timer=setInterval(()=>{if(!range.isConnected||!$("modal").open||cursor===events.length-1){stop();return}cursor++;paint()},1500)};
 older.disabled=events.length<100;
 older.onclick=async()=>{older.disabled=true;try{const more=await api("timeline",{before:events.at(-1).id});if(!range.isConnected)return;events.push(...more);cursor+=more.length;older.disabled=more.length<100;paint()}catch(err){older.disabled=false;toast(err.message)}};
 for(const button of [older,play,$("eventPrev"),$("eventNext")])button.type="button";
 paint()
}
let pollingFiles=false,pendingFileSync=false;
function busyFiles(){return document.hidden||drag||wireStart||$("modal").open||document.activeElement?.matches("input,textarea,[contenteditable=true]")}
setInterval(async()=>{
 if(!data||pollingFiles||busyFiles())return;
 pollingFiles=true;
 const current=data,p=data.p;
 try{
  const result=await api(pendingFileSync?"refresh":"watchFiles");
  if(!result||data.p!==p)return;
  if(busyFiles()||current!==data){pendingFileSync=true;return}
  pendingFileSync=false;
  if(JSON.stringify(result.files)===JSON.stringify(data.files))return;
  const scroll=$("sidebar").querySelector(".tree").scrollTop;
  data.files=result.files;data.binds=result.binds;data.shortcuts=result.shortcuts;
  if(sel?.kind==="f"&&(!file(sel.id)||!visible(file(sel.id))))sel=null;
  render();$("sidebar").querySelector(".tree").scrollTop=scroll
 }catch(err){/* The next poll retries transient sharing violations. */}finally{pollingFiles=false}
},1800);
let syncingChatGPT=false;
setInterval(async()=>{
 if(!data?.chatgptEnabled||syncingChatGPT||document.hidden||drag||$("modal").open||document.activeElement?.matches("input,textarea"))return;
 const current=data;syncingChatGPT=true;
 try{
  const info=await api("chatgptInfo");
  if(current!==data||info.revision===(data.chatgptRevision||0))return;
  const graph=await api("chatgptGraph",{graphOnly:true});
  if(current!==data)return;
  Object.assign(data,{layouts:graph.layouts,relations:graph.relations,progress:graph.progress,nodes:graph.nodes,binds:graph.binds,shortcuts:graph.shortcuts,edges:graph.edges,undo:graph.undo,chatgptRevision:graph.revision});
  draw();inspect();updateGraphChrome();if(flow.active())await flow.refresh();else fit();toast("MCP 讨论已写入画板")
 }catch(err){/* Retry when the local service is available. */}finally{syncingChatGPT=false}
},2500);
function mindInput(args,existing){
 if($("mindInput"))return
 const input=document.createElement("input"),board=$("board"),box=board.getBoundingClientRect()
 input.id="mindInput";input.maxLength=150;input.placeholder="写下想法…"
 input.setAttribute("aria-label","想法标题")
 input.value=existing?.title||""
 input.style.left=Math.max(8,Math.min(board.clientWidth-230,tx+args.x*zoom))+"px"
 input.style.top=Math.max(82,Math.min(board.clientHeight-116,ty+args.y*zoom+30))+"px"
 board.append(input);input.focus();input.select()
 let done=false
 async function finish(cancel){
  if(done)return
  done=true
  const title=input.value.trim()
  input.remove()
  if(cancel||!title||title===existing?.title)return
  try{
   if(existing)await change("nodeText",{n:existing.id,field:"title",value:title})
   else{
    if(args.parent)foldedNodes.delete(args.parent)
    const id=await change("mind",{action:"add",...args,title})
    if(id){
     const card=$("board").querySelector('[data-node="'+id+'"]')
     if(!card){focusId=null;openNode(id,true)}
     else{
      const n=node(id),w=board.clientWidth-330,h=board.clientHeight
      openNode(id,tx+n.x*zoom<5||tx+(n.x+211)*zoom>w||ty+n.y*zoom<70||ty+(n.y+180)*zoom>h-75)
     }
     $("board").querySelector(".node.chosen")?.focus({preventScroll:true})
    }
   }
  }catch(err){toast(err.message)}
 }
 input.onblur=()=>finish(false)
 input.onkeydown=e=>{
  e.stopPropagation()
  if(e.isComposing||e.keyCode===229)return
  if(["Enter","Escape"].includes(e.key)){e.preventDefault();finish(e.key==="Escape")}
 }
}
document.addEventListener("change",async e=>{
 if(e.target.id!=="mapDirection")return
 try{await change("mind",{action:"layout",direction:e.target.value});fit()}
 catch(err){toast(err.message);render()}
})
document.addEventListener("keydown",async e=>{
 if(!data||flow.active()||drag||e.isComposing||e.keyCode===229||$("modal").open||!menu.hidden||e.target.closest("input,textarea,select,[contenteditable],#assistantDock"))return
 const n=sel?.kind==="n"?node(sel.id):null
 const mod=e.ctrlKey||e.metaKey
 const key=e.key
 let run
 if(mod&&key.toLowerCase()==="y")run=()=>data.redo?.length?change("redo",{},"已重做"):toast("暂无可重做的导图操作")
 else if(!n||selectedNodes.size!==1)return
 else if(mod&&key.toLowerCase()==="d")run=async()=>openNode(await change("mind",{action:"copy",n:n.id}),true)
 else if(mod||e.altKey)return
 else if(key==="Tab")run=()=>e.shiftKey?(n.parent&&change("mind",{action:"parent",n:n.id,parent:node(n.parent).parent})):quickNode(n)
 else if(key==="Enter")run=()=>quickNode(node(n.parent),null,n.id)
 else if(key==="F2")run=()=>mindInput(n,n)
 else if(key===" ")run=()=>action("foldNode",{dataset:{id:n.id}})
 else if(key.startsWith("Arrow"))run=()=>{
  const axis=key==="ArrowUp"||key==="ArrowDown"?"y":"x",other=axis==="x"?"y":"x"
  const sign=key==="ArrowUp"||key==="ArrowLeft"?-1:1
  const score=c=>Math.abs(c[axis]-n[axis])+2*Math.abs(c[other]-n[other])
  const next=visibleGraph().filter(c=>(c[axis]-n[axis])*sign>0).sort((a,b)=>score(a)-score(b))[0]
  if(next)openNode(next.id,true)
 }
 if(run){
  e.preventDefault();e.stopImmediatePropagation()
  try{await run()}catch(err){toast(err.message)}
 }
},true)
const flow=createFlow({$,esc,icon,api,toast,field,opts,showDialog,promptName,data:()=>data,change,node,file,openNode,openFile,media,image:isImage,
 dragged:()=>dragProject===data.p?draggedFile:null,remove:()=>action("deleteNode"),
 clear:()=>{selectedNodes.clear();sel=null;paintSelection();inspect();syncPanels()},
 reload:async()=>{data=await api("state");render()}
});
(async()=>{const s=await api("init");document.body.classList.toggle("dark",!!s.dark);if(innerWidth<680)document.body.classList.add("closed");selectProject(s)})().catch(e=>toast(e.message));
})();
