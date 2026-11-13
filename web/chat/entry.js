import { signedIn } from "../auth/session.js";
if (await signedIn().catch(() => false))
  document.querySelector("main").hidden = false;
else {
  sessionStorage.setItem("uniflyleaf.intent", "chat");
  location.replace("../auth/sign-in/");
}
