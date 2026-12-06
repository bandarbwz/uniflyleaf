import {createDemoPilot} from "./workspace-adapter.mjs";

const role=location.pathname.match(/^\/demo\/(owner|student)\/?$/)?.[1];
if(role){
  Object.defineProperty(window,"uniflyleafDemoPilot",{
    value:Object.freeze(createDemoPilot({role})),writable:false,configurable:false,
  });
  await import("/pilot/pilot.js");
}else{
  document.getElementById("pilot-root").textContent="Choose an Owner or Student demo from the demo page.";
}
