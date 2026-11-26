import {accessToken, identity, signOut} from "./pilot-hosted-session.js";

// Only the hosted bundle entry installs this adapter. The local launcher
// continues using its separately isolated synthetic session store.
Object.defineProperty(window, "uniflyleafHostedPilot", {
  value: Object.freeze({accessToken, identity, signOut}), writable: false, configurable: false,
});
await import("/pilot/pilot.js");
