import {MAX_BYTES} from "./demo-store.mjs";
import {CAMPUS,NOW,visitorName,initialState,usage,json,error,knowledgePermissions,
  demoDashboard,demoAnalytics,demoAudit,demoManagement} from "./workspace-data.mjs";

const id="49c1c055-d59d-420b-a7f0-ef91ea337801";
const root="/api/pilot/universities/"+id;
const store="/api/city-demo";
const historyKey="uniflyleaf.city-demo.workspace.v2";
const visitorKey="uniflyleaf.city-demo.visitor";
const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const docMime=new Set(["application/pdf","image/png","image/jpeg","text/plain"]);
const defaultLogo="/demo/city-logo.png";
const flatten=pages=>pages?.map(x=>x.text).join("\n\n")||"";
const kindOf=s=>s.mime==="application/pdf"?"pdf":s.mime?.startsWith("image/")?"image":"instruction";

function fileFrom(upload) {
  if (!docMime.has(upload?.mime)||typeof upload?.original!=="string") throw Error("Choose a PDF, PNG, JPEG or text file.");
  if(upload.original.length>Math.ceil(MAX_BYTES/3)*4)throw Error("The demo accepts source files up to 2 MB.");
  const bytes=Uint8Array.from(atob(upload.original),c=>c.charCodeAt(0));
  if (!bytes.length||bytes.length>MAX_BYTES) throw Error("The demo accepts source files up to 2 MB.");
  return new Blob([bytes],{type:upload.mime});
}
async function base64(blob) {
  const bytes=new Uint8Array(await blob.arrayBuffer());
  let text="";
  for(let offset=0;offset<bytes.length;offset+=8192) text+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
  return btoa(text);
}
async function readPdf(blob) {
  const pdf=await import("/demo/vendor/pdf.mjs");
  pdf.GlobalWorkerOptions.workerSrc="/demo/vendor/pdf.worker.mjs";
  const task=pdf.getDocument({data:new Uint8Array(await blob.arrayBuffer()),isEvalSupported:false,enableXfa:false});
  try {
    const document=await task.promise;
    if(document.numPages>100)throw Error("Choose a PDF of at most 100 pages.");
    const pages=[];
    for(let page=1;page<=document.numPages;page++) {
      const data=await (await document.getPage(page)).getTextContent();
      pages.push({page,text:data.items.map(x=>x.str||"").join(" ").slice(0,9000)});
    }
    return pages;
  }finally{await task.destroy().catch(()=>{});}
}

export function createDemoPilot({role,fetcher=fetch,storage=sessionStorage,origin=location.origin,
  readPDF=readPdf, newID=()=>crypto.randomUUID()}={}) {
  if (role!=="owner"&&role!=="student") throw Error("A demo role is required.");
  const state=initialState();
  try {
    const prior=JSON.parse(storage.getItem(historyKey)||"null");
    if(prior&&typeof prior==="object") Object.assign(state,prior);
  } catch {}
  function write() {try{storage.setItem(historyKey,JSON.stringify(state));}catch{}}
  let visitor;
  try {visitor=storage.getItem(visitorKey);}catch{}
  if(!visitor||!uuid.test(visitor)){visitor=newID();try{storage.setItem(visitorKey,visitor);}catch{}}
  const hostname=new URL(origin).hostname;
  const local=["localhost","127.0.0.1","[::1]"].includes(hostname);
  const remote=(path,options)=>fetcher(new URL(path,origin),{cache:"no-store",credentials:"omit",redirect:"error",...options});
  const requestJSON=async(path,options)=>{
    const response=await remote(path,options);
    const data=await response.json().catch(()=>null);
    if(!response.ok || !data)throw Error(typeof data?.error==="string"?data.error:"The demo library is temporarily unavailable.");
    return data;
  };
  const post=body=>requestJSON(store,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),keepalive:body.action==="activity"});
  const event=name=>void post({action:"activity",event:name,visitor}).catch(()=>{});
  event(role==="owner"?"owner_opened":"student_opened");

  let seed;
  const seeds=()=>seed ||= requestJSON(local?"/demo-data/manifest.json":store+"?seed=manifest").catch(err=>{seed=undefined;throw err;});
  async function library(){
    const [a,b]=await Promise.all([seeds(),requestJSON(store+"?view="+role)]);
    return [...a.map(x=>({...x,seed:true})),...b.sources];
  }
  let eventsCache=null, eventsUntil=0;
  async function events(){
    if(eventsCache&&Date.now()<eventsUntil)return eventsCache;
    const result=await requestJSON(store+"?activity=1");
    eventsUntil=Date.now()+2500;
    return eventsCache=result.events;
  }
  async function original(source){
    if(!source?.original)return error("This source has no original attachment.",404);
    const address=new URL(source.original,origin);
    const own=address.pathname===store;
    const localSource=local&&/^\/demo-data\/originals\/[a-z0-9.-]+$/.test(address.pathname);
    if(address.origin!==origin || !(own||localSource))return error("The source is outside this demo.",403);
    return remote(address.pathname+address.search);
  }
  const date=x=>x.updatedAt?new Date(x.updatedAt).toISOString():"2026-11-27T00:00:00Z";
  function row(source,{version=false}={}){
    const registered=source.seed || source.status==="published" || source.status==="withdrawn";
    return {id:source.id,source_id:source.id,title:source.title,kind:kindOf(source),status:source.status,
      ...(registered || version?{version:1,managed:true,active:source.status==="published"}:{}),
      created_at:date(source),updated_at:date(source),author_recorded:false,
      extraction:source.mime?.startsWith("image/")&&!source.pages?.some(x=>x.text)?"ocr_pending":"extracted"};
  }
  function detail(source,asVersion=false){
    const pages=source.pages?.map(x=>({page:x.page||1,text:x.text||""}))||[];
    return {...row(source,{version:asVersion}),body:source.body||(!source.mime?flatten(source.pages):""),
      pages,mime:source.mime==="text/plain"?null:source.mime,revision:1,mine:!source.seed,allow_download:!!source.original,
      scope:state.sourceScopes?.[source.id]||{confirmed:true,legacy:false,targets:[],labels:[],student_audience:"all"},audit:[]};
  }
  async function saveSource(fields,previous=null) {
    const upload=fields.file;
    const current=upload?fileFrom(upload):null;
    const mime=upload?.mime||previous?.mime||null;
    const body=String(fields.body??previous?.body??"").trim();
    const pages=mime==="application/pdf"&&current?await readPDF(current):
      mime==="text/plain"&&current?[{page:null,text:(await current.text()).slice(0,60_000)}]:
      mime&&!current?previous?.pages||[]:body?[{page:null,text:body}]:[];
    const result=await post({action:"save",id:previous?.id||null,title:String(fields.title||previous?.title||"").trim(),
      status:"draft",mime,body,pages,notes:previous?.notes||"",attachment:upload?.original||null});
    event("source_saved");return json(result.source);
  }
  async function knowledge(path,method,body){
    const sources=await library();
    const tail=path.split("/").filter(Boolean);
    if(!tail.length) {
      if(method==="POST")return saveSource(body);
      return json({can_write:true,permissions:knowledgePermissions,limits:{pdf_bytes:MAX_BYTES,pdf_pages:100,image_bytes:MAX_BYTES},
       sources:sources.map(source=>row(source))});
    }
    const version=tail[0]==="sources";
    const source=sources.find(item=>item.id===(version?tail[1]:tail[0]));
    if(!source)return error("The demo source is no longer available.",404);
    const action=version?tail[3]:tail[1];
    if(method==="GET"){
      if(action==="file")return original(source);
      if(action==="review"){
        const peers=sources.filter(item=>item.id!==source.id&&item.title.trim().toLowerCase()===source.title.trim().toLowerCase());
        const conflicts=peers.map(item=>({type:"duplicate_title",source_claim:item.id,proposed_claim:source.id,can_supersede:false,
          academic_scope:{state:"university_wide"},proposed_page:source.pages?.[0]?.page||1,proposed_text:flatten(source.pages).slice(0,320),
          source_title:item.title,source_version:1,source_page:item.pages?.[0]?.page||1,source_text:flatten(item.pages).slice(0,320)}));
        return json({history:[],fingerprint:"demo-source-"+source.id,conflicts});
      }
      return json(detail(source,version));
    }
    if(action==="clone"){
      const asset=source.mime&&source.mime!=="text/plain"?await (await original(source)).blob():null;
      return saveSource({title:source.title+" · replacement draft",body:source.body||flatten(source.pages),
        ...(asset?{file:{mime:source.mime,original:await base64(asset)}}:{})});
    }
    if(source.seed)return error("The original is read-only. Create a replacement draft to edit a demo copy.",403);
    if(action==="save")return saveSource(body,source);
    if(action==="scope"){
      if(body.confirmed!==true)return error("Confirm the demo source scope first.");
      const targets=Array.isArray(body.targets)?body.targets.filter(key=>state.catalog.some(item=>item.id===key)):[];
      state.sourceScopes||={};
      state.sourceScopes[source.id]={confirmed:true,legacy:false,targets,
        labels:state.catalog.filter(item=>targets.includes(item.id)).map(({id,name,kind})=>({id,name,kind})),
        student_audience:["local","international"].includes(body.student_audience)?body.student_audience:"all"};
      write();event("settings_updated");return json({id:source.id});
    }
    if(action==="delete"){await post({action:"remove",id:source.id});event("source_removed");return json({id:source.id});}
    if(action==="publish"||action==="withdraw"||action==="transition"){
      const status=action==="publish"?"published":action==="withdraw"?"withdrawn":
        ({submit:"in_review",approve:"approved",return:"draft"})[body.action];
      if(!status)return error("Choose a valid draft action.");
      await post({action:"status",id:source.id,status});event(action==="publish"?"source_published":"source_saved");
      return json({id:source.id,version:1});
    }
    if(action==="ocr-suggestion"){
      const asset=await (await original(source)).blob();
      const page=Number(body.page)||1;
      const text=source.mime==="application/pdf"?(await readPDF(asset)).find(x=>x.page===page)?.text:
        await (await import("/pilot/ocr-assets/v1/ocr-image.js")).readImageText(asset);
      return json({page,revision:1,text:text||"",requires_review:true});
    }
    if(action==="ocr-correction"){
      const page=Number(body.page)||1;
      const pages=(source.pages||[]).filter(x=>(x.page||1)!==page).concat({page:source.mime==="application/pdf"?page:null,text:String(body.text||"").slice(0,40_000)});
      await post({action:"save",id:source.id,title:source.title,status:source.status,mime:source.mime,body:source.body,notes:source.notes,pages});
      event("source_saved");return json({id:source.id});
    }
    return error("The original is still available as a read-only demo copy.");
  }

  function citation(source,page,excerpt){
    const address=root+"/demo-references/"+encodeURIComponent(source.id)+(page?"?page="+page:"");
    const asset=root+"/demo-originals/"+encodeURIComponent(source.id);
    const label=source.status==="draft"?source.title+" · Demo draft":source.title;
    const pdf=kindOf(source)==="pdf";
    return {id:source.id+(page?":"+page:""),document_id:source.id,title:label,
      quote:excerpt,source_url:address,kind:kindOf(source),version:1,pdf_page:pdf?page:null,
      ...(source.original&&kindOf(source)==="pdf"?{pdf_url:asset}:{}),
      ...(source.original&&kindOf(source)==="image"?{image_url:asset}:{})};
  }
  async function chat(body){
    const question=String(body.question||"").trim().slice(0,1200);
    if(!question)return error("Type your question first.");
    const conversation_id=body.conversation_id&&Object.hasOwn(state.conversations,body.conversation_id)?body.conversation_id:newID();
    const turns=state.conversations[conversation_id]||[];
    if(Object.values(state.conversations).reduce((n,items)=>n+items.length,0)>=100)
      return error("This demo has reached its conversation history limit.",429);
    const [result,sources]=await Promise.all([
      post({action:"ask",question,visitor,history:turns.slice(-3).map(turn=>turn.question),
        prior_refs:(turns.at(-1)?.answer.sources||[]).slice(0,5).map(source=>({id:source.document_id,page:source.pdf_page}))}),library(),
    ]);
    const citations=result.refs.flatMap(ref=>{
      const source=sources.find(item=>item.id===ref.id);
      return source?[citation(source,ref.page,ref.quote)]:[];
    });
    const status=result.status;
    const notices={daily_limit:"Live AI reached its demo limit. The following comes directly from the available sources.",
      provider_unavailable:"Live AI is temporarily unavailable. The following uses source search.",
      invalid_reply:"Live AI couldn’t verify an answer. The following uses source search."};
    const notice=notices[result.availability];
    const answer={text:(notice?notice+"\n\n":"")+result.text,status,sources:citations,conversation_id,revision:turns.length+1};
    turns.push({turn:answer.revision,question,answer});state.conversations[conversation_id]=turns;write();
    if(status!=="nonacademic")event(citations.length&&["answered","partial"].includes(status)?"answered":"insufficient_evidence");return json(answer);
  }
  async function announcements(overhang,method,body,admin) {
    const tail=overhang.split("/").filter(Boolean);
    const id=tail[0];const row=state.notices.find(x=>x.document_id===id);
    if(method==="GET"){
      if(tail[2]==="poster"){const poster=state.noticePosters[id];return poster?new Response(fileFrom(poster)):error("No poster is available.",404);}
      return json({drafts:admin?state.noticeDrafts:[],versions:admin?state.notices:state.notices.filter(x=>x.status==="published"&&!state.dismissed.includes(x.document_id)),
        audiences:state.catalog,permissions:{write:admin,publish:admin,withdraw:admin},audit:[]});
    }
    if(!admin&&tail[1]==="dismiss"){state.dismissed.push(id);write();return json({dismissed:true});}
    if(!admin)return error("Only the demo owner can update announcements.",403);
    if(tail[1]==="publish"){
      const draft=state.noticeDrafts.find(x=>x.document_id===id);
      if(!draft)return error("Announcement draft was not found.",404);
      state.notices=[...state.notices.filter(x=>x.document_id!==id),{...draft,version:(row?.version||0)+1,status:"published",
        published_at:NOW(),effective_at:NOW(),expires_at:null,notify:false}];
      state.noticeDrafts=state.noticeDrafts.filter(x=>x.document_id!==id);
      write();event("announcement_saved");return json({version:(row?.version||0)+1});
    }
    if(tail[1]==="withdraw"||tail[1]==="cancel-schedule"){
      if(row)row.status="withdrawn";write();event("announcement_saved");return json({});
    }
    const document_id=id||newID();
    if(body.file){fileFrom(body.file);state.noticePosters[document_id]=body.file;}
    if(body.remove_poster)delete state.noticePosters[document_id];
    state.noticeDrafts=[...state.noticeDrafts.filter(x=>x.document_id!==document_id),{document_id,title:String(body.title||"").slice(0,160),
      body:String(body.body||"").slice(0,20_000),poster_text:String(body.poster_text||"").slice(0,20_000),
      poster_verified:body.poster_verified===true,targets:Array.isArray(body.targets)?body.targets:[],
      has_poster:!!state.noticePosters[document_id],legacy:false,updated_at:NOW(),revision:1}];
    write();event("announcement_saved");return json({id:document_id});
  }

  async function pilotFetch(input, options={}) {
    try {
      const url=new URL(input,origin);
      if(url.origin!==origin||!url.pathname.startsWith(root+"/"))return error("This demo has no access to the live university workspace.",403);
      const path=url.pathname.slice(root.length);
      const method=options.method||"GET";
      if(method!=="GET"&&method!=="POST")return error("This demo action is unavailable.",405);
      const body=method==="POST"?JSON.parse(options.body||"{}"):{};
      if(path.startsWith("/admin/")&&role!=="owner")return error("Open the Owner demo to use this control.",403);
      if(path==="/admin/access")return json({owner:true,permissions:[]});
      if(path==="/branding")return json(state.brand.published);
      if(/^\/branding\/\d+\/logo$/.test(path)){
        return state.publishedLogo?new Response(fileFrom(state.publishedLogo)):remote(defaultLogo);
      }
      if(path==="/admin/overview"){
        const [recent,sources]=await Promise.all([events(),library()]);
        return json(demoDashboard(recent,sources));
      }
      if(path==="/admin/questions-analytics")return json(demoAnalytics(await events(),url.searchParams));
      if(path==="/admin/questions-analytics/drafts")return saveSource({kind:"instruction",title:"Demo knowledge gap",body:"Add approved guidance for this demo question."});
      if(path.startsWith("/admin/audit")){
        const audit=demoAudit(await events(),path.slice("/admin/audit".length));
        return audit?json(audit):error("Demo activity not found.",404);
      }
      if(path.startsWith("/admin/knowledge"))return knowledge(path.slice("/admin/knowledge".length),method,body);
      if(path.startsWith("/admin/announcements"))return announcements(path.slice("/admin/announcements".length),method,body,true);
      if(path.startsWith("/announcements"))return announcements(path.slice("/announcements".length),method,body,false);
      const management=path.match(/^\/admin\/(academic|students|settings|branding)(\/.*)?$/);
      if(management){
        const [_,name,tail=""]=management;
        return demoManagement({name,tail,method,body,state,events:name==="students"||name==="settings"?await events():[],write,event});
      }
      if(path==="/onboarding"&&role==="owner"&&method==="GET")return json({status:"activated",current_stage:4,
        requirements:{branding:true,knowledge:true,student_registration:true},capacity:{available:100},verified_domains:[]});
      if(path==="/admin/usage")return json({daily_attempts:0,daily_limit:100,rolling_attempts:0,rolling_limit:3000});
      if(path==="/academic-context")return json({state:"confirmed",university:CAMPUS,faculty_name:"Faculty of Information Technology",
        programme_name:"Bachelor of Information Technology",intake_name:"Demo intake",student_audience:"international",additional:[]});
      if(path==="/chat-readiness")return json({index:"ready"});
      if(path==="/usage"){
        const provider=await requestJSON(store+"?ai=1").catch(()=>({provider_mode:"demo"}));
        return json({remaining:null,student_limits:usage(state),provider_mode:provider.provider_mode});
      }
      if(path==="/conversations")return json({conversations:Object.entries(state.conversations).reverse().map(([id,turns])=>({id,updated_at:NOW(),opening_question:turns[0]?.question}))});
      const conversation=path.match(/^\/conversations\/([^/]+)(\/delete)?$/);
      if(conversation){
        const [,chatID,remove]=conversation;
        if(!Object.hasOwn(state.conversations,chatID))return error("This demo conversation was not found.",404);
        if(remove&&method==="POST"&&body.confirm===true){delete state.conversations[chatID];write();return json({deleted:chatID});}
        if(!remove&&method==="GET")return json({turns:state.conversations[chatID]});
      }
      if(path==="/chat"&&method==="POST"&&role==="student")return chat(body);
      const reference=path.match(/^\/demo-(references|originals)\/([^/]+)$/);
      if(reference){
        const [,which,key]=reference;
        const source=(await library()).find(item=>item.id===decodeURIComponent(key)&&item.status!=="withdrawn");
        if(!source)return error("The demo reference is no longer available.",404);
        if(which==="originals")return original(source);
        const page=Number(url.searchParams.get("page"))||null;
        const quote=source.pages?.find(x=>x.page===page)?.text||source.body||flatten(source.pages);
        return json(citation(source,page,quote.slice(0,1900)));
      }
      return error("That action is not available in the public demo.",404);
    }catch(cause) {
      return error(cause instanceof Error?cause.message:"The shared demo library is unavailable.",503);
    }
  }
  return {id,university:CAMPUS,visitor:visitorName(visitor),fetch:pilotFetch};
}
