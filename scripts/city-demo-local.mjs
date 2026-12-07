import {createServer} from "node:http";
import {Readable} from "node:stream";
import {randomUUID} from "node:crypto";
import {readFile} from "node:fs/promises";
import {createGroqDemoProvider} from "../web/_server/city-demo-answer.mjs";
import {cityDemo} from "../web/_server/city-demo-service.mjs";

const objects=new Map();
const manifestPath=process.argv[2];
const provider=createGroqDemoProvider(process.env.CITY_DEMO_GROQ_API_KEY);
const directoryPath=process.env.CITY_DEMO_FOIT_PATH;
const directory=directoryPath?JSON.parse(await readFile(directoryPath,"utf8")):[];
const demo=cityDemo({
  async get(path) {
    const item=objects.get(path);
    if (!item || item.expires<Date.now()) return null;
    return {stream:new Response(item.body).body,etag:item.etag,contentType:item.contentType,size:item.body.length};
  },
  async put(path,value,{contentType,etag,ttlDays=7}={}) {
    const old=objects.get(path), expected=typeof etag==="string";
    if ((expected && old?.etag!==etag) || (!expected && old && old.expires>Date.now())) {
      throw Object.assign(Error("record changed"),{conflict:true});
    }
    objects.set(path,{body:Buffer.from(value),etag:randomUUID(),contentType,expires:Date.now()+ttlDays*86_400_000});
  },
  async remove(path) {objects.delete(path);}
},{provider,directory,loadSeeds:async()=>manifestPath?JSON.parse(await readFile(manifestPath,"utf8")):[]});

const server=createServer(async (req,res)=>{
  try {
    const host=String(req.headers.host);
    if (!/^(?:localhost|127\.0\.0\.1):[0-9]{1,5}$/.test(host)) {res.writeHead(400);res.end();return;}
    const method=req.method;
    const result=await demo(new Request("http://"+host+req.url,{method,headers:req.headers,
      ...(method==="POST" ? {body:Readable.toWeb(req),duplex:"half"} : {})}));
    res.writeHead(result.status,Object.fromEntries(result.headers));
    if (result.body) Readable.fromWeb(result.body).pipe(res);
    else res.end();
  } catch {
    res.writeHead(500);res.end();
  }
});
server.listen(0,"127.0.0.1",()=>console.log(server.address().port));
