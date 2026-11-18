const path=require('node:path');
const {build}=require('../chat/node_modules/esbuild');
const base=__dirname;
(async()=>{
 for(const [entry,file] of [['scripts/experience.ts','experience.js'],['components/landing-ending.tsx','ending.js']])
  await build({absWorkingDir:base,entryPoints:[entry],bundle:true,minify:true,jsx:'automatic',loader:{'.png':'dataurl'},nodePaths:[path.join(base,'../chat/node_modules')],outfile:'scripts/bundles/'+file,target:'es2022'});
 console.log('Landing refinement bundles built successfully. Chat and backend were not rebuilt.');
})().catch(error=>{console.error(error);process.exitCode=1});
