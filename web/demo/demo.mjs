// Keep earlier demo bookmarks working without passing role flags into real authentication.
const role=new URLSearchParams(location.search).get("role");
if(role==="owner" || role==="student") location.replace("/demo/"+role+"/");
