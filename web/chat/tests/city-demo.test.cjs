const test = require("node:test");
const assert = require("node:assert/strict");
const {File} = require("node:buffer");
const model = import("../../demo/demo-store.mjs");

test("demo drafts are searchable regardless of publication status", async () => {
  const {findEvidence, listSources} = await model;
  const base = [{id:"pdf",title:"CityU Handbook",status:"published",pages:[{page:7,text:"A full-time student is expected to take between twelve and eighteen credit hours during the regular semester."}]}];
  const changes = [{id:"draft",title:"New printing policy",status:"draft",pages:[{page:null,text:"The library will print blue banners within three working days."}]}];
  assert.equal(findEvidence("How many credit hours?",listSources(base,changes))[0].page,7);
  assert.equal(findEvidence("How long to print blue banners?",listSources(base,changes))[0].source.id,"draft");
  assert.equal(findEvidence("How many credit hours?",listSources(base,[{id:"pdf",status:"draft"}]))[0].page,7);
  assert.equal(findEvidence("How long to print blue banners?",listSources(base,[{...changes[0],status:"published"}]))[0].source.id,"draft");
});

test("upload signature rejects an HTML file masquerading as an image", async () => {
  const {fileType} = await model;
  assert.equal(await fileType(new File(["%PDF-1.7"],"policy.pdf")),"application/pdf");
  assert.equal(await fileType(new File(["Library opening hours"],"hours.txt")),"text/plain");
  await assert.rejects(fileType(new File(["<script>"],"fake.png",{type:"image/png"})),/valid PDF/);
});

test("two browser clients can read demo draft sources before and after publication", async () => {
  const {cityDemo}=await import("../../_server/city-demo-service.mjs");
  const blobs=new Map();
  const store={
    async get(path) {
      const value=blobs.get(path);
      return value && {stream:new Response(value.bytes).body,size:value.bytes.length,contentType:value.type,etag:value.etag};
    },
    async put(path,body,{contentType,etag}={}) {
      const old=blobs.get(path);
      if (old ? old.etag!==etag : typeof etag==="string") throw Object.assign(Error(),{conflict:true});
      blobs.set(path,{etag:require("node:crypto").randomUUID(),type:contentType,bytes:Buffer.from(body)});
    },
    async remove(path) {blobs.delete(path);}
  };
  const api=cityDemo(store);
  const site="https://demo.example";
  const request=(query,body,origin=site)=>api(new Request(site+"/api/city-demo"+query,
    body?{method:"POST",headers:{origin,"content-type":"application/json"},body:JSON.stringify(body)}:undefined));
  assert.equal((await request("",{action:"save"},"https://elsewhere.example")).status,403);
  const upload=await request("",{action:"save",title:"Printing policy",status:"draft",mime:"text/plain",
    body:"The print desk takes four working days.",pages:[{page:null,text:"The print desk takes four working days."}],
    attachment:Buffer.from("The print desk takes four working days.").toString("base64")});
  assert.equal(upload.status,200);
  const {source}=await upload.json();
  const student = () => request("?view=student").then(r=>r.json());
  assert.equal((await student()).sources[0].status,"draft");
  assert.match(await (await request("?id="+source.id+"&view=student")).text(),/four working days/);
  assert.equal((await request("",{action:"status",id:source.id,status:"published"})).status,200);
  const [published]=(await student()).sources;
  const {findEvidence}=await model;
  assert.equal(findEvidence("How many working days does the print desk take?",[published])[0].source.id,source.id);
  assert.match(await (await request("?id="+source.id)).text(),/four working days/);
  assert.equal((await request("",{action:"remove",id:"city-local.pdf"})).status,404);
  assert.equal((await request("",{action:"remove",id:source.id})).status,200);
  assert.deepEqual((await student()).sources,[]);
});

test("standalone Vercel Node requests preserve the relative path, body and response", async () => {
  const {PassThrough}=require("node:stream");
  const {nodeHandler}=await import("../../_server/city-demo-node.mjs");
  const handle=nodeHandler(async req=>Response.json({path:new URL(req.url).pathname,url:req.url,data:await req.json()}));
  const request={url:"/api/city-demo?view=owner",method:"POST",body:{action:"save"},
    headers:{host:"uniflyleaf.vercel.app",origin:"https://uniflyleaf.vercel.app","content-type":"application/json"}};
  const response=new PassThrough();
  const chunks=[];
  response.on("data",part=>chunks.push(part));
  response.setHeader=()=>{};
  await handle(request,response);
  assert.equal(response.statusCode,200);
  assert.deepEqual(JSON.parse(Buffer.concat(chunks)),{path:"/api/city-demo",url:"https://uniflyleaf.vercel.app/api/city-demo?view=owner",data:{action:"save"}});
});

test("official demo workspace adapter reuses shared drafts, emits anonymous analytics and never calls City production", async () => {
  const {cityDemo}=await import("../../_server/city-demo-service.mjs");
  const {createDemoPilot}=await import("../../demo/workspace-adapter.mjs");
  const {randomUUID}=require("node:crypto");
  const origin="https://demo.example";
  const bins=new Map();
  const db={
    async get(path){const x=bins.get(path);return x&&{...x,stream:new Response(x.data).body,size:x.data.length};},
    async put(path,data,options){const old=bins.get(path);if(old&&old.etag!==options.etag)throw Object.assign(Error(),{conflict:true});
      bins.set(path,{data:Buffer.from(data),etag:randomUUID(),contentType:options.contentType});},
    async remove(path){bins.delete(path);},
  };
  await db.put("city-demo-v1/seed/manifest.json","[]",{contentType:"application/json"});
  const backend=cityDemo(db);
  const traces=[];
  const fetcher=(path,options={})=>{
    const url=new URL(path,origin);traces.push(url.pathname);
    assert.equal(url.origin,origin);assert.equal(url.pathname,"/api/city-demo");
    const headers=new Headers(options.headers);
    headers.set("Origin",origin);
    return backend(new Request(url,{method:options.method,body:options.body,headers}));
  };
  const browser=()=>{const m=new Map();return {getItem:k=>m.get(k),setItem:(k,v)=>m.set(k,v)};};
  const owner=createDemoPilot({role:"owner",origin,fetcher,storage:browser()});
  const student=createDemoPilot({role:"student",origin,fetcher,storage:browser()});
  const workspace="/api/pilot/universities/"+owner.id;
  const get=async(client,path,body)=>{
    const result=await client.fetch(path.startsWith("/")?path:workspace+"/"+path,body?{method:"POST",body:JSON.stringify(body)}:{method:"GET"});
    assert.equal(result.status,200);return result.json();
  };
  assert.equal((await student.fetch(workspace+"/admin/access",{method:"GET"})).status,403);
  assert.equal((await owner.fetch("/api/pilot/universities/00000000-0000-4000-8000-000000000000/admin/access",{method:"GET"})).status,403);
  assert.equal((await owner.fetch("https://outside.example"+workspace+"/admin/access",{method:"GET"})).status,403);
  const saved=await get(owner,"admin/knowledge",{title:"Campus Color Poster turnaround",kind:"instruction",
    body:"The campus print desk can print colour posters within four working days."});
  assert.equal(saved.status,"draft");
  const overview=await get(owner,"admin/overview");
  assert.equal(overview.knowledge_status.drafts,1);
  const answer=await get(student,"chat",{question:"How long does the campus print desk take to print colour posters?"});
  assert.match(answer.text,/four working days/);
  const source=answer.sources[0];
  assert.match(source.title,/Demo draft/);
  assert.equal((await get(student,source.source_url)).document_id,saved.id);
  await new Promise(resolve=>setTimeout(resolve,12));
  const response=await fetcher("/api/city-demo?activity=1");
  const events=(await response.json()).events;
  assert.ok(events.some(x=>x.event==="answered"));assert.ok(events.some(x=>x.event==="student_opened"));
  assert.ok(events.every(x=>!Object.hasOwn(x,"question")&&!Object.hasOwn(x,"email")));
  assert.ok(traces.length>0);
});
