// Login and university applications use the unified pilot account routes.
window.accountAction = (intent) => {
  if (intent === "login") location.assign("/pilot/login/");
  if (intent === "apply") location.assign("/pilot/apply/");
};
