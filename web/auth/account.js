import { signInEmail } from "./sign-in-identity.js";
import { icon } from "./fields.js";
import { wireDigits } from "./otp.js";
import { verifyAuthCallback } from "./callback.js";
import { verifyExportReturn } from "./export-return.js";
import * as signin from "./pages/signin.js";
import * as signup from "./pages/signup.js";
import * as reset from "./pages/reset.js";
import * as verify from "./pages/verify.js";
import * as password from "./pages/password.js";
const pages = { signin, signup, reset, verify, password };
import { pageUrl } from "./routes.js";
const pilotHosted = document.body.dataset.pilotHosted === "true";
const joiningUniversity = pilotHosted && new URLSearchParams(location.search).get("next") === "join";
const registrationRetired = document.body.dataset.page === "signup" && !joiningUniversity;
let auth, destination, rememberSession, callback;
try {
  if (registrationRetired) {
    location.replace(pilotHosted ? pageUrl("signin") : "/pilot/login/");
  } else if (pilotHosted) {
    const session = await import("./pilot-hosted-session.js");
    session.rememberDestination(location.search);
    auth = await session.hostedAuth();
    ({destination, rememberSession} = session);
    callback = session.callbackUrl();
  } else {
    ({auth, destination, rememberSession} = await import("./session.js"));
    callback = new URL("./", import.meta.url).href;
  }
} catch {
  if (pilotHosted) {
    const notice = document.createElement("p");
    notice.setAttribute("role", "alert");
    notice.textContent = "Hosted university authentication is unavailable.";
    document.querySelector("#form-area")?.replaceChildren(notice);
  }
  throw new Error("Authentication is unavailable.");
}
const storagePrefix = pilotHosted ? "uniflyleaf.pilot.hosted." : "uniflyleaf.";
const emailKey = storagePrefix + "email";
const flowKey = storagePrefix + "flow";
const recoveryKey = storagePrefix + "recovery";
let cooldown;
function go(route) {
  location.assign(pageUrl(route));
}
function check(result) {
  if (result.error) throw result.error;
  return result.data;
}
function finish() {
  sessionStorage.removeItem(emailKey);
  sessionStorage.removeItem(flowKey);
  sessionStorage.removeItem(recoveryKey);
  location.replace(destination());
}
async function render() {
  clearInterval(cooldown);
  const route = document.body.dataset.page;
  const {
    details: [title, intro, card, copy, symbol],
    fields,
  } = pages[route];
  
  document.querySelector("#card-title").textContent = card;
  document.querySelector("#card-copy").textContent = copy;
  document.querySelector("#card-icon").innerHTML = icon(symbol);
  const area = document.querySelector("#form-area");
  const backRoute =
    route === "verify" && sessionStorage.getItem(flowKey) === "recovery"
      ? "reset"
      : "signin";
  const back =
    route === "signin"
      ? ""
      : '<a class="back" href="' +
        pageUrl(backRoute) +
        '">←　Back to ' +
        (backRoute === "reset" ? "Reset Password" : "Sign In") +
        "</a>";
  area.innerHTML =
    back +
    '<h1></h1><p class="intro"></p><form>' +
    fields +
    '<p class="status" role="status"></p></form>';
  area.querySelector("h1").textContent = title;
  area.querySelector(".intro").textContent = intro;
  const form = area.querySelector("form"),
    status = form.querySelector(".status");
  const get = (id) => form.querySelector("#" + id);
  if (get("email")) get("email").value = sessionStorage.getItem(emailKey) || "";
  async function perform(action) {
    if (form.dataset.busy) return;
    form.dataset.busy = "true";
    try {
      status.textContent = "";
      await action();
    } catch (error) {
      status.textContent = error.message || "Please try again.";
    } finally {
      delete form.dataset.busy;
    }
  }
  form.querySelectorAll(".eye").forEach(
    (button) =>
      (button.onclick = () => {
        const input = get(button.dataset.for);
        input.type = input.type === "password" ? "text" : "password";
        button.ariaLabel =
          (input.type === "password" ? "Show " : "Hide ") +
          input.labels[0].textContent;
      }),
  );
  if (route === "signin") {
    if (pilotHosted) form.querySelector("a[href='../reset-password/']").href = pageUrl("reset");
    if (joiningUniversity) {
      const invite = document.createElement("a");
      invite.className = "link";
      invite.href = pageUrl("signup") + "?next=join";
      invite.textContent = "Create an invited university account";
      const row = document.createElement("p");
      row.className = "bottom";
      row.append(invite);
      status.before(row);
    }
    form.querySelector(".google").onclick = () =>
      perform(async () => {
        if (!pilotHosted) sessionStorage.removeItem("uniflyleaf.export.oauth");
        rememberSession(form.querySelector('[type="checkbox"]').checked);
        sessionStorage.removeItem(flowKey);
        check(
          await auth.signInWithOAuth({
            provider: "google",
            options: { redirectTo: callback },
          }),
        );
      });
  }
  const rules = (v) => [v.length >= 8, /[a-z]/i.test(v), /\d/.test(v)];
  if (route === "password")
    form.oninput = () =>
      rules(get("new").value).forEach((ok, i) =>
        form.querySelectorAll(".rules li")[i].classList.toggle("met", ok),
      );
  if (route === "reset")
    form.querySelector(".verify-link").onclick = () => {
      if (!get("email").reportValidity()) return;
      sessionStorage.setItem(emailKey, get("email").value.trim());
      sessionStorage.setItem(flowKey, "recovery");
      go("verify");
    };
  async function sendAgain() {
    const email = sessionStorage.getItem(emailKey);
    if (!email) throw Error("Enter your email address first.");
    if (sessionStorage.getItem(flowKey) === "recovery")
      check(
        await auth.resetPasswordForEmail(email, {
          redirectTo: callback + "?flow=recovery",
        }),
      );
    else
      check(
        await auth.resend({
          type: "signup",
          email,
          options: { emailRedirectTo: callback },
        }),
      );
  }
  if (route === "verify") {
    wireDigits(form);
    function startTimer() {
      clearInterval(cooldown);
      const end = Date.now() + 60000;
      function tick() {
        const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
        get("resend").disabled = left > 0;
        get("time").textContent = left ? "(in " + left + "s)" : "";
        if (!left) clearInterval(cooldown);
      }
      tick();
      cooldown = setInterval(tick, 500);
    }
    startTimer();
    get("resend").onclick = () =>
      perform(async () => {
        await sendAgain();
        startTimer();
      });
  }
  form.onsubmit = (event) => {
    event.preventDefault();
    perform(async () => {
      const submitted = get("email")?.value.trim();
      const email = route === "signin" ? signInEmail(submitted, Boolean(pilotHosted)) : submitted;
      if (email) sessionStorage.setItem(emailKey, email);
      if (route === "signin") {
        if (!pilotHosted) sessionStorage.removeItem("uniflyleaf.export.oauth");
        rememberSession(form.querySelector('[type="checkbox"]').checked);
        check(
          await auth.signInWithPassword({
            email,
            password: get("password").value,
          }),
        );
        finish();
      } else if (route === "signup") {
        if (!rules(get("new").value).every(Boolean))
          throw Error(
            "Use at least 8 characters, including a letter and a number.",
          );
        sessionStorage.setItem(flowKey, "signup");
        const data = check(
          await auth.signUp({
            email,
            password: get("new").value,
            options: { emailRedirectTo: callback },
          }),
        );
        if (data.session) finish();
        else go("verify");
      } else if (route === "reset") {
        sessionStorage.setItem(flowKey, "recovery");
        await sendAgain();
        go("verify");
      } else if (route === "verify") {
        const recovery = sessionStorage.getItem(flowKey) === "recovery";
        const token = [...form.querySelectorAll(".otp input")]
          .map((input) => input.value)
          .join("");
        check(
          await auth.verifyOtp({
            email: sessionStorage.getItem(emailKey),
            token,
            type: recovery ? "recovery" : "signup",
          }),
        );
        if (recovery) {
          sessionStorage.setItem(recoveryKey, "1");
          go("password");
        } else finish();
      } else if (route === "password") {
        if (!sessionStorage.getItem(recoveryKey))
          throw Error(
            "Open your recovery link or verify your recovery code first.",
          );
        const value = get("new").value;
        if (!rules(value).every(Boolean) || value !== get("confirm").value)
          throw Error(
            "Meet the password requirements and enter the same password twice.",
          );
        check(await auth.updateUser({ password: value }));
        finish();
      }
    });
  };
}

const params = new URLSearchParams(location.search);
if (!pilotHosted) {
  sessionStorage.removeItem("uniflyleaf.deletion.oauth");
  sessionStorage.removeItem("uniflyleaf.deletion.error");
}
if (params.has("deletion") && !params.has("code") && !params.has("token_hash")) {
  params.delete("deletion");
  history.replaceState(null, "", location.pathname + (params.size ? "?" + params : "") + location.hash);
}
if (!registrationRetired && (params.has("code") || params.has("token_hash"))) {
  // Remove one-time credentials before any subsequent navigation or request.
  history.replaceState(null, "", location.pathname);
  const exportReturn = !pilotHosted && sessionStorage.getItem("uniflyleaf.export.oauth") === "1"
    && !params.has("token_hash") && params.get("flow") !== "recovery"
    && sessionStorage.getItem(flowKey) !== "recovery";
  if (!exportReturn) sessionStorage.removeItem("uniflyleaf.export.oauth");
  try {
    const recovery = await verifyAuthCallback(
      auth, params, sessionStorage.getItem(flowKey) === "recovery",
    );
    if (exportReturn) {
      sessionStorage.removeItem("uniflyleaf.export.oauth");
      if (recovery || params.has("token_hash")) throw Error("Use Google sign-in from Export My Data.");
      await verifyExportReturn(auth, JSON.parse(sessionStorage.getItem("uniflyleaf.export.pending") || "null"));
      location.replace(new URL("../chat/?export=1", import.meta.url).href);
    } else if (recovery) {
      sessionStorage.setItem(recoveryKey, "1");
      location.replace(pageUrl("password"));
    } else finish();
  } catch (error) {
    if (exportReturn) {
      sessionStorage.removeItem("uniflyleaf.export.oauth");
      sessionStorage.removeItem("uniflyleaf.export.pending");
      sessionStorage.setItem("uniflyleaf.export.error", "Google export verification did not complete for the same account. No file was created. Start again from Export My Data.");
      location.replace(new URL("../chat/?export=1", import.meta.url).href);
    } else {
      sessionStorage.setItem("uniflyleaf.authError", error.message);
      location.replace(pageUrl("reset"));
    }
  }
} else if (!document.body.dataset.page) {
  location.replace(pageUrl(location.hash.slice(1)));
} else if (!registrationRetired) {
  await render();
  const error = sessionStorage.getItem("uniflyleaf.authError");
  if (error) {
    document.querySelector(".status").textContent = error;
    sessionStorage.removeItem("uniflyleaf.authError");
  }
}
