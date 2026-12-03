const paths = {
  signin: "sign-in/",
  signup: "sign-up/",
  reset: "reset-password/",
  verify: "verify-email/",
  password: "create-new-password/",
};
const pilotPaths = {signin:"login", signup:"register", reset:"recover", verify:"verify-registration", password:"reset-password"};

export function pageUrl(key) {
  if (typeof document !== "undefined" && document.body.dataset.pilotHosted === "true") {
    return new URL("/pilot/" + (Object.hasOwn(pilotPaths, key) ? pilotPaths[key] : pilotPaths.signin) + "/", location.origin).href;
  }
  return new URL(Object.hasOwn(paths, key) ? paths[key] : paths.signin, import.meta.url).href;
}
