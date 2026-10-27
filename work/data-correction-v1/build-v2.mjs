import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import { Workbook } from '@oai/artifact-tool';

// Approved second correction batch. Never modifies the original or version 1.
const hash = x => crypto.createHash('sha256').update(x).digest('hex');
const input = await fs.readFile('data/processed/student_inquiries_v1.csv');
assert.equal(hash(input), 'e4d7918dd96753b8398b267871bdddcf79eb6399016180a194a74e4b68e9d4cd');
const source = await Workbook.fromCSV(input.toString('utf8'), {sheetName:'Input'});
const matrix = source.worksheets.getItem('Input').getRange('A1:D1081').values;
const headers = ['id','question','category','source_section'];
assert.deepEqual(matrix[0], headers);
const rows = matrix.slice(1).map(r => Object.fromEntries(headers.map((h,i)=>[h,String(r[i])])));
const byId = new Map(rows.map(r=>[Number(r.id),r]));
const ledger = [];
const sourceFile = 'references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf';
function edit(id,field,value,reason,page,rule) {
  const row=byId.get(id);
  assert.ok(row); assert.notEqual(row[field],value);
  ledger.push([String(id),'edit',field,row[field],value,'',reason,sourceFile,String(page),rule,'2026-10-27']);
  row[field]=value;
}
const visaIds=[376,377,379,380,381,382,383,385,389,390,392,414,415,416,417,420,421];
for(const id of visaIds) {
  assert.equal(byId.get(id).category,'Attendance');
  edit(id,'category','Visa / Student Pass','Primary intent is student-pass conditions or renewal; not standalone class attendance.','17–18','L01');
}
const feeIds=[938,939,940,941,942,944,946,947,948,949,950,951,952,953,954,955,956,957,958,959,960];
for(const id of feeIds) {
  assert.equal(byId.get(id).category,'Withdrawal');
  edit(id,'category','Fees & Payment','Primary intent is refund eligibility, calculation, or application. This does not resolve financial-policy ambiguities.',id<=944?'28':'30','L04');
}
assert.equal(byId.get(616).category,'Visa / Student Pass');
edit(616,'category','Grading','Undergraduate CGPA below 2.00 concerns academic standing. Student-pass renewal uses GPA in its separate passage.',11,'L05');
edit(616,'source_section','Academic Standing','Align section metadata with the clarified undergraduate academic-standing question.',11,'S02');
const questions=[
 [347,'How many credit hours can an undergraduate student on academic probation register for?',11],
 [348,'Which grades are undergraduate probation students advised to repeat to improve their CGPA?',11],
 [420,'What conditions should I monitor, besides the expiry date, while holding a Student Pass?',17],
 [424,'What does the undergraduate assessment policy say about sitting final examinations?',8],
 [547,'When changing programme, will transferred relevant grades count toward my GPA?',16],
 [548,'When changing programme, will transferred relevant grades count toward my CGPA?',16],
 [550,'When I change programme, is School approval required to transfer relevant grades?',16],
 [616,'What happens if my undergraduate CGPA is below 2.00?',11],
 [617,'How can unsatisfactory academic progress affect my Student Pass renewal?','17–18'],
 [658,'Does the handbook require satisfactory attendance while holding a Student Pass?',17],
 [659,'Does the handbook require satisfactory academic progress while holding a Student Pass?',17],
 [660,'Does the handbook require enrolment in a registered course while holding a Student Pass?',17],
 [789,'Do exempted courses transferred from another institution receive grades under the academic credit transfer policy?',14],
 [790,'Do courses transferred from another institution affect CGPA under the academic credit transfer policy?',14],
 [858,'Is the RM50 processing fee per subject for credit exemption refundable?',35],
 [863,'Can a diploma be submitted as the qualification document for credit exemption?',35],
 [864,'Can a degree be submitted as the qualification document for credit exemption?',35],
 [866,'Why is the marking system requested for a credit exemption application?',35],
 [867,'For credit exemption, must I submit one copy of the related certificate, diploma, or degree?',35]
];
for(const [id,q,page] of questions) edit(id,'question',q,
 id===866?'Clarify credit-exemption context only. The source lists the document but does not explain the reason; answerability remains flagged.':'Make the programme, procedure, study level, or policy scope explicit without adding an answer.',page,'Q03');
assert.equal(ledger.length,59);
assert.equal(new Set(ledger.map(r=>r[0])).size,56);
assert.equal(new Set(rows.map(r=>r.question.trim().toLowerCase())).size,1080);
ledger.sort((a,b)=>Number(a[0])-Number(b[0])||a[2].localeCompare(b[2]));

// These are partial review families, not final split-group assignments.
const families=[
 ['P01','10;11;16;35','January semester duration','same_fact_candidate','Check additional variants before assigning the final split group.','5'],
 ['P02','490;508;510;531;542','Maximum consecutive deferred semesters','same_fact_candidate','Retain variants; distinguish consecutive maximum from total maximum.','6;16'],
 ['P03','561;562;566;582','New application when an international student changes programme','context_review','562 still needs programme-change context; no additional rewrite authorized in this batch.','16'],
 ['P04','548;555;574;588','Programme-change grade transfer and CGPA','scope_review','Preserve School-approval conditions; GPA and CGPA questions are not interchangeable.','16'],
 ['P05','782;783','Graduation application dates','same_fact_candidate','Check full graduation-application section and other variants before grouping.','19'],
 ['P06','798;801','Vertical credit transfer maximum','scope_review','Diploma-to-bachelor versus generic vertical transfer requires scope review.','15'],
 ['P07','870;871;897','Unpaid exemption fee and transcript adjustment','same_fact_candidate','Retain questions; keep shared-rule variants together after full review.','35'],
 ['P08','878;879;899','Enrolment before exemption outcome and refund consequences','shared_rule_candidate','Different focuses on the same rule; do not delete as exact duplicates.','35'],
 ['P09','264;941','Refund calculation and credit hours','cross_category_candidate_in_v1','Now both Fees & Payment; verify the entire refund family.','28'],
 ['P10','379;380;624','Attendance and student-pass renewal','cross_category_candidate_in_v1','Now Visa / Student Pass; extend review to related renewal questions.','18'],
 ['P11','218;340','Subject withdrawal versus W grade status','boundary_review','Procedure and grade definition may be distinct intents; keep labels pending review.','7;11;13'],
 ['P12','314;315;316;317;318;319;320;321;322;323;324;325;326;327;328;329;330;331','Letter-grade table templates','template_review','Preserve plus/minus signs and numerical values; never collapse using punctuation removal.','9–10']
];
const reviewRows=families.map(([key,ids,topic,status,note,page])=>[key,ids,topic,status,note,sourceFile,page,'Partial; not final split groups',ids.split(';').map(id=>`${id}: ${byId.get(Number(id)).question}`).join(' | ')]);
const cases=[
 ['64','unsupported_detail','Programme-specific entry thresholds are not supplied by the general admission passage.','5','Refer to programme-specific official requirements.'],
 ['287','unsupported_detail','The IEP fee passage refers to a separate fee structure rather than giving the exact amount.','33','Do not invent a fee amount.'],
 ['511','unsupported_detail','Consecutive and total deferment maxima do not establish a complete repeat-deferment procedure.','6;16','Request authoritative procedure details.'],
 ['564','unsupported_reason','Programme change requires a new application and visa reapplication; the reason is not explained.','16','State the requirement only; do not invent its rationale.'],
 ['725','unsupported_detail','Minimum credits are programme-specific; no universal numerical graduation total is given.','18','Ask which programme and obtain its approved requirements.'],
 ['865;866','unsupported_reason','Syllabus and marking-system documents are listed; their rationale is not explained.','35','866 context is corrected, but its why-question remains unsupported.'],
 ['205;206;207;215;216;217;243;342','unresolved_source_difference','Subject withdrawal timing differs between first-week and fourth-week passages.','7;11;13','Do not select a universal deadline without clarification.'],
 ['','unresolved_source_difference','Academic deferment wording and financial deferment timing differ.','6;16;34','Clarify scope and applicability before answering a deadline question.'],
 ['789;790;833','scope_review','External academic transfer has no grades/CGPA effect; financial transfer wording describes a different context.','14;36','789/790 now specify external academic scope; preserve 833 financial scope.'],
 ['254;256','label_context_review','Maximum-study-duration questions may concern financial consequences or academic termination.','28','Review intent; no additional relabeling in this batch.'],
 ['562','needs_context','New-application wording needs explicit programme-change context.','16','Propose a separate correction; not changed in v2.'],
 ['384','unsupported_detail','Student-pass conditions do not themselves describe the university attendance-monitoring process.','16–17','Do not invent the monitoring method.'],
 ['375','needs_context','Poor attendance for international students may concern attendance or visa consequences.','16–18','Clarify the primary intent before final labeling.'],
 ['265;267;938;939;940;941;942;944','unresolved_source_wording','Clause 1.9 refund wording is unclear; the category change is not an interpretation of refund entitlement.','28','Keep calculation labels separate from policy interpretation.'],
 ['946;947;948;949;950;951;952;953;954;955;956;957;958;959;960','policy_scope_review','Refund tables and exceptional/discretionary provisions require scope review before practical advice.','30–32','Do not infer automatic entitlement from a correct Fees & Payment label.']
];
const answerRows=cases.map(([ids,status,issue,page,next],i)=>[`A${String(i+1).padStart(2,'0')}`,ids,status,issue,sourceFile,page,next,'Open; partial answerability review']);
async function saveCsv(file,heads,data) {
 const wb=Workbook.create(); const s=wb.worksheets.add('Data');
 const col=n=>{let v='';while(n){n--;v=String.fromCharCode(65+n%26)+v;n=Math.floor(n/26);}return v;};
 const range=`A1:${col(heads.length)}${data.length+1}`;
 s.getRange(range).values=[heads,...data]; wb.recalculate();
 const csv=s.getRange(range).values.map(r=>r.map(x=>{const t=x==null?'':String(x);return /[",\r\n]/.test(t)?`"${t.replace(/"/g,'""')}"`:t;}).join(',')).join('\r\n')+'\r\n';
 await fs.writeFile(file,csv,{flag:'wx'});
}
await saveCsv('data/processed/student_inquiries_v2.csv',headers,rows.map(r=>headers.map(h=>r[h])));
await saveCsv('data/review/corrections_v2.csv',['original_id','action','field','old_value','new_value','retained_id','reason','source_file','source_page','rule_id','approval_date'],ledger);
await saveCsv('data/review/paraphrase_review_v2.csv',['candidate_id','record_ids','topic','status','review_note','source_file','source_page','coverage','questions'],reviewRows);
await saveCsv('data/review/answerability_review_v2.csv',['case_id','record_ids','status','issue','source_file','source_page','required_handling','coverage'],answerRows);
assert.equal(hash(await fs.readFile('data/processed/student_inquiries_v1.csv')),hash(input));
console.log(JSON.stringify({rows:rows.length,fieldEdits:ledger.length,modifiedRecords:56,candidateFamilies:reviewRows.length,answerabilityCases:answerRows.length}));
