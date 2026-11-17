import { signedIn } from "../auth/session.js";
if (await signedIn().catch(() => false))
  await import("./preview-assets/chat.js");
else {
  sessionStorage.setItem("uniflyleaf.intent", "chat");
  location.replace("../auth/sign-in/");
}

// Recheck protected content when returning from the browser's back-forward cache.
window.addEventListener("pagehide",()=>{document.documentElement.style.visibility="hidden"});
window.addEventListener("pageshow",async event=>{
 if(!event.persisted)return;
 if(await signedIn().catch(()=>false))document.documentElement.style.visibility="";
 else location.replace("../auth/sign-in/");
});
