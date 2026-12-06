// Both public entry points use the unified university application.
window.accountAction = (intent) => {
  if (intent === "login") location.assign("/demo/?entry=login");
  if (intent === "apply") location.assign("/pilot/apply/");
};
