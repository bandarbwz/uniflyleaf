const paths = {
  signin: "sign-in/",
  signup: "sign-up/",
  reset: "reset-password/",
  verify: "verify-email/",
  password: "create-new-password/",
};
export function pageUrl(key) {
  return new URL(Object.hasOwn(paths, key) ? paths[key] : paths.signin, import.meta.url).href;
}
