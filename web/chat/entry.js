import { signedIn } from "../auth/session.js";
const authenticated = await signedIn().catch(() => false);
const currentUrl = new URL(location.href);
if (currentUrl.searchParams.has("deletion") || (authenticated && currentUrl.searchParams.has("guest"))) {
  currentUrl.searchParams.delete("deletion");
  if (authenticated) currentUrl.searchParams.delete("guest");
  history.replaceState(null, "", currentUrl.href);
}
if (authenticated || currentUrl.searchParams.get("guest") === "1")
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
