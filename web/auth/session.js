import { createClient } from "./vendor/supabase.js";
import deployment from "./deployment-config.js";
import {validateRuntimeConfig,guardAuthRedirects,verifyStagingBackend} from "./runtime-config.js";
const config=validateRuntimeConfig(deployment,location.origin);
await verifyStagingBackend(config);
export const authStorageKey=config.storageKey;

const remember = "uniflyleaf.remember";
const storage = {
  getItem(key) {
    return sessionStorage.getItem(key) ?? localStorage.getItem(key);
  },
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
const client=createClient(config.supabaseUrl,config.publishableKey,
 {auth:{storage,storageKey:config.storageKey,flowType:"pkce",detectSessionInUrl:false}});
export const auth=guardAuthRedirects(client.auth,config);
export function destination() {
  return new URL(sessionStorage.getItem("uniflyleaf.intent") === "request"
    ? "../landing/#request"
    : "../chat/", import.meta.url).href;
}
export async function signedIn() {
  const {
    data: { session },
  } = await auth.getSession();
  if (!session) return false;
  const { data, error } = await auth.getUser();
  if (error && error.status !== 401 && error.status !== 403) throw error;
  return Boolean(data.user && !data.user.is_anonymous);
}
