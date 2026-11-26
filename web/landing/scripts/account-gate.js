// Both public entry points use the unified university application.
window.accountAction = (intent) => {
  if (intent === "login") location.assign("/pilot/login/");
  if (intent === "apply") location.assign("/pilot/apply/");
};
