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

test("live demo retrieves unrelated topics and follow-ups, rejects fabricated references, and keeps contact lookup local", async () => {
  const {answerDemoQuestion}=await import("../../_server/city-demo-answer.mjs");
  const pdf={id:"city-international.pdf",title:"International Student Handbook",status:"published",mime:"application/pdf",pages:[
    {page:18,text:"Submit your student pass renewal application to the Visa Unit at least 3 months before your student pass expires."},
    {page:20,text:"You must bring your student ID card to enter the examination hall. Students arriving within 30 minutes of the start may enter. However, no additional time will be given to these students."},
    {page:40,text:"All applicants must complete the Scholarship Application Form."},
    {page:41,text:"Scholarship by Country only covers tuition. The registration fee is excluded."},
  ]};
  const photo={id:"foit-heads-of-programme.jpeg",title:"Heads of Programme",status:"published",mime:"image/jpeg",
    pages:[{page:null,text:"The poster lists heads of programme for FOIT."}]};
  const source={id:"new-draft",title:"Campus ceramics kiln access",status:"draft",mime:"application/pdf",pages:[
    {page:3,text:"The ceramics kiln may only be used after booking a two-hour supervision slot. Ask the studio coordinator to book a slot."},
  ]};
  const sources=[pdf,photo,source];
  const directory=[{name:"Example Izzad",programme:"Example Engineering",email:"example.izzad@city.edu.my",phone:"012-1234567"}];
  const contact=await answerDemoQuestion({question:"can you give me the HOP number his name is Izaad",directory,sources,
    provider:()=>assert.fail("No contact lookup should be sent to Groq")});
  assert.equal(contact.mode,"local");
  assert.equal(contact.refs[0].id,photo.id);
  assert.match(contact.text,/012-1234567/);
  const fallback=await answerDemoQuestion({question:"When can I renew visa",sources});
  assert.equal(fallback.refs[0].page,18);
  assert.match(fallback.text,/3 months/);
  const switched=await answerDemoQuestion({question:"What can I do to jin the exam?",history:["When can I renew visa?"],sources});
  assert.equal(switched.refs[0].page,20,"A short but explicit topic change must not carry the visa constraint.");
  assert.doesNotMatch(switched.text,/visa/i);
  const compound=await answerDemoQuestion({question:"When can I renew my visa? And what must I bring to enter the exam?",sources,
    provider:async ({sources:evidence})=>{
      const visa=evidence.find(x=>x.page===18);
      const exam=evidence.find(x=>x.page===20&&x.excerpt.includes("ID card"));
      assert.ok(visa && exam,"The model needs evidence for both unrelated parts.");
      return {status:"answered",text:"Apply three months before expiry and bring your student ID to the exam.",citations:[
        {index:visa.index,quote:"at least three months before your student pass expires"},
        {index:exam.index,quote:"bring your student ID card to enter the examination hall"},
      ]};
    }});
  assert.equal(compound.mode,"live");
  assert.deepEqual(compound.refs.map(x=>x.page),[18,20]);
  const follow=await answerDemoQuestion({question:"What do I have to book for it?",history:["Can I use the ceramics kiln?"],sources,
    provider:async ({recent_questions,sources:evidence})=>{
      assert.match(recent_questions[0],/ceramics kiln/);
      const selected=evidence.find(x=>x.page===3&&x.excerpt.includes("supervision slot"));
      assert.ok(selected);
      return {status:"answered",text:"Book a supervised two-hour slot.",citations:[{index:selected.index,quote:"after booking a two-hour supervision slot"}]};
    }});
  assert.equal(follow.mode,"live");
  assert.equal(follow.refs[0].id,"new-draft");
  const fake=await answerDemoQuestion({question:"When can I renew visa",sources,
    provider:async ()=>({status:"answered",text:"Next Tuesday",citations:[{index:1,quote:"any made up source that is not in the PDF"}]})});
  assert.equal(fake.mode,"search");
  assert.equal(fake.availability,"invalid_reply");
  assert.doesNotMatch(fake.text,/Next Tuesday/);
  const missing=await answerDemoQuestion({question:"When can the final exam start?",sources});
  assert.equal(missing.status,"insufficient_evidence");
  assert.match(missing.text,/Which semester/);
  assert.equal(missing.refs.length,0);
});

test("configured public AI enforces its global burst limit and resets at Malaysia midnight", async () => {
  const {cityDemo}=await import("../../_server/city-demo-service.mjs");
  const {randomUUID}=require("node:crypto");
  let time=Date.parse("2026-12-07T15:59:40Z");
  let calls=0;
  const values=new Map();
  const service=cityDemo({
    get:async path=>{const value=values.get(path);return value&&{etag:value.etag,stream:new Response(value.body).body};},
    put:async(path,body)=>values.set(path,{etag:randomUUID(),body}),
  },{
    now:()=>time,loadSeeds:async()=>[],
    provider:async packet=>{
      calls++;
      assert.doesNotMatch(JSON.stringify(packet),/someone@city\.edu\.my|012-1234567/);
      return {status:"insufficient_evidence",text:"Which campus is this for?",citations:[]};
    },
  });
  const origin="https://demo.example";
  const ask=visitor=>service(new Request(origin+"/api/city-demo",{method:"POST",headers:{origin,"content-type":"application/json"},
    body:JSON.stringify({action:"ask",question:"Where is the aid office? my email is someone@city.edu.my and 012-1234567",visitor})})).then(r=>r.json());
  assert.equal((await (await service(new Request(origin+"/api/city-demo?ai=1"))).json()).provider_mode,"live");
  const visitor=randomUUID();
  for(let i=0;i<5;i++)assert.equal((await ask(visitor)).mode,"live");
  assert.equal((await ask(randomUUID())).availability,"daily_limit");
  assert.equal(calls,5);
  time+=31_000;
  assert.equal((await ask(visitor)).mode,"live");
  assert.equal(calls,6);
});

test("owner analytics uses dates the production chart accepts, with Malaysia date filters and buckets", async () => {
  const {demoAnalytics}=await import("../../demo/workspace-data.mjs");
  const events=[{id:"a",visitor:"aaaaaaaa",event:"answered",at:Date.parse("2026-12-07T16:30Z")},
    {id:"b",visitor:"bbbbbbbb",event:"insufficient_evidence",at:Date.parse("2026-12-07T14:30Z")}];
  const now=Date.parse("2026-12-08T04:00Z");
  const result=demoAnalytics(events,new URLSearchParams("from=2026-12-07&to=2026-12-08&bucket=week"),now);
  assert.deepEqual(result.records.map(x=>x.date),["2026-12-08","2026-12-07"]);
  assert.deepEqual(result.activity,[{date:"2026-12-07",received:2,answered:1}]);
  assert.deepEqual(demoAnalytics(events,new URLSearchParams("status=knowledge_gap&q=insufficient"),now).records.map(x=>x.id),["b"]);
});

test("follow-ups lift the previous citation without forcing it onto a new topic", async () => {
  const {retrieveDemoEvidence}=await import("../../_server/city-demo-answer.mjs");
  const sources=[
    {id:"city-international.pdf",title:"International Student Handbook",status:"published",mime:"application/pdf",pages:[
      {page:20,text:"Contact the chief invigilator if you need help to enter the examination hall. Bring an official photo ID to the exam."},
      {page:34,text:"Contact the registrar to submit a leave application before the semester starts."},
    ]},
    {id:"local-procedure",title:"Campus banners",status:"draft",pages:[{page:null,text:
      "The campus print desk prepares blue banners in four working days. To place an order, contact the print desk at the North Library information counter."}]},
  ];
  const context={previous:"How long does the campus print desk take to print blue banners?",priorRefs:[{id:"local-procedure",page:null}]};
  const follow=retrieveDemoEvidence("Who should I contact for that?",sources,context);
  assert.equal(follow[0].source.id,"local-procedure");
  assert.match(follow[0].quote,/North Library/);
  assert.equal(follow[0].previousEvidence,true);
  const unrelated=retrieveDemoEvidence("What can I do to enter the exam?",sources,context);
  assert.equal(unrelated[0].page,20);
  assert.equal(Boolean(unrelated[0].previousEvidence),false);
});

test("demo uses the original sign-in shell and waves, with both roles inside one card", () => {
  const {JSDOM}=require("jsdom");
  const {readFileSync}=require("node:fs");
  const get=path=>new JSDOM(readFileSync(require("node:path").resolve(__dirname,path),"utf8")).window.document;
  const login=get("../../auth/sign-in/index.html"), demo=get("../../demo/index.html");
  assert.equal(demo.querySelectorAll("main.shell").length,1);
  const shell=demo.querySelector("main.shell");
  assert.ok(shell.querySelector(".left #form-area"));
  assert.equal(shell.querySelector(".visual .waves").outerHTML,login.querySelector(".visual .waves").outerHTML);
  assert.ok(demo.querySelector('link[href="/auth/auth.css"]'));
  assert.ok(demo.querySelector('script[src="/auth/motion.js"]'));
  assert.equal(demo.querySelector('script[src$="/account.js"]'),null);
  for(const role of ["owner","student"]){
    assert.ok(shell.querySelector('label[for="role-'+role+'"]'));
    assert.equal(shell.querySelector('[data-enter="'+role+'"]').getAttribute("href"),"/demo/"+role+"/");
  }
  assert.equal(shell.querySelector(".demo-home").getAttribute("href"),"/landing/");
});
