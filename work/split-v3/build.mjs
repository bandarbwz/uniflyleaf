import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { Workbook } from '@oai/artifact-tool';

// Metadata-only constrained group stratification. No feature fitting or models.
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const inputPath='data/processed/student_inquiries_core_v3.csv';
const reviewPath='data/review/record_review_v3.csv';
const bytes=await fs.readFile(inputPath), reviewBytes=await fs.readFile(reviewPath);
assert.equal(hash(bytes),'62741f4c5d41f71de1bf22fff94c95b417b1a266765ac580b265001a376ead8c');
assert.equal(hash(reviewBytes),'74c636461ba452a4d5dc3edcbcb25eac665f36540d9cddaaa58008197a19563d');
async function read(bytes,range){const b=await Workbook.fromCSV(bytes.toString('utf8'),{sheetName:'Input'});return b.worksheets.getItem('Input').getRange(range).values.map(r=>r.map(String));}
const data=await read(bytes,'A1:D1058'), audit=await read(reviewBytes,'A1:O1081');
const header=data.shift();assert.deepEqual(header,['id','question','category','source_section']);
const ah=audit.shift();
const meta=new Map(audit.map(r=>[r[0],Object.fromEntries(ah.map((h,i)=>[h,r[i]]))]));
const labels=[...new Set(data.map(r=>r[2]))].sort();
const names=[...new Set(data.map(r=>meta.get(r[0]).split_group))].sort();
const sizes=names.map(()=>Array(labels.length).fill(0));
for(const r of data){assert.equal(meta.get(r[0]).experiment_role,'core');sizes[names.indexOf(meta.get(r[0]).split_group)][labels.indexOf(r[2])]++;}
const totals=labels.map((_,c)=>sizes.reduce((n,g)=>n+g[c],0));
const groupTotals=labels.map((_,c)=>sizes.filter(g=>g[c]>0).length);
let state=42;
function random(){state^=state<<13;state^=state>>>17;state^=state<<5;return(state>>>0)/4294967296;}
const target=0.2;
function counts(set){const rows=labels.map(()=>0),groups=labels.map(()=>0);for(let i=0;i<names.length;i++)if(set[i])for(let c=0;c<labels.length;c++){rows[c]+=sizes[i][c];groups[c]+=Number(sizes[i][c]>0);}return {rows,groups};}
function score({rows,groups}){
 let s=2*(rows.reduce((a,b)=>a+b,0)/data.length-target)**2;
 for(let c=0;c<labels.length;c++){
  s+=(rows[c]/totals[c]-target)**2;
  s+=100*Math.max(0,1-groups[c])+100*Math.max(0,2-(groupTotals[c]-groups[c]));
 }
 return s;
}
function flipCounts(count,i,sign){return {rows:count.rows.map((n,c)=>n+sign*sizes[i][c]),groups:count.groups.map((n,c)=>n+sign*Number(sizes[i][c]>0))};}
let best=null;
// Fixed budget; picks by class/group counts only, never text or model results.
for(let restart=0;restart<128;restart++){
 let set=names.map(()=>random()<target),ct=counts(set),cost=score(ct);
 for(let step=0;step<60;step++){
  let candidate=null,nextCost=cost;
  for(let i=0;i<names.length;i++){
   const q=flipCounts(ct,i,set[i]?-1:1),s=score(q);
   if(s<nextCost-1e-12){nextCost=s;candidate={indices:[i],q};}
  }
  for(let trial=0;trial<400;trial++){
   const i=Math.floor(random()*names.length),j=Math.floor(random()*names.length);
   if(set[i]===set[j])continue;
   const q=flipCounts(flipCounts(ct,i,set[i]?-1:1),j,set[j]?-1:1),s=score(q);
   if(s<nextCost-1e-12){nextCost=s;candidate={indices:[i,j],q};}
  }
  if(!candidate)break;
  for(const i of candidate.indices)set[i]=!set[i];ct=candidate.q;cost=nextCost;
 }
 if(!best||cost<best.cost-1e-12)best={set:[...set],ct,cost};
}
assert.ok(best.ct.groups.every((n,c)=>n>=1&&groupTotals[c]-n>=2));
const testGroups=new Set(names.filter((_,i)=>best.set[i]));
const partition=r=>testGroups.has(meta.get(r[0]).split_group)?'test':'train';
const train=data.filter(r=>partition(r)==='train'),test=data.filter(r=>partition(r)==='test');
const manifest=data.map(r=>[r[0],r[2],meta.get(r[0]).split_group,partition(r)]);
const outputDir='data/splits/v3';
async function writeFrozen(path,content){try{assert.equal(await fs.readFile(path,'utf8'),content,`Refusing changed frozen output ${path}`);}catch(e){if(e.code!=='ENOENT')throw e;await fs.writeFile(path,content,{flag:'wx'});}}
const outputHashes={};
for(const[name,heads,rows]of [['train.csv',header,train],['test.csv',header,test],['manifest.csv',['id','category','split_group','partition'],manifest]]){
 const b=Workbook.create(),s=b.worksheets.add('Data'),range=`A1:D${rows.length+1}`;s.getRange(range).values=[heads,...rows];b.recalculate();
 const csv=s.getRange(range).values.map(r=>r.map(x=>{const t=String(x??'');return /[",\r\n]/.test(t)?`"${t.replace(/"/g,'""')}"`:t;}).join(',')).join('\r\n')+'\r\n';
 await writeFrozen(`${outputDir}/${name}`,csv);outputHashes[name]=hash(csv);
}
const report={
 version:'core-v3-holdout-1',seed:42,algorithm:'Metadata-only constrained group stratification; seeded multistart local search',
 rng:'xorshift32',restarts:128,max_steps_per_restart:60,random_swap_candidates_per_step:400,
 objective:'Sum over classes of (test fraction - 0.2)^2 + 2*(overall test fraction - 0.2)^2; penalty 100 per missing test group or shortfall below two train groups per class.',
 optimisation_uses:['category counts','split_group membership'],optimisation_does_not_use:['question text','model performance'],
 global_optimum_claimed:false,target_test_fraction:target,actual_test_fraction:test.length/data.length,
 rows:{total:data.length,train:train.length,test:test.length},groups:{total:names.length,train:names.length-testGroups.size,test:testGroups.size},
 categories:labels.length,objective_value:best.cost,
 class_distribution:labels.map((category,c)=>({category,total:totals[c],train:totals[c]-best.ct.rows[c],test:best.ct.rows[c],test_fraction:best.ct.rows[c]/totals[c],train_groups:groupTotals[c]-best.ct.groups[c],test_groups:best.ct.groups[c]})),
 input_sha256:hash(bytes),review_sha256:hash(reviewBytes),builder_sha256:hash(await fs.readFile('work/split-v3/build.mjs')),output_sha256:outputHashes,
 frozen:true,training_performed:false,validation_folds_assigned:false,
};
await writeFrozen(`${outputDir}/split-summary.json`,JSON.stringify(report,null,2)+'\n');
assert.equal(hash(await fs.readFile(inputPath)),hash(bytes));
assert.equal(hash(await fs.readFile(reviewPath)),hash(reviewBytes));
console.log(JSON.stringify(report,null,2));
