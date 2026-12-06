const {buildSync}=require('esbuild');
const {mkdtempSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {resolve,join}=require('node:path');
const {spawnSync}=require('node:child_process');
const temp=mkdtempSync(join(tmpdir(),'uniflyleaf-phase2-'));
try{
 const output=join(temp,'ui.test.cjs');
 buildSync({entryPoints:['tests/ui.test.tsx'],bundle:true,platform:'node',format:'cjs',packages:'external',jsx:'automatic',outfile:output});
 const options={stdio:'inherit',env:{...process.env,NODE_PATH:resolve('node_modules')}};
 const ui=spawnSync(process.execPath,['--require',resolve('tests/setup.cjs'),'--test',output],options);
 const database=spawnSync(process.execPath,['--test',resolve('tests/release-safeguards.test.cjs'),resolve('tests/account-deletion-service.test.cjs'),resolve('tests/account-deletion.test.cjs'),resolve('tests/database.test.cjs'),resolve('tests/guest-database.test.cjs'),resolve('tests/guest-retention.test.cjs'),resolve('tests/personal-export.test.cjs'),resolve('tests/multipart-export.test.cjs'),resolve('tests/landing.test.cjs'),resolve('tests/city-demo.test.cjs'),resolve('tests/limited-release-bundle.test.cjs'),resolve('tests/hosted-source-cache.test.cjs')],options);
 process.exitCode=ui.status||database.status||0;
}finally{rmSync(temp,{recursive:true,force:true})}
