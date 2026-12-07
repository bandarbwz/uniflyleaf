export const CAMPUS="City University Malaysia";
export const NOW=()=>new Date().toISOString();
const BRAND={display_name:CAMPUS,light:{primary:"#4d1727",secondary:"#9d2245"},dark:{primary:"#f4c8d7",secondary:"#f598b4"}};
const permissions={knowledge_write:true,knowledge_submit:true,knowledge_review:true,knowledge_publish:true,knowledge_withdraw:true,knowledge_override:false,knowledge_download:true};
export const knowledgePermissions=permissions;
export const capacities={allowance:100,occupied:0,reserved:0,available:100,admissible:100};
const DATE=(offset=0)=>new Date(Date.now()+offset*86400*1000).toISOString().slice(0,10);
const catalogEntry=(kind,name,parent_id=null,code=null)=>({id:crypto.randomUUID(),kind,name,parent_id,code,aliases:[],status:"active",
  starts_on:kind==="intake"?DATE(-90):null,ends_on:kind==="intake"?DATE(270):null,revision:1,selectable:true});
const faculty=catalogEntry("faculty","Faculty of Information Technology",null,"FOIT");
const programme=catalogEntry("programme","Bachelor of Information Technology",faculty.id,"BIT");
const intake=catalogEntry("intake","Demo intake",programme.id);
const action={owner_opened:"Opened the owner dashboard",student_opened:"Opened student chat",answered:"Found a source-backed answer",
  insufficient_evidence:"Asked a question without a matching source",source_saved:"Saved a Knowledge Base draft",
  source_published:"Published a demo source",source_removed:"Removed a demo upload",announcement_saved:"Updated demo announcements",
  catalog_updated:"Updated the demo academic catalog",branding_updated:"Updated demo branding",settings_updated:"Updated demo settings"};
export const visitorName=id=>"Demo visitor "+id.slice(0,6).toUpperCase();
export const error=(message="This action is unavailable in the demo.",status=400)=>Response.json({error:message,code:"demo_unavailable"},{status});
export const json=data=>Response.json(data);
export function initialState(){
  return {conversations:{},catalog:[faculty,programme,intake],suggestions:[],notices:[],noticeDrafts:[],noticePosters:{},dismissed:[],
    brand:{published:{...BRAND,version:1,has_logo:true},defaults:BRAND,draft:null,revision:1,
      permissions:{write:true,publish:true},history:[]},draftLogo:null,publishedLogo:null,
    registration:{individual:true,bulk:true,domain:false,automatic:false,domains:[]},
    studentInvites:[],adminInvites:[],studentStatus:{},usageOverrides:{},studentAcademic:{},studentAudience:{}};
}
export function usage(state, id=null) {
  const defaults={questions_day:10,questions_week:50,questions_month:100,conversations_day:10,conversations_week:50,conversations_month:100};
  const overrides=state.usageOverrides[id]||{};
  const counts=Object.values(state.conversations).reduce((n,t)=>n+t.length,0);
  const period={questions:counts,conversations:Object.keys(state.conversations).length,resets_at:new Date(Date.now()+86400*1000).toISOString()};
  return {configured:true,defaults,effective:{...defaults,...overrides},overrides,timezone:"Asia/Kuala_Lumpur",periods:{day:period,week:period,month:period}};
}
function questionCounts(events){
  const answered=events.filter(x=>x.event==="answered").length;
  const insufficient_evidence=events.filter(x=>x.event==="insufficient_evidence").length;
  return {received:answered+insufficient_evidence,answered,insufficient_evidence,missing_knowledge:0,technical_failure:0};
}
export function demoDashboard(events,sources) {
  const counts=questionCounts(events);
  const registered=new Set(events.filter(x=>x.event==="student_opened").map(x=>x.visitor)).size;
  return {university:CAMPUS,credit_balance:null,active_students:registered,answered:counts.answered,received:counts.received,
    unanswered:counts.insufficient_evidence,outcomes:{answered:counts.answered,insufficient_evidence:counts.insufficient_evidence},
    activity:Array.from({length:7},(_,i)=>{const day=DATE(i-6), c=questionCounts(events.filter(x=>new Date(x.at).toISOString().startsWith(day)));
      return {day,answered:c.answered,unanswered:c.insufficient_evidence};}),
    topics:counts.received?[{id:"knowledge",label:"Knowledge Base",count:counts.received}]:[],
    knowledge_status:{published:sources.filter(s=>s.status==="published").length,drafts:sources.filter(s=>s.status==="draft").length,
      in_review:sources.filter(s=>s.status==="in_review").length,approved:sources.filter(s=>s.status==="approved").length},
    recent_activity:events.slice(0,6).map(x=>({category:"demo",label:visitorName(x.visitor)+" · "+(action[x.event]||"Used the demo"),at:new Date(x.at).toISOString()}))};
}
const malaysiaDate=new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Kuala_Lumpur",year:"numeric",month:"2-digit",day:"2-digit"});
const dayMs=86_400_000;
const isoDay=date=>date.toISOString().slice(0,10);
const asDate=day=>new Date(day+"T00:00:00Z");
const dateParam=value=>typeof value==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&!Number.isNaN(asDate(value).getTime());
function bucketKey(day,bucket){
  if(bucket==="month")return day.slice(0,7)+"-01";
  if(bucket==="week"){
    const date=asDate(day);date.setUTCDate(date.getUTCDate()-((date.getUTCDay()+6)%7));return isoDay(date);
  }
  return day;
}
export function demoAnalytics(events,query,now=Date.now()) {
  const today=malaysiaDate.format(now);
  const to=dateParam(query.get("to"))&&query.get("to")<=today?query.get("to"):today;
  const last=asDate(to).getTime();
  const requested=query.get("from");
  const from=dateParam(requested)&&requested<=to&&asDate(requested).getTime()>=last-365*dayMs?requested:isoDay(new Date(last-29*dayMs));
  const bucket=["day","week","month"].includes(query.get("bucket"))?query.get("bucket"):"day";
  const subset=events.flatMap(x=>{
    if(!["answered","insufficient_evidence"].includes(x.event)||!Number.isFinite(x.at))return [];
    const date=malaysiaDate.format(x.at);
    return date>=from&&date<=to?[{...x,date}]:[];
  });
  const counts=questionCounts(subset);
  const records=subset.map(x=>({id:x.id,date:x.date,status:x.event,draft_id:null,
     topic:"Knowledge Base",summary:visitorName(x.visitor)+" · "+action[x.event]}));
  const status=query.get("status")||"all", search=(query.get("q")||"").trim().slice(0,80).toLowerCase();
  const filtered=records.filter(r=>(status==="all"||(status==="knowledge_gap"?r.status==="insufficient_evidence":r.status===status))&&
    (!search||[r.date,r.status.replaceAll("_"," "),r.topic,r.summary].join(" ").toLowerCase().includes(search)));
  const periods=new Map();
  for(let at=asDate(from).getTime();at<=last;at+=dayMs){
    const day=bucketKey(isoDay(new Date(at)),bucket);
    if(!periods.has(day))periods.set(day,{date:day,received:0,answered:0});
  }
  for(const r of records){
    const point=periods.get(bucketKey(r.date,bucket));
    point.received++;if(r.status==="answered")point.answered++;
  }
  const after=query.get("after");
  const start=after?filtered.findIndex(x=>x.id===after)+1:0;
  const page=filtered.slice(start,start+25);
  return {period:{from,to,bucket},counts,outcomes:{answered:counts.answered,insufficient_evidence:counts.insufficient_evidence},
    activity:[...periods.values()],records:page,attention:records.filter(x=>x.status!=="answered").slice(0,10),
    topics:counts.received?[{label:"Knowledge Base",count:counts.received}]:[],
    languages:[],next_cursor:filtered.length>start+25?page.at(-1).id:null,can_create_draft:true};
}
export function demoAudit(events,tail) {
  const records=events.map(x=>({id:x.id,original_id:x.id,source:"Public demo",occurred_at:new Date(x.at).toISOString(),action:x.event,
    action_label:action[x.event],category:"demo",resource:"Demo workspace",resource_id:null,draft_id:null,version:null,
    actor_id:x.visitor,actor_role:x.event==="owner_opened"||x.event.startsWith("source_")?"university_owner":"student",
    details:{visitor:visitorName(x.visitor)}}));
  if (tail) return records.find(x=>x.id===tail.slice(1))||null;
  return {items:records,next_cursor:null,page_cursor:"",timezone:"Asia/Kuala_Lumpur",
    actions:Object.entries(action).map(([code,label])=>({code,label,category:"demo"}))};
}
function demoStudents(events,state) {
  const ids=new Map();
  for (const event of events.filter(e=>e.event==="student_opened")) if(!ids.has(event.visitor)) ids.set(event.visitor,event);
  return [...ids.entries()].map(([id,event])=>({id,email:visitorName(id),status:state.studentStatus[id]||"active",
    created_at:new Date(event.at).toISOString(),activated_at:new Date(event.at).toISOString(),academic:state.studentAcademic[id]||null}));
}
export function demoManagement({name,tail,method,body,state,events,write,event}) {
  if(name==="academic") {
    if(method==="GET") return json({entries:state.catalog,suggestions:state.suggestions,can_manage:true,can_extract:false,sources:[]});
    if(tail.startsWith("/entries")){
      const id=tail.split("/")[2];
      let row=state.catalog.find(x=>x.id===id);
      if(body.action==="create"||!id){
        if(!body.fields?.name) return error("Enter a catalog name.");
        row={...catalogEntry(body.fields.kind,body.fields.name,body.fields.parent_id),...body.fields};state.catalog.push(row);
      }else if(row){
        if(body.fields) Object.assign(row,body.fields,{revision:row.revision+1});
        else if(["activate","deactivate","archive","restore","reactivate"].includes(body.action)){
          row.status=({activate:"active",deactivate:"inactive",archive:"archived",restore:"inactive",reactivate:"active"})[body.action];row.selectable=row.status==="active";
        }
      }else return error("Catalog entry was not found.",404);
      write();event("catalog_updated");return json({id:row.id,similar:[]});
    }
    return error("Only the demo catalog can be managed here.");
  }
  if(name==="students") {
    if(tail==="/template")return new Response("email\nstudent@demo.example\n",{headers:{"Content-Type":"text/csv"}});
    const parts=tail.split("/").filter(Boolean);
    if(method==="GET"&&!tail) {
      const students=demoStudents(events,state);
      return json({capacity:{...capacities,occupied:students.length,available:Math.max(0,100-students.length)},students,invitations:state.studentInvites,registrations:[],pending_count:0,
        settings:state.registration,catalog:state.catalog,permissions:{invite:true,approve:true,status:true,academic:true,limits:true}});
    }
    if(parts[1]==="usage"){if(method==="POST"){state.usageOverrides[parts[0]]=body.limits||{};write();event("settings_updated");}return json(usage(state,parts[0]));}
    if(parts[1]==="audience"){if(method==="POST"){state.studentAudience[parts[0]]=body.audience;write();}return json({audience:state.studentAudience[parts[0]]||"international"});}
    if(method!=="POST")return error("No demo student record.",404);
    if(tail==="/settings"){state.registration={...state.registration,...body.settings,domains:(body.domains||[]).map(domain=>({domain,enabled:true}))};write();return json(state.registration);}
    if(tail==="/invitations") {
      // Store no real contact information and send no mail.
      const id=crypto.randomUUID();
      state.studentInvites.push({id,email:"invite-"+id.slice(0,5)+"@city-demo.example",status:"pending",expires_at:DATE(7)});
      write();event("settings_updated");return json({invitation_id:id,local_delivery_code:"DEMO-ONLY"});
    }
    if(tail==="/invitations/bulk") {
      const lines=String(body.csv||"").trim().split(/\r?\n/).slice(1,21);
      const rows=lines.map((_,idx)=>({row:idx+2,email:"demo-"+(idx+1)+"@city-demo.example",status:body.confirm?"invited":"ready",invitation_id:crypto.randomUUID()}));
      if(body.confirm){state.studentInvites.push(...rows.map(x=>({id:x.invitation_id,email:x.email,status:"pending",expires_at:DATE(7)})));write();}
      return json({rows,replayed:false});
    }
    if(parts[0]==="invitations"&&parts[1]){
      const item=state.studentInvites.find(x=>x.id===parts[1]);if(!item)return error("Demo invitation was not found.",404);
      if(body.action==="revoke")item.status="revoked";
      write();return json({invitation_id:item.id,local_delivery_code:"DEMO-ONLY"});
    }
    if(parts[1]==="status"){state.studentStatus[parts[0]]=body.action==="restore"||body.action==="reactivate"?"active":"suspended";write();event("settings_updated");return json({});}
    if(parts[1]==="academic"){state.studentAcademic[parts[0]]=body;write();return json({});}
    return error("Use the demo visitors shown here.");
  }
  if(name==="settings"){
    if(method==="GET")return json({university:{slug:"city-demo",name:CAMPUS,status:"active",timezone:"Asia/Kuala_Lumpur"},
      capacity:{rollout_seat_cap:100,active_students:demoStudents(events,state).length,reserved_student_invites:0,available_student_seats:100,
        admin_seat_cap:5,active_admins:1,reserved_admin_invites:state.adminInvites.length},
      subscription:{contracted_student_seats:null,contracted_admin_seats:null,status:null},
      registration:state.registration,permission_catalog:[],members:[],invitations:state.adminInvites});
    if(tail==="/invitations"){
      const id=crypto.randomUUID();state.adminInvites.push({id,status:"pending",email:"owner-invite@city-demo.example",created_at:NOW(),expires_at:DATE(7)});
      write();event("settings_updated");return json({local_delivery_code:"DEMO-ONLY"});
    }
    if(tail==="/invitation-preview"){
      const pending=state.adminInvites.find(x=>x.status==="pending");
      if(body.code!=="DEMO-ONLY"||!pending)return error("Create a demo administrator invitation first.",404);
      pending.status="accepted";write();event("settings_updated");return json({accepted:true});
    }
    if(tail.startsWith("/invitations/")){
      const row=state.adminInvites.find(x=>x.id===tail.split("/")[2]);if(!row)return error("Demo invitation was not found.",404);
      if(body.action==="revoke")row.status="revoked";write();return json({local_delivery_code:"DEMO-ONLY"});
    }
    return error("This control is not linked to a real university account.");
  }
  if(name==="branding"){
    if(method==="GET") return json(state.brand);
    const b=state.brand;
    if(body.action==="save"&&body.config){
      b.draft={...body.config,has_logo:body.logo_action==="remove"?false:body.logo_action==="replace"?true:b.published.has_logo};
      state.draftLogo=body.logo_action==="replace"?body.file:body.logo_action==="remove"?null:state.publishedLogo;
    }else if(body.action==="publish"&&b.draft){
      b.history.unshift({version:b.published.version,display_name:b.published.display_name,published_at:NOW()});
      b.published={...b.draft,version:b.published.version+1};state.publishedLogo=state.draftLogo;b.draft=null;
    }else if(body.action==="discard")b.draft=null;
    else if(body.action==="restore"){b.draft={...b.defaults,has_logo:true};state.draftLogo=null;}
    b.revision++;write();event("branding_updated");return json(b);
  }
  return error("This screen is not connected to real university accounts.");
}
