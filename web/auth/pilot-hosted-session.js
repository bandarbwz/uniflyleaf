import {createClient} from "./vendor/supabase.js";

const workspaceStorage = "uniflyleaf.pilot.hosted";
const remember = workspaceStorage + ".remember";
const pending = workspaceStorage + ".destination";

export function validateHostedPilotConfig(value, expectedOrigin) {
  if (!value || Object.keys(value).sort().join() !== "environment,origin,project_ref,publishable_key,supabase_url" ||
      !["production", "staging"].includes(value.environment) || typeof value.origin !== "string" ||
      value.origin !== expectedOrigin || !/^https:\/\/[a-z0-9.-]+$/.test(expectedOrigin) ||
      !/^[a-z0-9]{20}$/.test(value.project_ref) ||
      value.supabase_url !== `https://${value.project_ref}.supabase.co` ||
      typeof value.publishable_key !== "string" || value.publishable_key.length > 4096) {
    throw new Error("Hosted university authentication is unavailable.");
  }
  if (!/^sb_publishable_[A-Za-z0-9_-]{10,}$/.test(value.publishable_key)) {
    try {
      if (!/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value.publishable_key)) throw Error();
      const claims = JSON.parse(atob(value.publishable_key.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      if (claims.role !== "anon" || claims.ref !== value.project_ref) throw Error();
    } catch {
      throw new Error("Hosted university authentication is unavailable.");
    }
  }
  return value;
}

export const callbackUrl = () => new URL("/pilot/login/", location.origin).href;

const storage = {
  getItem: key => sessionStorage.getItem(key) ?? localStorage.getItem(key),
  setItem(key, value) {
    const persistent = localStorage.getItem(remember) === "yes";
    (persistent ? sessionStorage : localStorage).removeItem(key);
    (persistent ? localStorage : sessionStorage).setItem(key, value);
  },
  removeItem(key) {
    sessionStorage.removeItem(key);
    localStorage.removeItem(key);
  },
};

export function rememberSession(enabled) {
  localStorage.setItem(remember, enabled ? "yes" : "no");
}

export function destination() {
  const requested = sessionStorage.getItem(pending);
  sessionStorage.removeItem(pending);
  return requested === "join" ? "/pilot/join/" : "/pilot/access/";
}

let authPromise;
export function hostedAuth() {
  return authPromise ??= (async () => {
    const response = await fetch("/api/pilot/hosted-config", {
      headers: {"X-UniFlyleaf-Site-Origin": location.origin}, cache: "no-store",
      credentials: "omit", redirect: "error", signal: AbortSignal.timeout(7000),
    });
    if (!response.ok) throw new Error("Hosted university authentication is unavailable.");
    const config = validateHostedPilotConfig(await response.json(), location.origin);
    const client = createClient(config.supabase_url, config.publishable_key, {
      auth: {storage, storageKey: `sb-${config.project_ref}-pilot-auth-token`,
        flowType: "pkce", detectSessionInUrl: false},
    });
    // Keep OAuth, email and recovery redirect targets in this application.
    const auth = client.auth;
    for (const [method, get] of [["signInWithOAuth", args => args.options?.redirectTo],
      ["signUp", args => args.options?.emailRedirectTo], ["resend", args => args.options?.emailRedirectTo],
      ["resetPasswordForEmail", (_email, opts) => opts?.redirectTo]]) {
      const original = auth[method].bind(auth);
      auth[method] = (...args) => {
        const target = get(...args), canonical = callbackUrl();
        if (target !== canonical && target !== canonical + "?flow=recovery") {
          throw new Error("This authentication redirect is unavailable.");
        }
        return original(...args);
      };
    }
    return auth;
  })();
}

let verifiedUser = null;
export async function identity() {
  const auth = await hostedAuth();
  const {data: {session}, error} = await auth.getSession();
  if (error || !session) return null;
  const {data: {user}, error: userError} = await auth.getUser(session.access_token);
  if (userError || !user || user.is_anonymous || user.id !== session.user.id) return null;
  verifiedUser = user.id;
  return {token: session.access_token, name: user.email?.split("@")[0] || "University account"};
}

export async function accessToken() {
  const auth = await hostedAuth();
  const {data: {session}, error} = await auth.getSession();
  if (error || !session || !verifiedUser || session.user.id !== verifiedUser || session.user.is_anonymous) {
    return null;
  }
  return session.access_token;
}

export async function signOut() {
  verifiedUser = null;
  const auth = await hostedAuth();
  await auth.signOut({scope: "local"});
}

export function rememberDestination(query) {
  if (new URLSearchParams(query).get("next") === "join") sessionStorage.setItem(pending, "join");
}
