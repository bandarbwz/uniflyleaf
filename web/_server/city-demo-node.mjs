import {Readable} from "node:stream";
import {pipeline} from "node:stream/promises";

// Vercel's standalone Node runtime passes an IncomingMessage with a relative URL.
export function nodeHandler(webHandler) {
  return async function handle(request,response) {
    if (request instanceof Request) return webHandler(request);
    try {
      const host=request.headers.host;
      if (typeof host!=="string" || !/^[a-z0-9.-]+(?::[0-9]{1,5})?$/i.test(host)) {
        response.statusCode=400;
        response.end("Invalid host.");
        return;
      }
      const scheme=request.headers["x-forwarded-proto"]==="http" ? "http" : "https";
      const url=new URL(request.url,scheme+"://"+host);
      const headers=new Headers();
      for (const key of ["origin","content-type","content-length"]) {
        const value=request.headers[key];
        if (typeof value==="string") headers.set(key,value);
      }
      const method=request.method;
      const body=method==="POST" ? request.body : null;
      const incoming=new Request(url,{method,headers,...(method==="POST" ? {
        body:body==null ? Readable.toWeb(request) : typeof body==="string" || Buffer.isBuffer(body) ? body : JSON.stringify(body),
        duplex:"half",
      } : {})});
      const result=await webHandler(incoming);
      response.statusCode=result.status;
      for (const [name,value] of result.headers) response.setHeader(name,value);
      if (!result.body) response.end();
      else await pipeline(Readable.fromWeb(result.body),response);
    } catch {
      if (!response.headersSent) {
        response.statusCode=500;
        response.setHeader("Cache-Control","no-store");
        response.setHeader("Content-Type","application/json");
        response.removeHeader("Content-Length");
        response.end('{"error":"Unable to open the shared demo."}');
      }
    }
  };
}
