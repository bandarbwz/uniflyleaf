import { signedIn } from "../auth/session.js";
const authenticated = await signedIn().catch(() => false);
if(authenticated && new URLSearchParams(location.search).has("guest")){const url=new URL(location.href);url.searchParams.delete("guest");history.replaceState(null,"",url.href)}
if (authenticated || new URLSearchParams(location.search).get("guest")==="1")
  await import("./preview-assets/chat.js");
else {
  sessionStorage.setItem("uniflyleaf.intent", "chat");
  location.replace("../auth/sign-in/");
}

// Recheck protected content when returning from the browser's back-forward cache.
window.addEventListener("pagehide",()=>{document.documentElement.style.visibility="hidden"});
window.addEventListener("pageshow",async event=>{
 if(!event.persisted)return;
 const activeAccount=await signedIn().catch(()=>false);
 if(activeAccount && new URLSearchParams(location.search).get("guest")==="1"){const url=new URL(location.href);url.searchParams.delete("guest");location.replace(url.href);return;}
 if(activeAccount||new URLSearchParams(location.search).get("guest")==="1")document.documentElement.style.visibility="";
 else location.replace("../auth/sign-in/");
});
