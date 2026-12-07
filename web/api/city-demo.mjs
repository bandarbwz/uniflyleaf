import {get, put, del} from "@vercel/blob";
import {cityDemo} from "../_server/city-demo-service.mjs";
import {createGroqDemoProvider} from "../_server/city-demo-answer.mjs";
import {nodeHandler} from "../_server/city-demo-node.mjs";

// The project has a dedicated private Blob store for this demo. No City credentials are used.
const token=process.env.BLOB_READ_WRITE_TOKEN;
const store=token ? {
  async get(path,{fresh=false}={}) {
    const result=await get(path,{access:"private",token,useCache:!fresh});
    if (!result || result.statusCode!==200) return null;
    return {stream:result.stream,etag:result.blob.etag,contentType:result.blob.contentType,size:result.blob.size};
  },
  async put(path,body,{contentType,etag,ttlDays}={}) {
    return put(path,body,{access:"private",token,contentType,addRandomSuffix:false,
      allowOverwrite:typeof etag==="string", ...(typeof etag==="string" ? {ifMatch:etag} : {}),
      ...(ttlDays ? {ttlDays}:{}),cacheControlMaxAge:60});
  },
  async remove(path) {return del(path,{token});},
} : null;
const provider=createGroqDemoProvider(process.env.CITY_DEMO_GROQ_API_KEY);
let directory=[];
try { directory=JSON.parse(process.env.CITY_DEMO_FOIT_DIRECTORY||"[]"); } catch {}
export default nodeHandler(cityDemo(store,{provider,directory}));
