import {fileType, MAX_UPLOADS, listSources, findEvidence} from "./demo-store.mjs";

const $ = (id) => document.getElementById(id);
const roleNames = {owner:"Owner",student:"Student"};
let role = null, changes = [], seed = [], loading = false, originalsMissing = false, requestOrder=0;
const endpoint = "/api/city-demo";
const localhost = ["localhost","127.0.0.1","[::1]"].includes(location.hostname);
let sourceTarget = null;
function make(tag, text, cls) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function button(label, action) {
  const node = make("button", label, "subtle");
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}
function notice(text) {$("workspace-status").textContent = text;}
function showRole(next, {focus = true} = {}) {
  role = next === "owner" || next === "student" ? next : null;
  $("roles").hidden = !!role;
  $("workspace").hidden = !role;
  $("owner").hidden = role !== "owner";
  $("student").hidden = role !== "student";
  if (!role) {
    if (focus) document.querySelector("[data-enter]").focus();
    return;
  }
  $("current-role").textContent = roleNames[role];
  $("workspace-title").textContent = role === "owner" ? "Knowledge Base" : "Student workspace";
  $("workspace-lede").textContent = role === "owner"
    ? "Make a change here and switch to Student to see the same files, including demo drafts."
    : "Search demo sources and inspect the original material yourself.";
  notice(loading ? "Loading the City University sources…" : originalsMissing
    ? "City originals aren’t configured for this preview."
    : "The Owner and Student use the same demo library.");
  render();
  void syncSources(role);
  if (focus) $("workspace-title").focus();
}
function goto(next) {
  const target = new URL(location.href);
  target.search = next ? "?role=" + next : "";
  history.pushState(null, "", target);
  showRole(next);
}
for (const element of document.querySelectorAll("[data-enter]"))
  element.addEventListener("click", () => goto(element.dataset.enter));
$("choose-role").addEventListener("click",()=>goto(null));
window.addEventListener("popstate",()=>showRole(new URLSearchParams(location.search).get("role")));
function render() {
  const sources = listSources(seed, changes);
  for (const audience of ["owner", "student"]) {
    const root = $(audience+"-sources");
    const rows = sources.filter(source => source.status === "published" || source.status === "draft");
    root.replaceChildren();
    if (!rows.length) root.append(make("p", loading ? "Loading sources…" : "No sources available.", "empty"));
    for (const source of rows) {
      const row = make("div", "", "source-row"), label = make("div"), actions = make("div", "", "source-actions");
      label.append(make("strong",source.title),make("small", source.kind+" · "+(source.status === "draft" ? "Demo draft" : "Published")));
      actions.append(button(source.mime ? "Open original" : "Read", ()=>openOriginal(source)));
      if (audience === "owner") {
        if (!source.seed) {
          actions.append(button("Edit",()=>openEditor(source)));
          actions.append(button(source.status === "published" ? "Move to draft" : "Publish",()=>void flip(source)));
          actions.append(button("Remove",()=>void remove(source)));
        }
      }
      row.append(label,actions);root.append(row);
    }
  }
}
function openOriginal(source, page = null) {
  const dialog = $("original"), panel = $("original-content"), link = $("original-tab");
  panel.replaceChildren();
  $("original-title").textContent = source.title;
  link.hidden = true;
  link.removeAttribute("href");
  const candidate = source.original ? new URL(source.original,location.origin) : null;
  const allowed = candidate?.origin===location.origin && (candidate.pathname==="/api/city-demo" ||
    (localhost && /^\/demo-data\/originals\/[a-z0-9.-]+$/.test(candidate.pathname)));
  const href = allowed ? candidate.href+(source.mime==="application/pdf" && page ? "#page="+page : "") : null;
  if (href && source.mime.startsWith("image/")) {
    const img=make("img");img.src=href;img.alt=source.title;panel.append(img);
  } else if (href && source.mime==="application/pdf" && source.seed) {
    const frame=make("iframe");frame.src=href;frame.title=source.title;panel.append(frame);
  } else if (href && source.mime==="application/pdf") {
    panel.append(make("p","Download the PDF to open the uploaded original."));
  } else {
    panel.append(make("p", source.body || source.pages?.map(p=>p.text).join("\n\n") || "Original unavailable."));
  }
  if (href && source.mime!=="text/plain") {
    link.href=href;link.hidden=false;
    link.textContent=source.seed||source.mime.startsWith("image/") ? "Open original in new tab ↗" : "Download original";
  }
  if (!dialog.open) dialog.showModal();
}
$("close-original").addEventListener("click",()=>$("original").close());
$("original").addEventListener("close",()=>{if (!$("original").open) $("original-content").replaceChildren();});
function changeOwnerNotice(error) {notice(error instanceof Error ? error.message : "Unable to save demo changes.");}
async function wire(path,options={}) {
  const res=await fetch(path,{cache:"no-store",credentials:"omit",redirect:"error",...options});
  const body=await res.json().catch(()=>null);
  if(!res.ok || !body) throw Error(body?.error || "The shared library is temporarily unavailable.");
  return body;
}
async function syncSources(view,{quiet=false}={}) {
  if (!view) return;
  const order=++requestOrder;
  try {
    const updated=await wire(endpoint+"?view="+view);
    if(order!==requestOrder || view!==role) return;
    changes=updated.sources;render();
  } catch (err) {
    if(!quiet && order===requestOrder && view===role) changeOwnerNotice(err);
  }
}
async function mutation(body) {
  if (role!=="owner") return;
  const response=await wire(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  if (response.source) {
    changes=[...changes.filter(item=>item.id!==response.source.id),response.source];
  } else if (body.action==="remove") changes=changes.filter(item=>item.id!==body.id);
  render();await syncSources("owner",{quiet:true});
}
async function flip(source) {
  if (role!=="owner" || source.seed) return;
  try {
    const status=source.status==="published" ? "draft" : "published";
    await mutation({action:"status",id:source.id,status});
    notice(status==="published" ? "Published to the Student demo." : "Moved to draft. Students can still see it in this demo.");
  } catch(e) {changeOwnerNotice(e);}
}
async function remove(source) {
  if (role!=="owner" || source.seed || !confirm("Remove this file from the shared demo?")) return;
  try {
    await mutation({action:"remove",id:source.id});
    notice("Demo source removed.");
  } catch(e) {changeOwnerNotice(e);}
}
async function encode(file) {
  const bytes=new Uint8Array(await file.arrayBuffer());
  let output="";
  for(let i=0;i<bytes.length;i+=8192) output+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(output);
}
function showFormat() {
  const instruction = $("source-kind").value === "instruction";
  $("file-label").hidden = instruction;
  $("source-file").required = !instruction && !sourceTarget?.hasFile;
  $("source-notes-label").textContent = instruction ? "Instruction text" : "Search notes (optional)";
  $("source-notes").required = instruction;
}
function openEditor(source = null) {
  if (role !== "owner") return;
  sourceTarget = source;
  $("source-form").reset();
  $("source-title").value = source?.title || "";
  $("source-kind").value = source && !source.hasFile ? "instruction" : "file";
  $("source-notes").value = source?.notes || "";
  $("editor-status").textContent = "";
  $("editor-title").textContent = source ? "Edit demo source" : "Add a source";
  showFormat();$("source-editor").showModal();
}
$("add-source").addEventListener("click",()=>openEditor());
$("close-editor").addEventListener("click",()=>$("source-editor").close());
$("source-kind").addEventListener("change",showFormat);
async function pdfPages(blob) {
  let document, task;
  try {
    const pdf = await import("/demo/vendor/pdf.mjs");
    pdf.GlobalWorkerOptions.workerSrc = "/demo/vendor/pdf.worker.mjs";
    task = pdf.getDocument({data:new Uint8Array(await blob.arrayBuffer()),isEvalSupported:false,enableXfa:false});
    document = await task.promise;
    if (document.numPages > 100) throw Error("Choose a PDF of at most 100 pages.");
    const pages = [];
    for (let i=1;i<=document.numPages;i++) {
      const content = await (await document.getPage(i)).getTextContent();
      const text = content.items.map(item=>item.str || "").join(" ").slice(0,12000);
      if (text.trim()) pages.push({page:i,text});
    }
    return pages;
  } finally {
    if (task) await task.destroy().catch(() => {});
  }
}
async function persistEditor(status) {
  const form = $("source-form");
  if (role !== "owner" || !form.reportValidity()) return;
  const draftButton = $("save-draft"), publishButton = $("publish-source");
  if (publishButton.disabled) return;
  draftButton.disabled = publishButton.disabled = true;
  const feedback = $("editor-status"), replacing = sourceTarget;
  feedback.textContent = "";
  try {
    if (!replacing && changes.filter(item=>!item.seed).length >= MAX_UPLOADS) throw Error("The demo can hold 16 additional sources. Remove one first.");
    const title = $("source-title").value.trim();
    const notes = $("source-notes").value.trim();
    if (!title) throw Error("Enter a source title.");
    let attachment=null, mime=null, pages=notes ? [{page:null,text:notes}] : [], body=notes;
    if ($("source-kind").value === "file") {
      const upload = $("source-file").files[0];
      if (upload) {
        mime = await fileType(upload);
        attachment=await encode(upload);
      } else {mime=replacing?.mime;}
      if ((!upload && !replacing?.hasFile) || !mime) throw Error("Choose a file to upload.");
      if (mime === "text/plain") {
        body = (upload ? await upload.text() : replacing.body).slice(0,60_000);
        pages = [{page:null,text:body+"\n"+notes}];
      } else if (mime === "application/pdf") {
        feedback.textContent = "Reading PDF pages…";
        const indexed = upload ? await pdfPages(upload) : (replacing?.pages || []).filter(page=>page.page);
        pages = [...indexed,...pages];
      }
    } else if (!body) throw Error("Add the instruction text before saving.");
    await mutation({action:"save",id:replacing?.id || null,title,status,mime,notes,body,pages,attachment});
    $("source-editor").close();
    notice(status === "published" ? "Source added to the Student demo." : "Draft saved. Students can open it and find it in demo search.");
  } catch(e) {feedback.textContent = e instanceof Error ? e.message : "The source could not be saved.";}
  finally {draftButton.disabled = publishButton.disabled = false;}
}
$("save-draft").addEventListener("click",()=>void persistEditor("draft"));
$("source-form").addEventListener("submit",event=>{event.preventDefault();void persistEditor("published");});
$("ask-form").addEventListener("submit",async event=>{
  event.preventDefault();
  if (role !== "student") return;
  const text = $("question").value.trim();
  if (!text) return;
  const root = $("chat-results"), answer = make("article");
  if (root.firstElementChild?.classList.contains("empty")) root.replaceChildren();
  answer.append(make("p",text,"question"));
  await syncSources("student",{quiet:true});
  if (role!=="student") return;
  const matches = findEvidence(text,listSources(seed,changes));
  if (!matches.length) {
    answer.append(make("p","I didn’t find a close match in the demo sources. Try naming a policy or open a handbook from Demo sources.","empty"));
  }
  for (const match of matches) {
    const section = make("div","","evidence");
    section.append(make("p",match.text),button(match.source.title+(match.source.status === "draft" ? " · Demo draft" : "")+(match.page ? " · PDF p. "+match.page : ""),()=>openOriginal(match.source,match.page)));
    answer.append(section);
  }
  root.append(answer);root.scrollTop = root.scrollHeight;
  $("question").value = "";
});

async function start() {
  loading=true;
  showRole(new URLSearchParams(location.search).get("role"),{focus:false});
  try {
    const path=localhost ? "/demo-data/manifest.json" : endpoint+"?seed=manifest";
    seed=await wire(path);
    if(!Array.isArray(seed)) throw Error("Invalid seed sources.");
  } catch {
    originalsMissing=true;
  }
  loading=false;showRole(role,{focus:false});
}
document.addEventListener("visibilitychange",()=>{
  if (!document.hidden && role) void syncSources(role,{quiet:true});
});
setInterval(()=>{
  if (!document.hidden && role==="student") void syncSources(role,{quiet:true});
}, 30_000);
void start();
