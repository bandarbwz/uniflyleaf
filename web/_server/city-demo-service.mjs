import {randomUUID} from "node:crypto";
import {answerDemoQuestion,officialDirectory} from "./city-demo-answer.mjs";

const prefix = "city-demo-v1/";
const indexPath = prefix + "shared/index.json";
const activityPath = prefix + "shared/activity.json";
const eventKinds=new Set(["owner_opened","student_opened","answered","insufficient_evidence","source_saved","source_published","source_removed","announcement_saved","catalog_updated","branding_updated","settings_updated"]);
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const seedName = /^(?:city-(?:local|international)\.pdf|(?:examination-rechecking|foit-add-drop|foit-heads-of-programme|mobile-app-competition)\.(?:png|jpeg))$/;
const limit = 2 * 1024 * 1024;
const maxRecords = 16;
const mimeKinds = {"application/pdf":"PDF handbook","image/jpeg":"Image / poster","image/png":"Image / poster","text/plain":"Text"};
const noCache = {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Robots-Tag":"noindex, nofollow, noarchive","Referrer-Policy":"no-referrer"};
const reply = (value, status=200) => Response.json(value,{status,headers:noCache});
const problem = (msg,status=400) => reply({error:msg},status);
const text = (value,length) => typeof value === "string" ? value.trim().slice(0,length) : "";
const validStatus=value=>["draft","in_review","approved","published","withdrawn"].includes(value);
const visible=(record,view)=>validStatus(record.status)&&(view==="owner"||record.status!=="withdrawn");
const empty = () => ({records:[],windowStart:0,writes:0});

function invalid(message,status=400) {return Object.assign(new Error(message),{publicStatus:status});}
function decodeAttachment(data,mime) {
  if (typeof data !== "string" || data.length>Math.ceil(limit/3)*4 || !/^[A-Za-z0-9+/]*={0,2}$/.test(data)) throw invalid("Choose a valid file of at most 2 MB.");
  const bytes=Buffer.from(data,"base64");
  if (!bytes.length || bytes.length>limit || bytes.toString("base64")!==data) throw invalid("Choose a valid file of at most 2 MB.");
  const prefixFor={"application/pdf":[37,80,68,70,45],"image/png":[137,80,78,71,13,10,26,10],"image/jpeg":[255,216,255]};
  if (mime==="text/plain" ? bytes.includes(0) : !prefixFor[mime]?.every((b,i)=>bytes[i]===b)) throw invalid("The file does not match the selected type.");
  return bytes;
}
function clipPages(pages) {
  if (!Array.isArray(pages)) return [];
  let budget=72_000;
  return pages.slice(0,101).flatMap(p=>{
    if (!p || !((Number.isInteger(p.page) && p.page>=1 && p.page<=100) || p.page===null)) return [];
    const excerpt=text(p.text, Math.max(0,Math.min(9000,budget)));
    budget-=excerpt.length;
    return excerpt ? [{page:p.page,text:excerpt}] : [];
  });
}
function available(record,view) {
  const {blobPath,...rest}=record;
  return {...rest, original:blobPath ? "/api/city-demo?id="+record.id+"&view="+view : null,hasFile:!!blobPath};
}
function readStream(item, name=null, inline=false, overrideType=null) {
  if (!item) return problem("Source unavailable.",404);
  return new Response(item.stream,{headers:{...noCache,"Content-Type":overrideType || item.contentType,
    ...(name ? {"Content-Disposition":(inline ? "inline" : "attachment")+'; filename="'+name+'"'} : {}),
    ...(item.size ? {"Content-Length":String(item.size)} : {}),
    ...(inline ? {} : {"Content-Security-Policy":"sandbox; default-src 'none'"})}});
}
async function loadIndex(store, current) {
  const previous=await store.get(indexPath,{fresh:true});
  if(!previous) return {etag:null,state:empty()};
  const state=await new Response(previous.stream).json();
  return {etag:previous.etag,state:{...state,records:state.records.filter(r=>r.expiresAt==null || r.expiresAt>current)}};
}
function basenameFor(mime) {return {"application/pdf":"source.pdf","image/jpeg":"source.jpeg","image/png":"source.png","text/plain":"source.txt"}[mime];}

async function activitySnapshot(store,time) {
  const stored=await store.get(activityPath,{fresh:true});
  if (!stored) return {etag:null,events:[],windowStart:time,writes:0};
  const saved=await new Response(stored.stream).json();
  return {etag:stored.etag,events:saved.events.filter(item=>time-item.at<7*86_400_000),
    windowStart:saved.windowStart,writes:saved.writes};
}
async function recordEvent(store,body,time) {
  if (!uuid.test(body.visitor) || !eventKinds.has(body.event))
    return problem("Invalid demo activity.");
  for (let attempt=0;attempt<3;attempt++) {
    const prev=await activitySnapshot(store,time);
    const current=time-prev.windowStart<600_000;
    if (current&&prev.writes>=90) return reply({logged:false});
    if (["owner_opened","student_opened"].includes(body.event)&&prev.events.some(event=>
      event.visitor===body.visitor&&event.event===body.event&&time-event.at<3_600_000)) return reply({logged:true});
    const events=[{id:randomUUID(),visitor:body.visitor,event:body.event,at:time},...prev.events].slice(0,160);
    try {
      await store.put(activityPath,JSON.stringify({events,windowStart:current?prev.windowStart:time,writes:current?prev.writes+1:1}),
        {contentType:"application/json",etag:prev.etag,ttlDays:7});
      return reply({logged:true});
    } catch(err) {
      if(err?.name!=="BlobPreconditionFailedError"&&!err?.conflict&&!/blob already exists/i.test(err?.message||"")) throw err;
    }
  }
  return reply({logged:false});
}

const quotaPath=prefix+"shared/live-ai-budget.json";
const demoDay=time=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kuala_Lumpur",year:"numeric",month:"2-digit",day:"2-digit"}).format(time);
async function reserveProviderAttempt(store,visitor,time) {
  const day=demoDay(time);
  for(let tries=0;tries<4;tries++){
    const blob=await store.get(quotaPath,{fresh:true});
    const old=blob?await new Response(blob.stream).json():null;
    const today=old?.day===day?old:{day,total:0,visitors:{},recent:[]};
    const recent=today.recent.filter(t=>time-t<60_000);
    // Reserve before the provider call. Keep the shared Groq account available to City.
    if(today.total>=100||recent.length>=5||(today.visitors[visitor]||0)>=10)return false;
    const next={day,total:today.total+1,visitors:{...today.visitors,[visitor]:(today.visitors[visitor]||0)+1},recent:[...recent,time]};
    try{
      await store.put(quotaPath,JSON.stringify(next),{contentType:"application/json",etag:blob?.etag??null,ttlDays:2});
      return true;
    }catch(e){
      if(e?.name!=="BlobPreconditionFailedError"&&!e?.conflict&&!/blob already exists/i.test(e?.message||""))throw e;
    }
  }
  return false;
}

export function cityDemo(store,{now=Date.now,provider=null,directory=[],loadSeeds=null}={}) {
  let approved;
  const readSeeds=loadSeeds||async function(){
    const row=await store.get(prefix+"seed/manifest.json");
    return row?new Response(row.stream).json():[];
  };
  const seeds=()=>approved ||= Promise.resolve().then(readSeeds).catch(e=>{approved=null;throw e;});
  const contacts=officialDirectory(directory);
  return async request=>{
    const url=new URL(request.url);
    if (!["GET","POST"].includes(request.method)) return problem("Method unavailable.",405);
    if (!store) return problem("The shared demo is not configured.",503);
    let prepared=null;
    try {
      if (request.method==="GET") {
        if (url.searchParams.has("ai")) return reply({provider_mode:provider?"live":"demo"});
        if (url.searchParams.has("activity")) return reply({events:(await activitySnapshot(store,now())).events});
        const seed=url.searchParams.get("seed");
        if (seed) {
          if (seed==="manifest") return readStream(await store.get(prefix+"seed/manifest.json"));
          if (!seedName.test(seed)) return problem("Unknown source.",404);
          return readStream(await store.get(prefix+"seed/originals/"+seed),seed,true);
        }
        const view=url.searchParams.get("view")==="owner" ? "owner" : "student";
        const {state}=await loadIndex(store,now());
        const id=url.searchParams.get("id");
        if (id) {
          const record=uuid.test(id) && state.records.find(r=>r.id===id && visible(r,view));
          if (!record?.blobPath) return problem("Source unavailable.",404);
          const image=record.mime==="image/jpeg" || record.mime==="image/png";
          return readStream(await store.get(record.blobPath),basenameFor(record.mime),image,record.mime);
        }
        return reply({sources:state.records.filter(r=>visible(r,view)).map(r=>available(r,view))});
      }

      if (request.headers.get("origin")!==url.origin || !(request.headers.get("content-type")||"").startsWith("application/json"))
        return problem("Open the demo on this site to make changes.",403);
      const declared=Number(request.headers.get("content-length")||0);
      if (declared>3_800_000) return problem("Upload is too large.",413);
      const input=await request.text();
      if (input.length>3_800_000) return problem("Upload is too large.",413);
      let body;
      try {body=JSON.parse(input);} catch {return problem("Invalid demo request.");}
      if (body?.action==="ask") {
        if(input.length>7500||typeof body.visitor!=="string"||!uuid.test(body.visitor)||typeof body.question!=="string"
          ||!body.question.trim()||body.question.length>1200) return problem("Enter a demo question.");
        const history=Array.isArray(body.history)?body.history.slice(-3).map(h=>text(h,550)).filter(Boolean):[];
        const priorRefs=Array.isArray(body.prior_refs)?body.prior_refs.slice(0,5).flatMap(ref=>
          ref&&typeof ref.id==="string"&&ref.id.length<=90&&
          (ref.page===null||(Number.isInteger(ref.page)&&ref.page>0&&ref.page<=100))?[{id:ref.id,page:ref.page}]:[]):[];
        const [manifest,snapshot]=await Promise.all([seeds(),loadIndex(store,now())]);
        const sources=[...manifest,...snapshot.state.records.filter(r=>visible(r,"student"))];
        return reply(await answerDemoQuestion({question:body.question,history,priorRefs,sources,provider,directory:contacts,
          reserve:()=>reserveProviderAttempt(store,body.visitor,now())}));
      }
      if (body&&typeof body==="object"&&body.action==="activity") return await recordEvent(store,body,now());
      if (!body || typeof body!=="object" || !["save","status","remove"].includes(body.action)) return problem("Unknown demo action.");

      const {etag,state}=await loadIndex(store,now());
      const elapsed=now()-state.windowStart;
      const recent=elapsed>=0 && elapsed<600_000;
      const writes=recent?state.writes:0;
      if (writes>=24) return problem("The demo has received several updates. Try again in a few minutes.",429);
      const id=uuid.test(body.id) ? body.id : null;
      const old=id && state.records.find(source=>source.id===id);
      if (body.id && !old) return problem("This demo source is no longer available.",404);
      if (body.action!=="save" && !old) return problem("This demo source is no longer available.",404);
      let records=state.records, result=null, retired=null;
      if (body.action==="save") {
        const title=text(body.title,120);
        if (!title || !validStatus(body.status)) return problem("Enter a title and source status.");
        if (!old && records.length>=maxRecords) return problem("The shared demo can hold 16 uploads. Remove one before adding another.",409);
        const sourceId=old?.id || randomUUID();
        const mime=body.mime===null ? null : Object.hasOwn(mimeKinds,body.mime) ? body.mime : false;
        if (mime===false) return problem("The file type is not supported.");
        let blobPath=mime && old?.mime===mime ? old.blobPath : null;
        if (mime && body.attachment) {
          const bytes=decodeAttachment(body.attachment,mime);
          prepared=prefix+"shared/files/"+sourceId+"/"+randomUUID();
          await store.put(prepared,bytes,{contentType:mime,ttlDays:7});
          blobPath=prepared;
        }
        if (mime && !blobPath) return problem("Choose a demo file.");
        const notes=text(body.notes,20_000);
        const bodyText=text(body.body,60_000);
        if (!mime && !bodyText) return problem("Add the instruction text before saving.");
        result={id:sourceId,title,kind:mime ? mimeKinds[mime] : "Written instruction",status:body.status,mime,notes,body:bodyText,
          pages:clipPages(body.pages),blobPath,updatedAt:now(),
          expiresAt:old?.blobPath && old.blobPath===blobPath ? old.expiresAt : now()+7*86_400_000};
        retired=old?.blobPath && old.blobPath!==blobPath ? old.blobPath : null;
        records=[...records.filter(source=>source.id!==sourceId),result];
      } else if (body.action==="status") {
        if (!validStatus(body.status)) return problem("Invalid publication status.");
        result={...old,status:body.status,updatedAt:now()};
        records=records.map(source=>source.id===id ? result : source);
      } else {
        retired=old.blobPath;
        records=records.filter(source=>source.id!==id);
      }
      const next={records,windowStart:recent?state.windowStart:now(),writes:writes+1};
      await store.put(indexPath,JSON.stringify(next),{contentType:"application/json",etag,ttlDays:7});
      prepared=null;
      if (retired) await store.remove(retired).catch(()=>{});
      return reply({source:result ? available(result,"owner") : null});
    } catch (err) {
      if (prepared) await store.remove(prepared).catch(()=>{});
      if (err?.publicStatus) return problem(err.message,err.publicStatus);
      if (err?.name==="BlobPreconditionFailedError" || err?.conflict)
        return problem("Another demo visitor changed the library. Refresh and try again.",409);
      return problem("The shared library is temporarily unavailable.",503);
    }
  };
}
