import {build} from "esbuild"
import {cpSync,readFileSync,writeFileSync,readdirSync,existsSync} from "node:fs"
const outdir="../ui/editor"
await build({entryPoints:["main.jsx"],outdir,plugins:[{name:"offline-fonts",setup(b){
 b.onLoad({filter:/\.js$/},args=>{
  if(!args.path.includes("@excalidraw"))return
  const code=readFileSync(args.path,"utf8")
  if(!code.includes("ASSETS_FALLBACK_URL"))return
  return {contents:code.replace(/return r\.push\(new URL\(n,jn\.ASSETS_FALLBACK_URL\)\),r/,"return r")}
 })
}}],conditions:["production"],bundle:true,format:"esm",splitting:true,minify:true,target:"chrome116",define:{"process.env.NODE_ENV":'"production"',"import.meta.env":'{}'},loader:{".woff2":"file",".svg":"dataurl"},legalComments:"external"})
cpSync("node_modules/@excalidraw/excalidraw/dist/prod/fonts",outdir+"/fonts",{recursive:true})
await build({entryPoints:["ink.js"],outdir,bundle:true,format:"iife",minify:true,target:"chrome116",legalComments:"external"})
const licenses=[]
for(const name of Object.keys(JSON.parse(readFileSync("package-lock.json")).packages)){
 if(!name||!existsSync(name))continue
 for(const file of readdirSync(name).filter(x=>/^(LICENSE|LICENCE|NOTICE)(\.txt|\.md)?$/i.test(x))){
  licenses.push(name+"\n"+readFileSync(name+"/"+file,"utf8"))
 }
}
writeFileSync(outdir+"/licenses.txt",licenses.join("\n\n"))
