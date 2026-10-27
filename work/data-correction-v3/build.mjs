import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { Workbook } from '@oai/artifact-tool';
import { families, edits, issues, auxiliary } from './review-spec.mjs';

const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const inputPath='data/processed/student_inquiries_v2.csv';
const input=await fs.readFile(inputPath);
assert.equal(hash(input),'97dd863990a26260f00c69303728819bd909d9c5e7065fb4e9679a597af16e03');
const wb=await Workbook.fromCSV(input.toString('utf8'),{sheetName:'Input'});
const headers=['id','question','category','source_section'];
const matrix=wb.worksheets.getItem('Input').getRange('A1:D1081').values;
assert.deepEqual(matrix[0],headers);
const rows=matrix.slice(1).map(r=>Object.fromEntries(headers.map((h,i)=>[h,String(r[i])])));
const byId=new Map(rows.map(r=>[Number(r.id),r]));
const sourceFile='references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf';
const expand=s=>s.split(',').filter(Boolean).flatMap(t=>{const[a,b=a]=t.split('-').map(Number);return Array.from({length:b-a+1},(_,i)=>a+i);});
const groupById=new Map();
families.forEach(([topic,pages,section,ids],i)=>{
 for(const id of expand(ids)) {
  assert.ok(byId.has(id));assert.ok(!groupById.has(id),`Duplicate group mapping ${id}`);
  groupById.set(id,{id:`F${String(i+1).padStart(3,'0')}`,topic,pages,section});
 }
});
assert.equal(groupById.size,rows.length);
const ledger=[];
function change(id,field,value,reason,rule) {
 const r=byId.get(id);assert.ok(r);
 if(r[field]===value)return;
 ledger.push([String(id),'edit',field,r[field],value,reason,sourceFile,groupById.get(id).pages,rule,'2026-10-27']);r[field]=value;
}
for(const [id,field,value,reason]of edits)change(id,field,value,reason,field==='category'?'L06':'Q04');
for(const r of rows)change(Number(r.id),'source_section',groupById.get(Number(r.id)).section,
 'Replace inherited/coarse metadata with the reviewed handbook section(s). Exact pages and answerability are in record_review_v3.csv.','S03');
assert.equal(new Set(rows.map(r=>r.question.trim().toLowerCase())).size,1080,'Exact duplicate introduced');
const aux=new Set(expand(auxiliary));
const flags=new Map(rows.map(r=>[Number(r.id),[]]));
for(const[ids,status,note]of issues)for(const id of expand(ids)){assert.ok(byId.has(id));flags.get(id).push({status,note});}

// Conservative split constraints: distinct source families can share a split
// group where they ask about the same underlying procedure across sections.
const parent=new Map(families.map((_,i)=>{const k=`F${String(i+1).padStart(3,'0')}`;return[k,k];}));
function root(k){while(parent.get(k)!==k)k=parent.get(k);return k;}
function joinIds(a,b){const x=root(groupById.get(a).id),y=root(groupById.get(b).id);if(x!==y)parent.set(y,x);}
joinIds(546,833); // Programme-change transfer in academic versus financial sections.
joinIds(838,851); // Near-identical transfer/exemption application templates and recipient.

// Lexical screen is diagnostic only. It does not assign semantic equivalence.
const stop=new Set('a an the is are was were be been do does did can could will would should must has have had i my me we our you your it its to of for in on at by with from and or as if that this there what which how when where who why'.split(' '));
const tokens=q=>new Set((q.toLowerCase().match(/[a-z]+(?:[-+](?![a-z]))?|\d+(?:\.\d+)?%?/g)||[]).filter(t=>!stop.has(t)));
const ts=rows.map(r=>tokens(r.question));
const screen=[];
for(let a=0;a<rows.length;a++)for(let b=a+1;b<rows.length;b++){
 const ra=rows[a],rb=rows[b],ga=groupById.get(Number(ra.id)),gb=groupById.get(Number(rb.id));
 if(root(ga.id)===root(gb.id)||aux.has(Number(ra.id))||aux.has(Number(rb.id)))continue;
 const intersection=[...ts[a]].filter(t=>ts[b].has(t)).length;
 const score=intersection/(ts[a].size+ts[b].size-intersection);
 if(score>=0.65)screen.push({a:ra.id,b:rb.id,score:+score.toFixed(3),qa:ra.question,qb:rb.question,fa:ga.topic,fb:gb.topic});
}
screen.sort((a,b)=>b.score-a.score);
if(process.argv.includes('--audit-only')){console.log(JSON.stringify({pairs:screen,edits:ledger.length,core:1080-aux.size},null,2));process.exit(0);}
const pairDecisions = {
 '64:71':'Admission criteria versus the authority governing them; distinct requested facts.',
 '486:522':'When to submit versus where to submit; different facts. Preserve interrogatives.',
 '852:859':'Application recipient versus required supporting documents; different facts.',
 '10:15':'Whole semester duration versus the break component; not equivalent.',
 '23:27':'Whole semester duration versus the break component; not equivalent.',
 '221:222':'End of standard window versus permission/conditions for an exception after it.',
 '35:58':'Total duration including the break versus break duration alone.',
 '36:59':'Total duration including the break versus break duration alone.',
 '37:60':'Total duration including the break versus break duration alone.',
 '607:647':'Purpose of the pass versus the requirement to apply for renewal.',
 '604:605':'Renewal procedure versus definition/purpose of the pass.',
 '894:895':'Processing fee at application versus separate exemption fee after approval.',
 '995:997':'Guilty versus not-guilty plea; negation changes the procedure.'
};
assert.deepEqual(new Set(screen.map(p=>`${p.a}:${p.b}`)),new Set(Object.keys(pairDecisions)), 'New cross-group candidate requires explicit review');
for(const pair of screen){pair.disposition='keep_distinct';pair.reason=pairDecisions[`${pair.a}:${pair.b}`];}

const review=rows.map(r=>{
 const id=Number(r.id),g=groupById.get(id),f=flags.get(id);
 return[r.id,r.question,r.category,g.id,root(g.id),g.topic,aux.has(id)?'auxiliary_excluded_from_core':'core',
  'label_reviewed',f.length?[...new Set(f.map(x=>x.status))].join(';'):'supported_in_supplied_handbook',
  f.length?f.map(x=>x.note).join(' | '):'Use the named handbook passage and its conditions; do not infer omitted exceptions.',
  sourceFile,g.pages,g.section,'v5.10122025; current applicability not verified','2026-10-27'];
});
const summaries=families.map(([topic,pages,section,ids],i)=>{
 const members=expand(ids),core=members.filter(id=>!aux.has(id));
 const gid=groupById.get(members[0]).id;
 return[gid,root(gid),topic,members.join(';'),String(members.length),String(core.length),
 [...new Set(members.map(id=>byId.get(id).category))].join(';'),sourceFile,pages,section,
 'Shared source proposition or parameterised question template; all core members stay on the same side of every split.'];
});
const core=rows.filter(r=>!aux.has(Number(r.id)));
assert.ok(core.length>=1000);
const csvOutputs=[
 ['data/processed/student_inquiries_v3.csv',headers,rows.map(r=>headers.map(h=>r[h]))],
 ['data/processed/student_inquiries_core_v3.csv',headers,core.map(r=>headers.map(h=>r[h]))],
 ['data/review/corrections_v3.csv',['original_id','action','field','old_value','new_value','reason','source_file','source_page','rule_id','approval_date'],ledger],
 ['data/review/record_review_v3.csv',['id','question','category','family_id','split_group','family_topic','experiment_role','label_status','answerability_status','answer_handling','source_file','source_page','source_section','source_applicability','review_date'],review],
 ['data/review/semantic_groups_v3.csv',['family_id','split_group','topic','record_ids','record_count','core_count','categories','source_file','source_page','source_section','group_rule'],summaries]
];
function col(n){let s='';while(n){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26);}return s;}
for(const[path,head,data]of csvOutputs){
 const book=Workbook.create(),sheet=book.worksheets.add('Data');
 const range=`A1:${col(head.length)}${data.length+1}`;sheet.getRange(range).values=[head,...data];book.recalculate();
 const csv=sheet.getRange(range).values.map(r=>r.map(x=>{const s=x==null?'':String(x);return /[",\r\n]/.test(s)?`"${s.replace(/"/g,'""')}"`:s;}).join(',')).join('\r\n')+'\r\n';
 try{assert.equal(await fs.readFile(path,'utf8'),csv,`Refusing differing overwrite: ${path}`);}catch(e){if(e.code!=='ENOENT')throw e;await fs.writeFile(path,csv,{flag:'wx'});}
}
await fs.writeFile('work/data-correction-v3/lexical-screen.json',JSON.stringify(screen,null,2)+'\n');
assert.equal(hash(await fs.readFile(inputPath)),hash(input));
console.log(JSON.stringify({reviewed:rows.length,core:core.length,auxiliary:aux.size,families:families.length,fieldEdits:ledger.length,flaggedRecords:review.filter(r=>r[8]!=='supported_in_supplied_handbook').length}));
