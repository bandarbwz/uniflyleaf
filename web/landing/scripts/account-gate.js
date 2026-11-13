// Install guards synchronously so direct links, keyboard access and file drops
// use the same gate even while the provider is checking a saved session.
const sessionModule = import("../../auth/session.js");
const requestForm = document.querySelector("#request form");
let confirmed = false;
function goToAccount(intent, route) {
  sessionStorage.setItem("uniflyleaf.intent", intent);
  location.assign(route === "signup" ? "../auth/sign-up/" : "../auth/sign-in/");
}
window.accountAction = async (intent, route = "signin") => {
  try {
    const account = await sessionModule;
    confirmed = await account.signedIn();
    if (!confirmed) return goToAccount(intent, route);
    if (intent === "chat") location.assign("../chat/");
    else showRequest(sessionStorage.getItem("uniflyleaf.university") || "");
  } catch {
    goToAccount(intent, route);
  }
};
window.requestUniversity = (name) => {
  sessionStorage.setItem("uniflyleaf.university", name || "");
  window.accountAction("request");
};
document.querySelectorAll('a[href="#request"]').forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    window.requestUniversity("");
  });
});
for (const type of ["focusin", "click", "drop", "submit"]) {
  requestForm.addEventListener(
    type,
    (event) => {
      if (confirmed) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.accountAction("request");
    },
    true,
  );
}
sessionModule
  .then(async (account) => {
    account.auth.onAuthStateChange((event, session) => {
      if (!session) confirmed = false;
    });
    confirmed = await account.signedIn();
    if (location.hash === "#request") window.accountAction("request");
  })
  .catch(() => {
    if (location.hash === "#request") goToAccount("request", "signin");
  });
