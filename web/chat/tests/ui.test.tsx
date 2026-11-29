import {test,afterEach} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {render,fireEvent,cleanup,waitFor,act,within} from '@testing-library/react';
import {useState} from 'react';
import {Sidebar} from '../src/components/Sidebar';
import {Composer} from '../src/components/Composer';
import {Selector} from '../src/components/Selector';
import {ReferencePanel} from '../src/components/ReferencePanel';
import {PilotStudentSurface,StudentReference,studentCitationLabel,type StudentCitation} from '../src/pilot/PilotStudentSurface';
import {acceptPart,checkManifest,partFile,sha256,sections,type Progress} from '../src/lib/export-parts';
import {DeleteAccountAction} from '../src/components/DeleteAccountAction';
import {ExportDataAction} from '../src/components/ExportDataAction';
import {SettingsDialog} from '../src/components/SettingsDialog';
import {Message} from '../src/components/Message';
import {ClarificationContinuation,ownedActiveChat,rememberActiveChat} from '../src/pilot/PilotChatClarification';
import {providerModeLabel} from '../src/pilot/PilotProviderMode';
import {PilotRequestError,readPilotJson,withPilotDeadline} from '../src/pilot/PilotJsonResponse';
import {ConfirmedProfiles} from '../src/lib/confirmed-profile';
import {automaticTitle,displayTitle,orderedChats} from '../src/lib/conversations';
import {saveName} from '../src/lib/account-data';
import {previewChats,savePreviewChats} from '../src/lib/preview-data';
import type {Conversation} from '../src/lib/utils';
import {logoDimensions,normalizeLogoPixels} from '../src/pilot/UniversityLogoPresentation';
import {ActivityChart,TopicDonut,TrendIndicator} from '../src/pilot/AdminOverviewCharts';
import {attachAdminCardMotion,cardPointerPosition} from '../src/pilot/useAdminCardMotion';
import {UniversityAdminShell,adminLocation,adminHref} from '../src/pilot/UniversityAdminShell';
import {DashboardOverview, type Overview} from '../src/pilot/DashboardOverview';
import {QuestionsAnalytics, type Analytics} from '../src/pilot/QuestionsAnalytics';
import {AnalyticsOutcomes, type OutcomeGroup} from '../src/pilot/QuestionsAnalyticsCharts';
import {KnowledgeBase} from '../src/pilot/KnowledgeBase';
import {KnowledgeWorkflow} from '../src/pilot/KnowledgeWorkflow';
import {AcademicCatalog,type AcademicEntry} from '../src/pilot/AcademicCatalog';
import {AcademicScope} from '../src/pilot/AcademicScope';
import {UniversitySettings,allowsModule} from '../src/pilot/UniversitySettings';
import {PilotAccessStatus,PilotApplication,UniversitySetup,authorizeContext,contextDestination,type Context}
 from '../src/pilot/PilotOnboarding';
import {PilotPlatformDashboard, platformView} from '../src/pilot/PilotPlatformDashboard';
import {CommercialDetails} from '../src/pilot/UniversityCommercialSummary';
import {AuditHistory} from '../src/pilot/AuditHistory';
import {BrandingTheme} from '../src/pilot/BrandingTheme';
import {brandPresets} from '../src/pilot/BrandingColorControls';
import {COLORS,DEFAULT_COLORS,MODES,AppearanceToggle,BrandIdentity,PilotThemeFrame,colorIssue,deriveBrandTokens,usePilotAppearance,usePublishedBranding,type BrandConfig,type PublishedBrand} from '../src/pilot/PilotBranding';
import {AdminAnnouncements,StudentAnnouncements} from '../src/pilot/Announcements';
import {StudentsManagement,StudentLimitSummary,type StudentUsage} from '../src/pilot/StudentsManagement';
afterEach(()=>{cleanup();localStorage.clear();sessionStorage.clear()});
const item:Conversation={id:'synthetic-only',title:'Late Exam Arrival',turns:[]};
const props={items:[item],active:'',open:true,onClose(){},onNew(){},onSelect(){},onFeedback(){},openSettings(){},manage:async()=>{}};
const sidebar=(extra={})=>render(<div className="workspace"><Sidebar {...props} {...extra}/></div>);
const profile=(name:string)=>({name,university:'City University Malaysia'});
const deferred=()=>{let resolve!:(value:ReturnType<typeof profile>)=>void;let reject!:(value:Error)=>void;const promise=new Promise<ReturnType<typeof profile>>((yes,no)=>{resolve=yes;reject=no});return{promise,resolve,reject}};

const emptyOverview: Overview = {
 university:'City University',credit_balance:null,active_students:0,answered:0,unanswered:0,
 activity:[{day:'2026-11-23',answered:0,unanswered:0}]
};

const emptyAnalytics: Analytics = {
 period:{from:'2026-11-01',to:'2026-11-23',bucket:'day'},
 counts:{received:0,answered:0,insufficient_evidence:0,missing_knowledge:0,technical_failure:0},
 activity:[],records:[],attention:[],next_cursor:null,can_create_draft:false,
};

const sourceDate='2026-11-23T16:00:00Z';
const kbDraft={id:'existing-draft',title:'Course instruction',kind:'instruction',status:'draft',created_at:sourceDate,
 updated_at:sourceDate,origin_reason:'insufficient_evidence',revision:1,body:'<script>literal text</script>',pages:[]};
const kbHandbook={id:'existing-handbook',title:'Registered handbook',kind:'pdf',status:'published',version:1,
 created_at:sourceDate,updated_at:sourceDate,body:'',pages:[{page:1,text:'A published passage'}]};
const kbLimits={pdf_bytes:10485760,pdf_pages:200,image_bytes:2097152};

const academicFaculty:AcademicEntry={id:'faculty',name:'Engineering',kind:'faculty',parent_id:null,
 code:'ENG',aliases:['Technical faculty'],status:'active',starts_on:null,ends_on:null,revision:1,selectable:true};
const academicProgramme:AcademicEntry={...academicFaculty,id:'programme',name:'Robotics',kind:'programme',
 parent_id:'faculty',code:null,aliases:[]};

test('academic catalog filters aliases and lifecycle and hides management from read-only admins',async()=>{
 const catalogue={entries:[academicFaculty,{...academicProgramme,status:'archived',selectable:false}],
   suggestions:[],can_manage:false,can_extract:false,sources:[]};
 let resolveCatalogue!:(value:typeof catalogue)=>void;
 const loaded=new Promise<typeof catalogue>(resolve=>{resolveCatalogue=resolve;});
 const request=async <T,>()=>(await loaded) as T;
 const ui=render(<AcademicCatalog request={request}/>);
 assert.match(ui.getByRole('status').textContent||'',/Loading Academic Catalog/);
 // Resolve the controlled API fixture and flush its React effects before checking content.
 await act(async()=>{resolveCatalogue(catalogue);await loaded;});
 assert.ok(ui.getByText('Technical faculty'));
 assert.equal(ui.queryByRole('button',{name:'New academic entry'}),null);
 fireEvent.change(ui.getByRole('searchbox',{name:'Search catalog'}),{target:{value:'technical faculty'}});
 assert.ok(ui.getByText('Engineering'));
 assert.equal(ui.queryByText('Robotics'),null);
 fireEvent.change(ui.getByRole('searchbox',{name:'Search catalog'}),{target:{value:''}});
 fireEvent.click(ui.getByRole('button',{name:'Status: All statuses'}));
 fireEvent.click(within(ui.getByRole('listbox',{name:'Status'})).getByRole('option',{name:'Archived'}));
 assert.ok(ui.getByText('Robotics'));
});

test('Design 04 protects a draft and submits future dates with the existing faculty relationship and request contract',async()=>{
 const calls:{path:string;body:unknown}[]=[];
 const guard:{current:(()=>boolean)|null}={current:null};
 const request=async <T,>(path:string,body?:unknown)=>{
  if(!path)return {entries:[academicFaculty],suggestions:[],can_manage:true,can_extract:false,sources:[]} as T;
  calls.push({path,body});return {} as T;
 };
 const ui=render(<AcademicCatalog request={request} leaveGuard={guard}/>);
 const add=await ui.findByRole('button',{name:'New academic entry'});
 assert.equal(ui.queryByRole('dialog'),null);
 add.focus();fireEvent.click(add);
 const editor=ui.getByRole('dialog',{name:'New academic entry'});
 const form=within(editor);
 fireEvent.change(form.getByRole('textbox',{name:'Name'}),{target:{value:'Optical Engineering'}});
 fireEvent.change(form.getByRole('textbox',{name:'Code (optional)'}),{target:{value:'OE'}});
 fireEvent.change(form.getByRole('textbox',{name:'Aliases (one per line)'}),{target:{value:' Optical systems\n\nOptics '}});
 fireEvent.click(form.getByRole('button',{name:'Entity type: Faculty'}));
 fireEvent.click(within(form.getByRole('listbox',{name:'Entity type'})).getByRole('option',{name:'Programme'}));
 fireEvent.click(form.getByRole('button',{name:'Parent faculty: Select the parent'}));
 fireEvent.click(within(form.getByRole('listbox',{name:'Parent faculty'})).getByRole('option',{name:'Engineering'}));
 function future(label:string,day:string){
  fireEvent.click(form.getByRole('button',{name:label+': Choose date'}));
  const popup=form.getByRole('dialog',{name:label+' calendar'});
  fireEvent.click(within(popup).getByRole('button',{name:'Next year'}));
  const choose=popup.querySelector<HTMLButtonElement>('button[data-day$="-'+day+'"]')!;
  const selected=choose.dataset.day!;
  fireEvent.click(choose);
  assert.equal(form.queryByRole('dialog',{name:label+' calendar'}),null);
  return selected;
 }
 const end=future('End date (optional)','18');
 fireEvent.click(form.getByRole('button',{name:'Save academic entry'}));
 assert.ok(form.getByRole('alert').textContent?.includes('on or after'));
 assert.deepEqual(calls,[]);
 const start=future('Start date (optional)','01');
 assert.ok(end>start&&start.slice(0,7)===end.slice(0,7));
 const prompt=window.confirm;
 try{
  window.confirm=()=>false;
  fireEvent.click(form.getByRole('button',{name:'Close New academic entry'}));
  assert.equal(guard.current?.(),false);
  assert.equal(form.getByRole<HTMLInputElement>('textbox',{name:'Name'}).value,'Optical Engineering');
 }finally{window.confirm=prompt;}
 fireEvent.click(form.getByRole('button',{name:'Save academic entry'}));
 await waitFor(()=>assert.ok(!ui.queryByRole('dialog',{name:'New academic entry'})));
 assert.deepEqual(calls,[{path:'/entries',body:{fields:{
  kind:'programme',name:'Optical Engineering',code:'OE',parent_id:'faculty',aliases:['Optical systems','Optics'],
  status:'active',starts_on:start,ends_on:end,
 }}}]);
});

test('Design 04 custom source selector extracts only an authorized version and shows source evidence',async()=>{
 const calls:{path:string;body:unknown}[]=[];
 const suggestion={id:'hint',kind:'intake',name:'January 2031',source_id:'handbook',source_version:2,
  page:7,supporting_text:'Intake: January 2031.',proposed_parent:null,status:'pending'};
 const request=async <T,>(path:string,body?:unknown)=>{
  if(!path)return {entries:[],suggestions:calls.length?[suggestion]:[],can_manage:true,can_extract:true,
   sources:[{id:'handbook',title:'Catalog source',version:2,kind:'pdf',status:'published'}]} as T;
  calls.push({path,body});return {candidates:1} as T;
 };
 let ui!:ReturnType<typeof render>;
 await act(async()=>{ui=render(<AcademicCatalog request={request}/>);});
 const extract=ui.getByRole<HTMLButtonElement>('button',{name:'Extract suggestions'});
 assert.equal(extract.disabled,true);
 fireEvent.click(ui.getByRole('button',{name:'Knowledge source: Select a version'}));
 fireEvent.click(within(ui.getByRole('listbox',{name:'Knowledge source'})).getByRole('option',{name:'Catalog source · v2'}));
 assert.equal(extract.disabled,false);
 // Flush extraction and the catalogue refresh it triggers in the same test boundary.
 await act(async()=>{fireEvent.click(extract);});
 assert.ok(ui.getByText('Catalog source · v2 · PDF page 7'));
 assert.ok(ui.getByText('Intake: January 2031.'));
 assert.deepEqual(calls,[{path:'/extract',body:{document_id:'handbook',version:2}}]);
 fireEvent.click(ui.getByRole('button',{name:'Review January 2031'}));
 const dialog=ui.getByRole('dialog',{name:'Review extraction suggestion'});
 assert.ok(within(dialog).getByRole('button',{name:'Save suggestion edits'}));
 assert.ok(within(dialog).getByRole('button',{name:'Approve academic entry'}));
});

test('academic source scope saves multiple explicit selections and hides retired choices',async()=>{
 const calls:{path:string;body:unknown}[]=[];
 const request=async <T,>(path:string,body?:unknown)=>{calls.push({path,body});return {} as T;};
 const catalogue=async <T,>()=>({entries:[academicFaculty,academicProgramme,{...academicProgramme,id:'retired',
   name:'Retired design',status:'archived',selectable:false}]}) as T;
 const ui=render(<AcademicScope scope={{confirmed:false,legacy:false,targets:[],labels:[]}} revision={2} writable
   path="/draft" request={request} catalogue={catalogue} changed={()=>{}}/>);
 fireEvent.change(ui.getByLabelText('Applicable scope'),{target:{value:'specific'}});
 fireEvent.click(await ui.findByRole('checkbox',{name:/Faculty · Engineering/}));
 fireEvent.click(ui.getByRole('checkbox',{name:/Programme · Robotics/}));
 assert.equal(ui.queryByRole('checkbox',{name:/Retired design/}),null);
 fireEvent.click(ui.getByRole('button',{name:'Student eligibility: All students'}));
 fireEvent.click(within(ui.getByRole('listbox',{name:'Student eligibility'})).getByRole('option',{name:'International students'}));
 fireEvent.click(ui.getByRole('checkbox',{name:'Confirm applicability'}));
 const nodeFormData=globalThis.FormData;
 try {
  globalThis.FormData=window.FormData;
  fireEvent.click(ui.getByRole('button',{name:'Save academic scope'}));
 } finally {globalThis.FormData=nodeFormData;}
 await waitFor(()=>assert.deepEqual(calls,[{path:'/draft/scope',body:{mode:'specific',targets:['faculty','programme'],
   student_audience:"international",revision:2,confirmed:true}}]));
});

test('review workflow displays claim evidence and denies the override UI without permission',async()=>{
 const approved={...kbDraft,kind:'instruction',status:'approved',revision:3} as const;
 const request=async <T,>()=>({fingerprint:'reviewed',history:[],conflicts:[{
  type:'different_amount_or_date',proposed_page:2,proposed_text:'Fee is RM30.',source_title:'Fee handbook',
  source_version:1,source_page:9,source_text:'Fee is RM20.',
 }]}) as T;
 const ui=render(<KnowledgeWorkflow detail={approved} path="/approved" permissions={{knowledge_publish:true}}
  sources={[]} request={request} changed={()=>{}} open={()=>{}}/>);
 await ui.findByText(/Fee handbook · v1 · page 9/);
 assert.ok(ui.getByText('Fee is RM20.'));
 assert.ok(ui.getByText(/Your account cannot override/));
 assert.equal(ui.queryByRole('button',{name:'Publish version'}),null);
});

test('claim warnings show named and university-wide scopes and protect unavailable source scope labels',async()=>{
 const approved={...kbDraft,kind:'instruction',status:'approved',revision:3} as const;
 const common={type:'different_amount_or_date',proposed_page:2,proposed_text:'Fee is RM30.',
   source_version:1,source_page:9,source_text:'Fee is RM20.',student_audience:'local',
   effective_at:'2026-11-25T02:00:00Z',expires_at:'2026-12-01T02:00:00Z'};
 const request=async <T,>()=>({fingerprint:'reviewed',history:[],conflicts:[
  {...common,source_title:'Scoped policy',academic_scope:{state:'named',labels:[
   {kind:'faculty',name:'Engineering'},{kind:'programme',name:'Robotics'},{kind:'intake',name:'2028 cohort'}]}},
  {...common,source_title:'Broader policy',academic_scope:{state:'university_wide'}},
  {...common,source_title:'Protected policy',academic_targets:['unavailable-scope-id'],
    academic_scope:{state:'protected',known_scoped:true}},
 ]}) as T;
 const ui=render(<KnowledgeWorkflow detail={approved} path="/approved" permissions={{knowledge_publish:true}}
    sources={[]} request={request} changed={()=>{}} open={()=>{}}/>);
 await ui.findByText(/Scoped policy · v1 · page 9/);
 assert.ok(ui.getByText('Academic scope · Faculty · Engineering / Programme · Robotics / Intake · 2028 cohort'));
 assert.ok(ui.getByText('Academic scope · Entire university'));
 assert.ok(ui.getByText('Academic scope · Scoped source · labels unavailable'));
 assert.equal(ui.getAllByText(/Audience · local · Effective .* · Until /).length,3);
 assert.equal(ui.queryByText(/unavailable-scope-id/),null);
 assert.equal(ui.queryByRole('button',{name:'Publish version'}),null);
});

test('publication UI sends the confirmed revision and reviewed conflict fingerprint',async()=>{
 const approved={...kbDraft,kind:'instruction',status:'approved',revision:3} as const;
 const calls:{path:string;body:unknown}[]=[];
 const request=async <T,>(path:string,body?:unknown)=>{
  if(path.endsWith('/review'))return {fingerprint:'reviewed',history:[],conflicts:[]} as T;
  calls.push({path,body});return {id:'source-1',version:2} as T;
 };
 const destinations:string[]=[];
 const ui=render(<KnowledgeWorkflow detail={approved} path="/approved" permissions={{knowledge_publish:true}}
  sources={[]} request={request} changed={()=>{}} open={path=>destinations.push(path)}/>);
 const button=await ui.findByRole('button',{name:'Publish version'});
 fireEvent.change(ui.getByLabelText('Effective date and time'),{target:{value:'2026-11-24T12:00'}});
 fireEvent.click(ui.getByRole('checkbox',{name:'Confirm publication'}));
 const nodeFormData=globalThis.FormData;
 try {
  globalThis.FormData=window.FormData;
  fireEvent.click(button);
 } finally {
  globalThis.FormData=nodeFormData;
 }
 await waitFor(()=>assert.deepEqual(destinations,['/sources/source-1/2']));
 assert.deepEqual(calls,[{path:'/approved/publish',body:{revision:3,fingerprint:'reviewed',
  effective:'2026-11-24T12:00',expires:'',override_reason:'',confirm:true}}]);
});

function chooseFutureAdminDate(ui:ReturnType<typeof render>,label:string,day:string){
 const field=within(ui.getByRole('group',{name:label}));
 fireEvent.click(field.getByRole('button',{name:'Date: Choose date'}));
 const calendar=field.getByRole('dialog',{name:'Date calendar'});
 fireEvent.click(within(calendar).getByRole('button',{name:'Next year'}));
 const option=calendar.querySelector<HTMLButtonElement>('button[data-day$="-'+day+'"]')!;
 const selected=option.dataset.day!;
 fireEvent.click(option);
 return selected;
}

test('Design 05 shared Knowledge Base calendar keeps the original local publication payload',async t=>{
 const approved={...kbDraft,kind:'instruction',status:'approved',revision:3} as const;
 const calls:{path:string;body:unknown}[]=[];
 const request=async<T,>(path:string,body?:unknown)=>{
  if(path.endsWith('/review'))return {fingerprint:'reviewed',history:[],conflicts:[]} as T;
  calls.push({path,body});return {id:'source-1',version:2} as T;
 };
 const previousFormData=globalThis.FormData;
 globalThis.FormData=window.FormData;
 t.after(()=>{globalThis.FormData=previousFormData;});
 const ui=render(<KnowledgeWorkflow officialControls detail={approved} path="/approved" permissions={{knowledge_publish:true}}
  sources={[]} request={request} changed={()=>{}} open={()=>{}}/>);
 const publish=await ui.findByRole('button',{name:'Publish version'});
 const effective=chooseFutureAdminDate(ui,'Effective date and time','07');
 const when=ui.getByRole('group',{name:'Effective date and time'}).querySelector<HTMLInputElement>('input[type="time"]')!;
 fireEvent.click(ui.getByRole('checkbox',{name:'Confirm publication'}));
 fireEvent.click(publish);
 assert.deepEqual(calls,[]);
 fireEvent.change(when,{target:{value:'12:34'}});
 fireEvent.click(publish);
 await waitFor(()=>assert.deepEqual(calls,[{path:'/approved/publish',body:{revision:3,fingerprint:'reviewed',
  effective:effective+'T12:34',expires:'',override_reason:'',confirm:true}}]));
});

test('knowledge base opens a linked analytics draft, previews literal text and filters the registry read-only',async()=>{
 const request=async <T,>(path:string)=>{
  if(path==='')return {sources:[kbDraft,kbHandbook],can_write:false,limits:kbLimits} as T;
  if(path==='/existing-draft')return kbDraft as T;
  if(path==='/sources/existing-handbook/1')return kbHandbook as T;
  throw new Error('Unexpected request');
 };
 const ui=render(<KnowledgeBase request={request} attachment={async()=>new Blob()} initialDraft="existing-draft"/>);
 await ui.findByText('<script>literal text</script>');
 assert.equal(ui.container.querySelector('script'),null);
 assert.match(ui.getByRole('region',{name:'Course instruction'}).textContent??'',/Questions Analytics/);
 assert.equal(ui.queryByRole('button',{name:'New draft'}),null);
 assert.equal(ui.queryByRole('button',{name:'Edit draft'}),null);
 fireEvent.change(ui.getByLabelText('Status'),{target:{value:'published'}});
 assert.equal(ui.queryByRole('button',{name:'Course instruction'}),null);
 fireEvent.click(ui.getByRole('button',{name:'Registered handbook'}));
 assert.ok(await ui.findByText('PDF page 1'));
 assert.equal(ui.queryByRole('button',{name:'Edit draft'}),null);
 fireEvent.change(ui.getByLabelText('Search sources'),{target:{value:'absent title'}});
 assert.ok(ui.getByText('No sources match your filters.'));
});

test('private source OCR is only a suggestion until an authorized draft editor confirms',async()=>{
 const image={...kbDraft,id:'pending-image',title:'Synthetic poster',kind:'image',mime:'image/png',
   extraction:'ocr_pending',status:'draft',revision:1,body:'',pages:[] as {page:number;text:string}[]};
 let authorized=false;
 let draft= image;
 const calls:{path:string;body:unknown}[]=[];
 const request=async <T,>(path:string,body?:unknown)=>{
  if(path==='')return {sources:[draft],can_write:authorized,limits:kbLimits} as T;
  if(path==='/pending-image')return draft as T;
  if(path==='/pending-image/ocr-suggestion'){
   calls.push({path,body});
   return {page:1,revision:1,requires_review:true,text:'Suggested synthetic text'} as T;
  }
  if(path==='/pending-image/ocr-correction'){
   calls.push({path,body});
   draft={...draft,revision:2,extraction:'extracted',pages:[{page:1,text:'Reviewed <script> text'}]};
   return {revision:2,extraction:'extracted'} as T;
  }
  throw new Error('Unexpected request');
 };
 const readonly=render(<KnowledgeBase request={request} attachment={async()=>new Blob()} initialDraft="pending-image"/>);
 assert.ok(await readonly.findByText('OCR Pending. This source is not searchable.'));
 assert.equal(readonly.queryByRole('button',{name:'Review source text'}),null);
 readonly.unmount();
 authorized=true;
 const ui=render(<KnowledgeBase request={request} attachment={async()=>new Blob()} initialDraft="pending-image"/>);
 fireEvent.click(await ui.findByRole('button',{name:'Review source text'}));
 fireEvent.click(ui.getByRole('button',{name:'Suggest text with local OCR'}));
 await ui.findByDisplayValue('Suggested synthetic text');
 const save=ui.getByRole('button',{name:'Save verified text'}) as HTMLButtonElement;
 assert.equal(save.disabled,true);
 fireEvent.change(ui.getByLabelText('Image transcript'),{target:{value:'Reviewed <script> text'}});
 fireEvent.click(ui.getByRole('checkbox'));
 assert.equal(save.disabled,false);
 fireEvent.click(save);
 assert.ok(await ui.findByText('Verified source text saved as a draft.'));
 assert.equal(ui.container.querySelector('script'),null);
 assert.deepEqual(calls,[
  {path:'/pending-image/ocr-suggestion',body:{page:1,revision:1}},
  {path:'/pending-image/ocr-correction',body:{page:1,revision:1,text:'Reviewed <script> text',confirmed:true}},
 ]);
 await ui.findByText('Image transcript');
 assert.equal(ui.queryByText('OCR Pending. This source is not searchable.'),null);
});

test('knowledge base requires explicit confirmation before deleting a draft',async()=>{
 const calls:{path:string;body:unknown}[]=[];
 const request=async <T,>(path:string,body?:unknown)=>{
  if(path==='')return {sources:calls.length?[]:[kbDraft],can_write:true,limits:kbLimits} as T;
  if(path==='/existing-draft')return kbDraft as T;
  calls.push({path,body});return {deleted:true} as T;
 };
 const ui=render(<KnowledgeBase request={request} attachment={async()=>new Blob()} initialDraft="existing-draft"/>);
 fireEvent.click(await ui.findByRole('button',{name:'Delete draft'}));
 assert.equal(calls.length,0);
 fireEvent.click(ui.getByRole('button',{name:'Keep draft'}));
 assert.equal(calls.length,0);
 fireEvent.click(ui.getByRole('button',{name:'Delete draft'}));
 fireEvent.click(ui.getByRole('button',{name:'Confirm deletion'}));
 await ui.findByText('Draft deleted.');
 assert.deepEqual(calls,[{path:'/existing-draft/delete',body:{confirm:true,revision:1}}]);
});

test('Design 03 keeps the catalogue full and the drawers closed until explicitly opened',async()=>{
 const pending={...kbDraft,id:'review',status:'in_review',title:'External examiner policy'} as const;
 const approved={...kbDraft,id:'ready',status:'approved',title:'Approved mobility guidance'} as const;
 const request=async <T,>(path:string)=>{
  if(!path)return {sources:[kbDraft,kbHandbook,pending,approved],can_write:true,limits:kbLimits} as T;
  if(path==='/review')return pending as T;
  if(path==='/review/review')return {history:[],conflicts:[]} as T;
  throw new Error('Unexpected query: '+path);
 };
 const ui=render(<KnowledgeBase presentation="admin" request={request} attachment={async()=>new Blob()}/>);
 const table=await ui.findByRole('table');
 assert.equal(ui.queryByRole('dialog'),null);
 assert.equal(ui.queryByLabelText('Instructions'),null);
 assert.deepEqual(within(table).getAllByRole('columnheader').map(el=>el.textContent),['Title','Type','Status','Created','Last updated']);
 const trigger=ui.getByRole('button',{name:'Review Queue'});
 trigger.focus();fireEvent.click(trigger);
 const queue=ui.getByRole('dialog',{name:'Review Queue'});
 assert.equal(ui.getByRole('table'),table);
 assert.ok(within(queue).getByRole('button',{name:/External examiner policy/}));
 assert.ok(within(queue).getByRole('button',{name:/Approved mobility guidance/}));
 assert.equal(within(queue).queryByRole('button',{name:/Registered handbook|Course instruction/}),null);
 fireEvent.click(within(queue).getByRole('button',{name:/External examiner policy/}));
 const source=await ui.findByRole('dialog',{name:'External examiner policy'});
 assert.equal(within(source).queryByRole('button',{name:'Approve draft'}),null);
 fireEvent.click(within(source).getByRole('button',{name:'Back to Review Queue'}));
 assert.ok(ui.getByRole('dialog',{name:'Review Queue'}));
 fireEvent.click(within(ui.getByRole('dialog',{name:'Review Queue'})).getByRole('button',{name:'Close Review Queue'}));
 assert.equal(ui.queryByRole('dialog'),null);
 assert.equal(document.activeElement,trigger);
 fireEvent.change(ui.getByRole('searchbox',{name:'Search sources'}),{target:{value:'PDF'}});
 assert.ok(ui.getByText('No sources match your filters.'));
 fireEvent.change(ui.getByRole('searchbox',{name:'Search sources'}),{target:{value:''}});
 const filter=ui.getByRole('button',{name:'Status: All statuses'});
 filter.focus();fireEvent.keyDown(filter,{key:'ArrowDown'});
 const list=ui.getByRole('listbox',{name:'Status'});
 fireEvent.click(within(list).getByRole('option',{name:'Published'}));
 assert.ok(within(table).getByRole('button',{name:'Registered handbook'}));
 assert.equal(within(table).queryByRole('button',{name:'Course instruction'}),null);
});

test('Design 03 builds a draft using existing payloads and protects unsaved changes',async()=>{
 const changes:{path:string;body:unknown}[]=[];
 const request=async <T,>(path:string,body?:unknown)=>{
  if(!path&&body){
   changes.push({path,body});
   return {id:kbDraft.id} as T;
  }
  if(!path)return {sources:changes.length?[kbDraft]:[],can_write:true,limits:kbLimits} as T;
  if(path==='/existing-draft')return kbDraft as T;
  throw new Error('Unexpected query: '+path);
 };
 const ui=render(<KnowledgeBase presentation="admin" request={request} attachment={async()=>new Blob()}/>);
 const newDraft=await ui.findByRole('button',{name:'New Draft'});
 newDraft.focus();fireEvent.click(newDraft);
 const drawer=ui.getByRole('dialog',{name:'New Draft'});
 const d=within(drawer);
 assert.equal(document.activeElement,d.getByRole('textbox',{name:'Title'}));
 fireEvent.change(d.getByRole('textbox',{name:'Title'}),{target:{value:'Course instruction'}});
 fireEvent.change(d.getByLabelText('Instructions'),{target:{value:'Sample guidance.'}});
 const confirm=window.confirm;
 const prompts:string[]=[];
 try{
  window.confirm=value=>{prompts.push(value||'');return false;};
  fireEvent.click(d.getByRole('button',{name:'Close New Draft'}));
  assert.equal(d.getByLabelText<HTMLTextAreaElement>('Instructions').value,'Sample guidance.');
  assert.equal(prompts.length,1);
 }finally{window.confirm=confirm;}
 fireEvent.click(d.getByRole('button',{name:'Source type: Written instructions'}));
 fireEvent.click(d.getByRole('option',{name:'PDF handbook'}));
 assert.equal(d.queryByLabelText('Instructions'),null);
 assert.match(d.getByLabelText('Draft file',{exact:false}).getAttribute('accept')||'',/application\/pdf/);
 fireEvent.click(d.getByRole('button',{name:'Source type: PDF handbook'}));
 fireEvent.click(d.getByRole('option',{name:'Image / poster'}));
 assert.match(d.getByLabelText('Draft file',{exact:false}).getAttribute('accept')||'',/image\/png,image\/jpeg/);
 fireEvent.click(d.getByRole('button',{name:'Source type: Image / poster'}));
 fireEvent.click(d.getByRole('option',{name:'Written instructions'}));
 assert.equal(d.getByLabelText<HTMLTextAreaElement>('Instructions').value,'Sample guidance.');
 const formData=globalThis.FormData;
 try{
  globalThis.FormData=window.FormData;
  fireEvent.submit(d.getByRole('button',{name:'Save Draft'}).closest('form')!);
 }finally{globalThis.FormData=formData;}
 assert.ok(await ui.findByRole('dialog',{name:'Course instruction'}));
 await waitFor(()=>assert.deepEqual(changes,[{path:'',body:{title:'Course instruction',kind:'instruction',body:'Sample guidance.'}}]));
});

test('Design 03 desktop split leaves filters usable, protects a dirty draft and preserves it on resize',async()=>{
 const originalMedia=window.matchMedia, originalShow=HTMLDialogElement.prototype.show;
 const originals={confirm:window.confirm};
 let wide=true;const listeners=new Set<()=>void>();
 window.matchMedia=()=>({
  get matches(){return wide;},
  addEventListener:(_event:string, callback:()=>void)=>{listeners.add(callback);},
  removeEventListener:(_event:string, callback:()=>void)=>{listeners.delete(callback);},
 } as unknown as MediaQueryList);
 HTMLDialogElement.prototype.show=function(){this.setAttribute('open','');};
 const guard:{current:(()=>boolean)|null}={current:null};
 const prompts:string[]=[];
 window.confirm=message=>{prompts.push(message||'');return false;};
 const request=async <T,>(path:string)=>{
  if(!path)return {sources:[kbDraft,kbHandbook],can_write:true,limits:kbLimits} as T;
  throw new Error('Unexpected query: '+path);
 };
 const ui=render(<KnowledgeBase presentation="admin" request={request} leaveGuard={guard} attachment={async()=>new Blob()}/>);
 try{
  const add=await ui.findByRole('button',{name:'New Draft'});
  const openQueue=ui.getByRole('button',{name:'Review Queue'});
  add.focus();fireEvent.click(add);
  const dialog=ui.getByRole('dialog',{name:'New Draft'});
  const root=ui.container.querySelector('[data-kb-layout]')!;
  const title=within(dialog).getByRole<HTMLInputElement>('textbox',{name:'Title'});
  assert.equal(root.getAttribute('data-panel-open'),'true');
  assert.equal(dialog.getAttribute('data-presentation'),'split');
  assert.equal(add.getAttribute('aria-expanded'),'true');
  fireEvent.change(title,{target:{value:'Unsaved instruction'}});
  fireEvent.change(ui.getByRole('searchbox',{name:'Search sources'}),{target:{value:'handbook'}});
  assert.ok(ui.getByRole('button',{name:'Registered handbook'}));
  assert.equal(ui.queryByRole('button',{name:'Course instruction'}),null);
  fireEvent.click(openQueue);
  assert.equal(ui.getByRole('dialog',{name:'New Draft'}),dialog);
  assert.equal(guard.current?.(),false);
  assert.equal(title.value,'Unsaved instruction');
  assert.equal(prompts.length,2);
  act(()=>{wide=false;listeners.forEach(callback=>callback());});
  assert.equal(root.getAttribute('data-panel-open'),'false');
  assert.equal(dialog.getAttribute('data-presentation'),'modal');
  assert.equal(title.value,'Unsaved instruction');
  act(()=>{wide=true;listeners.forEach(callback=>callback());});
  assert.equal(dialog.getAttribute('data-presentation'),'split');
  assert.equal(title.value,'Unsaved instruction');
  window.confirm=()=>true;
  fireEvent.click(openQueue);
  assert.ok(ui.getByRole('dialog',{name:'Review Queue'}));
  assert.equal(root.getAttribute('data-panel-open'),'true');
  fireEvent.click(openQueue);
  assert.equal(ui.queryByRole('dialog'),null);
  assert.equal(root.getAttribute('data-panel-open'),'false');
  assert.equal(openQueue.getAttribute('aria-expanded'),'false');
  assert.equal(guard.current,null);
 }finally{
  ui.unmount();window.matchMedia=originalMedia;
  HTMLDialogElement.prototype.show=originalShow;window.confirm=originals.confirm;
 }
});

test('questions analytics shows honest empty states and applies the custom range and metadata controls',async()=>{
 const queries:URLSearchParams[]=[];
 const ui=render(<QuestionsAnalytics load={async query=>{
  queries.push(new URLSearchParams(query));return emptyAnalytics;
 }} createDraft={async()=>{throw new Error('Unexpected draft');}}/>);
 assert.ok(ui.getByText('Loading questions analytics…'));
 await ui.findByText('Question activity is unavailable.');
 assert.ok(ui.getByText('No records match these filters.'));
 assert.equal(ui.getByRole('figure',{name:'0 accepted requests'}).querySelectorAll('.qa-donut-segment').length,0);
 assert.equal(ui.queryByRole('button',{name:'Add Missing Knowledge'}),null);
 fireEvent.click(ui.getByRole('button',{name:/Date Range:/}));
 const calendar=ui.getByRole('dialog',{name:'Date range calendar'});
 const from=within(calendar).getByRole('button',{name:/, 3 November 2026/});
 fireEvent.click(from);
 assert.ok((within(calendar).getByRole('button',{name:'Apply range'}) as HTMLButtonElement).disabled);
 fireEvent.click(within(calendar).getByRole('button',{name:/, 23 November 2026/}));
 fireEvent.click(within(calendar).getByRole('button',{name:'Apply range'}));
 const group=ui.getByRole('button',{name:'Group Activity: By Day'});
 fireEvent.keyDown(group,{key:'ArrowDown'});
 const list=ui.getByRole('listbox',{name:'Group Activity'});
 assert.equal(within(list).getByRole('option',{name:'By Day'}).getAttribute('aria-selected'),'true');
 fireEvent.keyDown(document.activeElement!,{key:'ArrowDown'});
 assert.equal(document.activeElement?.textContent,'By Week');
 fireEvent.click(document.activeElement!);
 fireEvent.click(ui.getByRole('button',{name:'Record Status: All Statuses'}));
 fireEvent.click(ui.getByRole('option',{name:'Technical Failure'}));
 fireEvent.change(ui.getByRole('combobox',{name:'Search Records'}),{target:{value:' technical failure '}});
 fireEvent.click(ui.getByRole('button',{name:'Apply Filters'}));
 await waitFor(()=>assert.deepEqual(Object.fromEntries(queries[1]),{
  from:'2026-11-03',to:'2026-11-23',bucket:'week',status:'technical_failure',q:'technical failure',
 }));
 await ui.findByText('Question activity is unavailable.');
 fireEvent.click(ui.getByRole('button',{name:'Reset'}));
 await waitFor(()=>assert.deepEqual(Object.fromEntries(queries[2]),{bucket:'day',status:'all'}));
});

test('questions analytics separates provider failures, exposes no raw question and saves pending drafts',async()=>{
 const gap={id:'gap',date:'2026-11-20',status:'insufficient_evidence' as const,draft_id:null};
 const failure={id:'provider',date:'2026-11-20',status:'technical_failure' as const,draft_id:null};
 const calls:string[]=[];
 const requests:string[]=[];
 const ui=render(<QuestionsAnalytics load={async query=>{
  requests.push(query);
  return {...emptyAnalytics,counts:{received:4,answered:1,insufficient_evidence:1,missing_knowledge:0,technical_failure:1},
   activity:[{date:'2026-11-20',received:4,answered:1}],
   records:query.includes('status=technical_failure')?[failure]:[gap,failure],attention:[gap],can_create_draft:true};
 }} createDraft={async id=>{calls.push(id);return {id:'draft',status:'draft'};}}/>);
 const records=await ui.findByRole('region',{name:'Recent Student Questions'});
 assert.equal(within(records).getAllByText('Question text withheld for privacy').length,1);
 assert.ok(ui.getByRole('button',{name:'Other outcomes: 1 (25.0%)'}));
 const search=ui.getByRole('combobox',{name:'Search Records'});
 fireEvent.focus(search);
 const options=ui.getByRole('listbox',{name:'Search suggestions'});
 assert.deepEqual(within(options).getAllByRole('option').map(option=>option.textContent),['Insufficient Evidence','2026-11-20','Technical Failure']);
 fireEvent.click(ui.getByRole('button',{name:'Technical failures: 1 (25.0%)'}));
 let modal=ui.getByRole('dialog',{name:'Technical failures'});
 await within(modal).findByText('Technical Failure');
 assert.ok(requests.some(query=>query.includes('status=technical_failure')));
 assert.equal(within(modal).queryByText('Insufficient Evidence'),null);
 fireEvent.click(within(modal).getByRole('button',{name:'Close details'}));
 fireEvent.click(ui.getByRole('button',{name:'View all'}));
 modal=ui.getByRole('dialog',{name:'Question records'});
 assert.equal(within(modal).getAllByRole('button',{name:'Add Missing Knowledge'}).length,1);
 fireEvent.click(within(modal).getByRole('button',{name:'Close details'}));
 fireEvent.click(ui.getByRole('button',{name:'Unanswered Questions'}));
 const attention=ui.getByRole('dialog',{name:'Unanswered Questions'});
 assert.match(attention.textContent??'',/Technical failures in this period: 1/);
 fireEvent.click(within(attention).getByRole('button',{name:'Add Missing Knowledge'}));
 const link=await within(attention).findByRole('link',{name:'Open Knowledge Base draft'});
 assert.equal(link.getAttribute('href'),'/pilot/admin/?view=knowledge&draft=draft');
 assert.deepEqual(calls,['gap']);
});

test('outcome ring shares one reveal and keeps complete slice geometry, totals and interactions',()=>{
 const {counts:zero}=emptyAnalytics;
 const counts={received:8,answered:4,missing_knowledge:1,insufficient_evidence:1,technical_failure:1};
 const opened:OutcomeGroup[]=[];
 const onOpen=(value:OutcomeGroup)=>opened.push(value);
 const ui=render(<div className="qa-design" data-qa-polish=""><AnalyticsOutcomes counts={counts} onOpen={onOpen}/></div>);
 const ring=ui.getByRole('figure',{name:'8 accepted requests'});
 const mask=ring.querySelector('mask')!;
 assert.equal(ring.querySelectorAll('.qa-donut-reveal').length,1);
 assert.equal(ring.querySelector('g')?.getAttribute('mask'),`url(#${mask.id})`);
 assert.equal(mask.querySelector('circle')?.getAttribute('stroke-dashoffset'),'0');
 const segments=[...ring.querySelectorAll('.qa-donut-segment')];
 assert.deepEqual(segments.map(n=>n.getAttribute('stroke-dasharray')),['50 50',...Array(4).fill('12.5 87.5')]);
 assert.deepEqual(segments.map(n=>Number(n.getAttribute('stroke-dashoffset'))),[0,-50,-62.5,-75,-87.5]);
 for(const n of segments)assert.deepEqual(['cx','cy','r'].map(key=>n.getAttribute(key)),['70','70','53']);
 assert.equal(ring.querySelector('figcaption')?.textContent,'8Total');
 const legend=ui.getByRole('button',{name:'Technical failures: 1 (12.5%)'});
 legend.focus();
 fireEvent.focus(legend);
 assert.equal(ring.querySelector('figcaption')?.textContent,'112.5%');
 fireEvent.click(legend);fireEvent.click(segments[0]);
 assert.deepEqual(opened,['technical_failure','answered']);
 fireEvent.blur(legend);
 assert.equal(ring.querySelector('figcaption')?.textContent,'8Total');
 assert.equal(ring.querySelector('mask'),mask);
 ui.rerender(<div className="qa-design" data-qa-polish=""><AnalyticsOutcomes counts={zero} onOpen={onOpen}/></div>);
 assert.equal(ring.querySelectorAll('.qa-donut-track').length,1);
 assert.equal(ring.querySelector('mask'),null);
 assert.equal(ring.querySelectorAll('.qa-donut-segment').length,0);
 assert.equal(ring.querySelector('figcaption')?.textContent,'0Total');
});

test('records and topics share the targeted modal treatment without changing private content or focus',async()=>{
 const row={id:'gap',date:'2026-11-20',status:'insufficient_evidence' as const,draft_id:null};
 const ui=render(<QuestionsAnalytics load={async()=>({...emptyAnalytics,records:[row]})}
  createDraft={async()=>{throw new Error('Unexpected draft');}}/>);
 const trigger=await ui.findByRole('button',{name:'View all'});
 for(const [name,title,kind] of [['View all','Question records','records'],['View details','Top Topics','topics']]){
  const opener=name==='View all'?trigger:ui.getByRole('button',{name});
  opener.focus();fireEvent.click(opener);
  const dialog=ui.getByRole('dialog',{name:title});
  assert.equal(dialog.getAttribute('data-polished-dialog'),kind);
  const close=within(dialog).getByRole('button',{name:'Close details'});
  assert.equal(document.activeElement,close);
  if(kind==='records'){
   assert.equal(within(dialog).getByRole('table').querySelector('time')?.dateTime,'2026-11-20');
   assert.ok(within(dialog).getByText('Question text withheld for privacy'));
   assert.equal(within(dialog).queryByRole('button',{name:'Add Missing Knowledge'}),null);
  }else{
   assert.ok(within(dialog).getByText('Not Yet Classified'));
   assert.equal(within(dialog).queryByRole('table'),null);
  }
  fireEvent(close.closest('dialog')!,new Event('cancel',{cancelable:true}));
  assert.equal(ui.queryByRole('dialog',{name:title}),null);
  assert.equal(document.activeElement,opener);
 }
});

test('questions analytics charts show real zero dates and accessible period counts',async()=>{
 const ui=render(<QuestionsAnalytics load={async()=>({...emptyAnalytics,activity:[
  {date:'2026-11-20',received:0,answered:0},{date:'2026-11-21',received:0,answered:0},
 ]})} createDraft={async()=>{throw new Error('Unexpected draft');}}/>);
 await ui.findByText('No accepted requests in this period.');
 const plot=ui.getByRole('slider',{name:'Question Activity date'});
 fireEvent.focus(plot);fireEvent.keyDown(plot,{key:'End'});
 assert.match(plot.getAttribute('aria-valuetext')??'',/21 Nov 2026.*0 accepted.*0 answered/);
 assert.equal(ui.container.querySelectorAll('.qa-activity-line').length,2);
 fireEvent.click(ui.getByRole('button',{name:'Daily counts'}));
 assert.equal(within(ui.getByRole('dialog',{name:'Question Activity details'})).getAllByRole('row').length,3);
});

test('pilot overview shows loading, honest zero counts and unconfigured metrics',async()=>{
 const ui=render(<DashboardOverview load={async()=>emptyOverview}/>);
 assert.match(ui.getByRole('status').textContent??'',/Loading university overview/);
 await ui.findByText('Credit Balance Not Configured');
 assert.equal(within(ui.getByLabelText('University metrics')).getAllByText('0').length,3);
 assert.ok(ui.getByText('No answered or unanswered questions in this period.'));
 assert.ok(ui.getByText('Topic classification data is not available yet.'));
});

test('pilot overview recovers from a request error and presents accessible chart counts',async()=>{
 let calls=0;
 const ui=render(<DashboardOverview load={async()=>{
  if(++calls===1)throw new Error('University access is unavailable.');
  return {...emptyOverview,active_students:1,answered:3,unanswered:2,
   activity:[{day:'2026-11-23',answered:3,unanswered:2}]};
 }}/>);
 assert.match((await ui.findByRole('alert')).textContent??'',/University access is unavailable/);
 assert.equal(ui.queryByText('Credit Balance Not Configured'),null);
 fireEvent.click(ui.getByRole('button',{name:'Retry overview'}));
 const details=await ui.findByText('View daily counts');
 fireEvent.click(details);
 assert.match(ui.getByRole('row',{name:/23 Nov/}).textContent??'',/23 Nov32/);
 assert.equal(calls,2);
});

function logoFixture(width:number,height:number,fill:readonly number[]){
 const pixels=new Uint8ClampedArray(width*height*4);
 for(let point=0;point<pixels.length;point+=4)pixels.set(fill,point);
 const paint=(x:number,y:number,color:readonly number[])=>pixels.set(color,(y*width+x)*4);
 const sample=(x:number,y:number)=>Array.from(pixels.slice((y*width+x)*4,(y*width+x)*4+4));
 return {pixels,paint,sample};
}

test('Design 01 logo crops clear margins and keeps opaque white and partially transparent artwork',()=>{
 const logo=logoFixture(25,25,[0,0,0,0]);
 logo.paint(6,8,[255,255,255,255]);
 logo.paint(18,14,[237,225,221,30]);
 assert.deepEqual(normalizeLogoPixels(logo.pixels,25,25),{x:6,y:8,width:13,height:7});
 assert.deepEqual(logo.sample(6,8),[255,255,255,255]);
 assert.deepEqual(logo.sample(18,14),[237,225,221,30]);
});

test('Design 01 logo removes near-white exterior while preserving enclosed white artwork',()=>{
 const logo=logoFixture(28,24,[251,249,250,255]);
 for(let y=5;y<=18;y++)for(let x=5;x<=22;x++){
  if(x===5||x===22||y===5||y===18)logo.paint(x,y,[23,80,140,255]);
  else logo.paint(x,y,[255,255,255,255]);
 }
 assert.deepEqual(normalizeLogoPixels(logo.pixels,28,24),{x:5,y:5,width:18,height:14});
 assert.equal(logo.sample(0,0)[3],0);
 assert.deepEqual(logo.sample(14,12),[255,255,255,255]);
 assert.deepEqual(logo.sample(5,8),[23,80,140,255]);
});

test('Design 01 logo leaves edge-reaching artwork or ambiguous images alone',()=>{
 const logo=logoFixture(20,20,[255,255,255,255]);
 logo.paint(0,10,[17,48,75,255]);
 const before=Array.from(logo.pixels);
 assert.equal(normalizeLogoPixels(logo.pixels,20,20),null);
 assert.deepEqual(Array.from(logo.pixels),before);
 assert.equal(normalizeLogoPixels(logoFixture(20,20,[255,255,255,255]).pixels,20,20),null);
 assert.equal(normalizeLogoPixels(logo.pixels,90000,90000),null);
});

test('Design 01 logo reads dimensions using the declared PNG/JPEG headers',()=>{
 const png=new Uint8Array(33);
 const header=new DataView(png.buffer);
 for(const [offset,value] of [[0,0x89504e47],[4,0x0d0a1a0a],[8,13],[12,0x49484452],[16,121],[20,54]])header.setUint32(offset,value);
 assert.deepEqual(logoDimensions(png,'image/png'),{width:121,height:54});
 assert.equal(logoDimensions(png,'image/jpeg'),null);
 const jpeg=Uint8Array.from([255,216,255,224,0,4,0,0,255,192,0,8,8,0,46,0,122,3]);
 assert.deepEqual(logoDimensions(jpeg,'image/jpeg'),{width:122,height:46});
 assert.equal(logoDimensions(jpeg.slice(0,16),'image/jpeg'),null);
});

test('Design 01 decorative outline caps the whole tilt at one degree',()=>{
 const bounds={left:10,top:20,width:100,height:80};
 assert.deepEqual(cardPointerPosition(bounds,60,60),{rotateX:0,rotateY:0});
 const corner=cardPointerPosition(bounds,-50,120)!;
 assert.ok(corner.rotateX<0&&corner.rotateY<0);
 assert.ok(Math.abs(Math.hypot(corner.rotateX,corner.rotateY)-1)<.00001);
 assert.equal(cardPointerPosition({...bounds,width:0},10,20),null);
});

test('Design 01 card motion batches pointer input and keeps analytics still',()=>{
 const scope=document.createElement('div');
 const tilt=document.createElement('section'),analytics=document.createElement('section');
 tilt.dataset.adminCardMotion='tilt';
 const child=document.createElement('button');tilt.append(child);
 for(const card of [tilt,analytics]){
  card.getBoundingClientRect=()=>new window.DOMRect(10,20,100,80);
  scope.append(card);
 }
 const media=new window.EventTarget() as MediaQueryList;
 let allowed=true;
 Object.defineProperty(media,'matches',{get:()=>allowed});
 const previous={matchMedia:window.matchMedia,requestAnimationFrame:window.requestAnimationFrame,
  cancelAnimationFrame:window.cancelAnimationFrame};
 const frames=new Map<number,FrameRequestCallback>();
 let scheduled=0;
 window.matchMedia=()=>media;
 window.requestAnimationFrame=callback=>{frames.set(++scheduled,callback);return scheduled;};
 window.cancelAnimationFrame=id=>{frames.delete(id);};
 const detach=attachAdminCardMotion(scope);
 function pointer(target:HTMLElement,kind='pointermove',type='mouse',relatedTarget:EventTarget|null=null,buttons=0){
  const event=new window.MouseEvent(kind,{bubbles:true,clientX:90,clientY:35,relatedTarget,buttons});
  Object.defineProperty(event,'pointerType',{value:type});
  target.dispatchEvent(event);
 }
 function nextFrame(){
  const pending=[...frames.values()];frames.clear();
  pending.forEach(callback=>callback(0));
 }
 try{
  pointer(tilt);pointer(child);
  assert.equal(frames.size,1);
  nextFrame();
  assert.equal(tilt.getAttribute('data-admin-card-hover'),'');
  assert.equal(tilt.style.getPropertyValue('--admin-card-x'),'');
  const tiltBeforeClick=tilt.style.getPropertyValue('--admin-card-rx');
  assert.ok(tiltBeforeClick.endsWith('deg'));
  pointer(child,'pointermove','mouse',null,1);nextFrame();
  assert.equal(tilt.style.getPropertyValue('--admin-card-rx'),tiltBeforeClick);
  assert.equal(tilt.hasAttribute('data-admin-card-hover'),true);
  pointer(child,'pointerout','mouse',tilt);
  assert.equal(tilt.hasAttribute('data-admin-card-hover'),true);
  pointer(child,'pointerout','mouse',analytics);
  assert.equal(tilt.hasAttribute('data-admin-card-hover'),false);
  assert.equal(tilt.style.getPropertyValue('--admin-card-rx'),'');
  pointer(analytics);nextFrame();
  assert.equal(analytics.hasAttribute('data-admin-card-hover'),false);
  assert.equal(analytics.style.getPropertyValue('--admin-card-rx'),'');
  pointer(tilt,'pointermove','touch');nextFrame();
  assert.equal(analytics.hasAttribute('data-admin-card-hover'),false);
  assert.equal(tilt.hasAttribute('data-admin-card-hover'),false);
  allowed=false;
  media.dispatchEvent(new window.Event('change'));
  pointer(tilt);nextFrame();
  assert.equal(tilt.hasAttribute('data-admin-card-hover'),false);
 }finally{
  detach?.();
  Object.assign(window,previous);
 }
});

test('Design 01 shortcuts retain real links and analytics panels have no decorative motion',async()=>{
 const ui=render(<DashboardOverview load={async()=>emptyOverview} catalog={async()=>0} showStudents/>);
 await ui.findByText('Credit Balance Not Configured');
 assert.equal(ui.getByRole('link',{name:'Manage Catalog'}).getAttribute('href'),'/pilot/admin/?view=academic-catalog');
 assert.equal(ui.getByRole('link',{name:'View Students'}).getAttribute('href'),'/pilot/admin/?view=students');
 assert.equal(ui.container.querySelectorAll('.admin-shortcut svg').length,4);
 for(const region of ['Question Activity','Top Topics']){
  assert.equal(ui.getByRole('region',{name:region}).getAttribute('data-admin-card-motion'),null);
 }
});

test('Design 01 chart exposes exact dates and independent series controls',()=>{
 const ui=render(<ActivityChart activity={[
  {day:'2026-11-22',answered:0,unanswered:1},{day:'2026-11-23',answered:3,unanswered:2},
 ]}/>);
 const point=ui.getByRole('button',{name:/3 answered · 2 unanswered/});
 fireEvent.focus(point);
 assert.ok(ui.getByText(/23 November 2026 · 3 answered · 2 unanswered/));
 fireEvent.pointerOver(ui.getByRole('button',{name:/0 answered · 1 unanswered/}));
 assert.ok(ui.getByText(/22 November 2026 · 0 answered · 1 unanswered/));
 fireEvent.pointerOut(point,{relatedTarget:document.body});
 assert.ok(ui.getByText(/23 November 2026 · 3 answered · 2 unanswered/));
 fireEvent.blur(point);
 const answered=ui.getByRole('button',{name:'Answered',exact:true});
 const unanswered=ui.getByRole('button',{name:'Unanswered',exact:true});
 fireEvent.click(answered);
 assert.equal(answered.getAttribute('aria-pressed'),'false');
 assert.equal(unanswered.hasAttribute('disabled'),true);
 fireEvent.click(answered);
 assert.equal(unanswered.hasAttribute('disabled'),false);
});

test('Design 01 renders seven real zero days, both series and daily counts',()=>{
 const activity=Array.from({length:7},(_,i)=>({day:'2026-11-'+(19+i),answered:0,unanswered:0}));
 const ui=render(<ActivityChart activity={activity}/>);
 assert.ok(ui.getByText('No answered or unanswered questions in this period.'));
 assert.equal(ui.container.querySelectorAll('.admin-chart-line').length,2);
 assert.equal(ui.container.querySelectorAll('.admin-chart-date').length,7);
 const date=ui.getByRole('button',{name:/25 November 2026 · 0 answered · 0 unanswered/});
 fireEvent.focus(date);
 assert.ok(ui.getByText('25 November 2026 · 0 answered · 0 unanswered'));
 fireEvent.click(ui.getByText('View daily counts'));
 assert.equal(ui.getAllByRole('row').length,8);
});

test('Design 01 distinguishes unavailable dates from seven days of zero activity',()=>{
 const ui=render(<ActivityChart activity={[]}/>);
 assert.equal(ui.getByRole('status').textContent,'Question activity is unavailable.');
 assert.equal(ui.queryByText('No answered or unanswered questions in this period.'),null);
 assert.equal(ui.queryByText('View daily counts'),null);
});

test('Design 01 topic legend and donut highlight each other with keyboard and pointer interactions',()=>{
 const ui=render(<TopicDonut topics={[{id:'alpha',label:'Alpha',count:3},{id:'beta',label:'Beta',count:1}]}/>);
 const alpha=ui.getByRole('button',{name:/Alpha · 3 questions · 75%/});
 const beta=ui.getByRole('button',{name:/Beta · 1 questions · 25%/});
 const segments=ui.container.querySelectorAll('.admin-donut-segment');
 fireEvent.focus(alpha);
 assert.equal(segments[0].getAttribute('data-active'),'true');
 assert.equal(segments[1].getAttribute('data-muted'),'true');
 fireEvent.click(alpha);
 fireEvent.blur(alpha);
 assert.equal(alpha.getAttribute('aria-pressed'),'true');
 fireEvent.pointerOver(segments[1]);
 assert.equal(beta.getAttribute('data-active'),'true');
 fireEvent.pointerOut(segments[1],{relatedTarget:document.body});
 assert.equal(alpha.getAttribute('data-active'),'true');
});

test('Design 01 trend requires valid comparisons and uses outcome-specific direction',()=>{
 const ui=render(<TrendIndicator current={8} previous={0}/>);
 assert.ok(ui.getByText('Trend unavailable'));
 ui.rerender(<TrendIndicator current={8} previous={10} lowerIsBetter/>);
 assert.equal(ui.getByText('-20%').getAttribute('data-tone'),'positive');
 ui.rerender(<TrendIndicator current={12} previous={10} lowerIsBetter/>);
 assert.equal(ui.getByText('+20%').getAttribute('data-tone'),'attention');
 ui.rerender(<TrendIndicator current={10} previous={10}/>);
 assert.ok(ui.getByText('Unchanged'));
});

test('Design 01 navigation mirrors grants, aliases and theme preference',()=>{
 let signouts=0;
 localStorage.setItem('uniflyleaf.theme','dark');
 const ui=render(<UniversityAdminShell access={{owner:false,permissions:['overview_read','knowledge_read']}}
  view="knowledge" setup={false} brand={null} university="Synthetic University"
  logo={null} name="Synthetic Admin" navigate={()=>{}} signOut={()=>signouts++}>
  <main id="admin-main">Current workspace</main>
 </UniversityAdminShell>);
 const rail=ui.getByRole('navigation',{name:'University administration'});
 const dock=ui.getByRole('navigation',{name:'Dashboard shortcuts'});
 assert.equal(within(rail).getAllByRole('link').length,2);
 assert.equal(within(dock).getAllByRole('link').length,2);
 for(const nav of [rail,dock])assert.equal(within(nav).getByRole('link',{name:'Knowledge Base'}).getAttribute('aria-current'),'page');
 assert.equal(ui.queryByRole('link',{name:'Students Management'}),null);
 assert.equal(adminLocation({pathname:'/pilot/admin/',search:'?view=events&draft=synthetic'}).view,'announcements');
 assert.equal(adminLocation({pathname:'/pilot/onboarding/',search:''}).view,'onboarding');
 assert.equal(adminHref('usage'),'/pilot/admin/?view=usage');
 const mode=ui.getByRole('button',{name:'Dark mode'});
 assert.equal(mode.getAttribute('aria-pressed'),'true');
 assert.equal(ui.getByRole('img',{name:'UniFlyleaf'}).getAttribute('src'),'/landing/components/footer-wordmark.png');
 assert.equal(ui.container.querySelector('.admin-footer-mark'),null);
 fireEvent.click(mode);
 assert.equal(ui.getByRole('img',{name:'UniFlyleaf'}).getAttribute('src'),'/auth/assets/uniflyleaf-logo.png');
 assert.equal(localStorage.getItem('uniflyleaf.theme'),'light');
 const profile=ui.getByRole('button',{name:'Account options for Synthetic Admin'});
 fireEvent.click(profile);
 assert.equal(ui.queryByRole('button',{name:'Open student chat'}),null);
 fireEvent.keyDown(profile,{key:'Escape'});
 assert.equal(profile.getAttribute('aria-expanded'),'false');
 fireEvent.click(profile);
 fireEvent.click(ui.getByRole('button',{name:'Sign out'}));
 assert.equal(signouts,1);
});

test('limited release Account settings show export and password actions without deletion controls',async()=>{
 sessionStorage.setItem('uniflyleaf.deletion.pending',JSON.stringify({owner:'preview-student',receipt:'a'.repeat(64)}));
 const ui=render(<SettingsDialog currentQuota={null} initial="Account" dark={false} theme={()=>{}} close={()=>{}}/>);
 assert.ok(ui.getByRole('button',{name:'Export My Data'}));
 assert.ok(ui.getByRole('button',{name:'Reset Password'}));
 assert.equal(ui.queryByRole('button',{name:/delete account|resume deletion|hide deletion/i}),null);
 await waitFor(()=>assert.ok(ui.getByRole('button',{name:'Sign out'})));
});

test('automatic titles stay concise and never fall back to the full question',()=>{
 const examples=[['I got to the exam hall 20 minutes after the exam started','Late Exam Arrival'],['How can I get my money back from the university?','Tuition Refund'],['My student visa gonna expair next month','Student Pass Renewal'],['I failed one subject last semester','Repeating a Subject'],['Completely unknown subject matter with a long question','Student Enquiry'],['What does the handbook say about exam rules?','Examination Rules'],['I temporarily misplaced a library book','Library Books']];
 for(const [question,title] of examples)assert.equal(automaticTitle(question),title);
 assert.equal(displayTitle({title:'How do I get my money back from the university?'}),'Tuition Refund');
 assert.equal(displayTitle({title:'How do I do this?',title_custom:true}),'How do I do this?');
});
test('pin order is stable within groups and does not mutate the input',()=>{
 const items=[{...item,id:'old',updated_at:'2026-11-01'},{...item,id:'recent',updated_at:'2026-11-17'},{...item,id:'pin-old',pinned:true,updated_at:'2026-11-02'},{...item,id:'pin-new',pinned:true,updated_at:'2026-11-18'}];
 assert.deepEqual(orderedChats(items).map(i=>i.id),['pin-new','pin-old','recent','old']);assert.equal(items[0].id,'old');
});
test('preview pin and custom titles survive a refresh of the storage adapter',()=>{
 savePreviewChats([{...item,pinned:true,title:'My custom question?',title_custom:true}]);const saved=previewChats()[0];assert.equal(saved.pinned,true);assert.equal(displayTitle(saved),'My custom question?');
});
test('ellipsis and right-click open the same management menu',()=>{
 const ui=sidebar();fireEvent.click(ui.getByRole('button',{name:'Manage Late Exam Arrival'}));
 const first=ui.getAllByRole('menuitem').map(el=>el.textContent);assert.deepEqual(first,['Pin chat','Rename','Delete permanently']);
 fireEvent.keyDown(ui.getByRole('menu'),{key:'Escape'});fireEvent.contextMenu(ui.getByRole('button',{name:'Late Exam Arrival'}),{clientX:1400,clientY:890});
 assert.deepEqual(ui.getAllByRole('menuitem').map(el=>el.textContent),first);
 const menu=ui.getByRole('menu');assert.ok(parseFloat(menu.style.left)<=1212);assert.ok(parseFloat(menu.style.top)<890);
});
test('context menu keyboard trigger and navigation restore focus',()=>{
 const ui=sidebar();const trigger=ui.getByRole('button',{name:'Manage Late Exam Arrival'});
 fireEvent.keyDown(ui.getByRole('button',{name:'Late Exam Arrival'}),{key:'F10',shiftKey:true});
 assert.equal(document.activeElement,ui.getByRole('menuitem',{name:'Pin chat'}));fireEvent.keyDown(ui.getByRole('menu'),{key:'ArrowDown'});
 assert.equal(document.activeElement,ui.getByRole('menuitem',{name:'Rename'}));fireEvent.keyDown(ui.getByRole('menu'),{key:'Escape'});assert.equal(document.activeElement,trigger);
});
test('rename validates empty and oversized names, saves trimmed text only after confirmation',async()=>{
 let saved:any[]=[];const ui=sidebar({manage:async(...args:any[])=>{saved=args}});
 fireEvent.click(ui.getByRole('button',{name:'Manage Late Exam Arrival'}));fireEvent.click(ui.getByRole('menuitem',{name:'Rename'}));
 const input=ui.getByLabelText('Chat title',{exact:false});fireEvent.change(input,{target:{value:'   '}});assert.equal((ui.getByRole('button',{name:'Save title'}) as HTMLButtonElement).disabled,true);
 fireEvent.change(input,{target:{value:'x'.repeat(81)}});assert.equal((ui.getByRole('button',{name:'Save title'}) as HTMLButtonElement).disabled,true);
 fireEvent.change(input,{target:{value:'  My exam notes  '}});fireEvent.click(ui.getByRole('button',{name:'Save title'}));await waitFor(()=>assert.deepEqual(saved,[item.id,'rename','My exam notes']));
});
test('deletion requires the exact confirmation, cancellation never calls the backend',()=>{
 let calls=0;const ui=sidebar({manage:async()=>{calls++}});fireEvent.click(ui.getByRole('button',{name:'Manage Late Exam Arrival'}));fireEvent.click(ui.getByRole('menuitem',{name:'Delete permanently'}));
 assert.ok(ui.getByRole('heading',{name:'Delete this chat permanently?'}));assert.ok(ui.getByText('This conversation and its messages will be permanently deleted. This action cannot be undone.'));
 fireEvent.click(ui.getByRole('button',{name:'Cancel'}));assert.equal(calls,0);assert.ok(ui.getByRole('button',{name:'Late Exam Arrival'}));
});
test('a failed permanent deletion leaves the row and displays an error',async()=>{
 const ui=sidebar({manage:async()=>{throw Error('storage failure')}});fireEvent.contextMenu(ui.getByRole('button',{name:'Late Exam Arrival'}));fireEvent.click(ui.getByRole('menuitem',{name:'Delete permanently'}));
 fireEvent.click(ui.getByRole('button',{name:'Delete permanently'}));await waitFor(()=>assert.match(ui.getByRole('alert').textContent!,/Could not save/));assert.ok(ui.getByRole('button',{name:'Late Exam Arrival'}));
});
test('selector keyboard selection, selected state, Escape, and focus',()=>{
 function Harness(){const [value,setValue]=useState('a');return <Selector label="University handbook" icon={null} options={[{value:'a',label:'First University'},{value:'b',label:'Second University'}]} value={value} onChange={setValue}/>}
 const ui=render(<div className="workspace"><Harness/></div>);const trigger=ui.getByRole('button',{name:'University handbook'});
 fireEvent.keyDown(trigger,{key:'ArrowDown'});assert.equal(ui.getByRole('option',{name:'First University'}).getAttribute('aria-selected'),'true');
 fireEvent.keyDown(ui.getByRole('listbox'),{key:'ArrowDown'});fireEvent.keyDown(ui.getByRole('listbox'),{key:'Enter'});assert.match(trigger.textContent!,/Second University/);assert.equal(document.activeElement,trigger);
 fireEvent.click(trigger);fireEvent.keyDown(ui.getByRole('listbox'),{key:'Escape'});assert.equal(ui.queryByRole('listbox'),null);assert.equal(trigger.getAttribute('aria-expanded'),'false');
});
test('reference modes use the same handbook and accurate PDF page links',()=>{
 const ui=render(<ReferencePanel sources={[{pdf_page:20,quote:'Exact source fixture'}]} page={20} setPage={()=>{}} close={()=>{}}/>);
 assert.ok(ui.getByText('Exact source fixture'));assert.equal(ui.getByRole('link').getAttribute('href'),'preview-assets/handbook.pdf#page=20');
 fireEvent.click(ui.getByRole('button',{name:'Original PDF',exact:true}));assert.ok(ui.getByRole('region',{name:'Original handbook — PDF page 20'}));
 fireEvent.click(ui.getByRole('button',{name:'Next PDF page'}));assert.equal(ui.getByRole('link').getAttribute('href'),'preview-assets/handbook.pdf#page=21');
 fireEvent.click(ui.getByRole('button',{name:'UniFlyleaf View'}));assert.ok(ui.getByText('Exact source fixture'));assert.equal(ui.getByRole('link').getAttribute('href'),'preview-assets/handbook.pdf#page=20');
});
test('older profile reads cannot overwrite a confirmed newer save',async()=>{
 const cache=new ConfirmedProfiles(),old=deferred(),write=deferred();const reading=cache.read('student',()=>old.promise);const saving=cache.save('student',()=>write.promise);
 write.resolve(profile('Newest'));await saving;old.resolve(profile('Old session name'));assert.equal((await reading).name,'Newest');assert.equal(cache.get('student')!.name,'Newest');
});
test('an in-flight save wins over a slower read, and identities remain separate',async()=>{
 const cache=new ConfirmedProfiles(),old=deferred(),write=deferred();const reading=cache.read('a',()=>old.promise);const saving=cache.save('a',()=>write.promise);old.resolve(profile('Stale'));write.resolve(profile('Confirmed'));
 assert.equal((await reading).name,'Confirmed');await saving;assert.equal(cache.get('b'),undefined);
});
test('a failed profile save never becomes a confirmed value',async()=>{
 const cache=new ConfirmedProfiles();await cache.read('a',async()=>profile('Confirmed'));await assert.rejects(cache.save('a',async()=>{throw Error('unavailable')}));assert.equal(cache.get('a')!.name,'Confirmed');
});
test('settings reopen shows only the confirmed saved name and persists across cache refresh',async()=>{
 await saveName('Saved Test Name','City University Malaysia');const ui=render(<SettingsDialog currentQuota={null} initial="Account" dark={false} theme={()=>{}} close={()=>{}}/>);
 await waitFor(()=>assert.equal((ui.getByLabelText('Full Name') as HTMLInputElement).value,'Saved Test Name'));
 fireEvent.change(ui.getByLabelText('Full Name'),{target:{value:'Updated Test Name'}});fireEvent.click(ui.getByRole('button',{name:'Save name'}));await waitFor(()=>assert.ok(ui.getByText('Name saved.')));ui.unmount();
 const reopened=render(<SettingsDialog currentQuota={null} initial="Account" dark={false} theme={()=>{}} close={()=>{}}/>);await waitFor(()=>assert.equal((reopened.getByLabelText('Full Name') as HTMLInputElement).value,'Updated Test Name'));
});
test('assistant replies omit the repeated logo and retain the student avatar',()=>{
 const ui=render(<Message turn={{question:'Fixture',answer:'Reply',progress:[]}} processing={false} showSource={()=>{}}/>);assert.equal(ui.queryAllByRole('img').length,0);assert.ok(ui.getByText('A'));assert.ok(ui.getByText('Reply'));
});
test('system pointer remains across app pages, with only the approved Landing cursor exception',()=>{
 const root=resolve(process.cwd(),'../..');
 const landingCursor=new Set(['web/landing/index.html','web/landing/scripts/landing-cursor.js','web/landing/styles/landing-cursor.css'].map(path=>resolve(root,path)));
 function visit(dir:string){for(const item of readdirSync(dir,{withFileTypes:true})){if(['node_modules','preview-assets','.git','tests'].includes(item.name))continue;const path=resolve(dir,item.name);if(item.isDirectory())visit(path);else if(/\.(html|js|css|tsx)$/.test(item.name)){const source=readFileSync(path,'utf8');if(landingCursor.has(path)){assert.doesNotMatch(source,/assistant-mark/,path);continue}assert.doesNotMatch(source,/sitePointer|uniPointer|cursor:\s*none|assistant-mark/,path)}}}
 visit(resolve(root,'web'));
});


test('Export My Data waits for verified complete download; password is cleared on failure',async()=>{
 let downloads=0;const challenge={challenge_id:'fixture',owner:'owner',expires_at:'2099-01-01T00:00:00Z',methods:{password:true,google:true}};
 const service={pending:()=>null,start:async()=>challenge,password:async()=>{},google:async()=>{},download:async()=>{downloads++;throw Error('Export incomplete. No file was created.')}};
 const ui=render(<ExportDataAction service={service}/>);
 fireEvent.click(ui.getByRole('button',{name:'Export My Data'}));await waitFor(()=>assert.ok(ui.getByLabelText('Current password')));
 fireEvent.change(ui.getByLabelText('Current password'),{target:{value:'fixture-password'}});
 fireEvent.click(ui.getByRole('button',{name:'Verify password and export'}));
 await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/No file was created/));
 assert.equal(downloads,1);assert.equal((ui.getByLabelText('Current password') as HTMLInputElement).value,'');
 assert.equal(ui.queryByText('Your complete JSON export download has started.'),null);
});
test('Google-only export uses provider verification without asking for a password',async()=>{
 let google=0,download=0;const challenge={challenge_id:'fixture',owner:'owner',expires_at:'2099-01-01T00:00:00Z',methods:{password:false,google:true}};
 const service={pending:()=>challenge,start:async()=>challenge,password:async()=>{throw Error('Not supported')},google:async()=>{google++},download:async()=>{download++}};
 const ui=render(<ExportDataAction service={service}/>);assert.equal(ui.queryByLabelText('Current password'),null);
 fireEvent.click(ui.getByRole('button',{name:'Verify with Google'}));await waitFor(()=>assert.equal(google,1));assert.equal(download,0);
 fireEvent.click(ui.getByRole('button',{name:'Download after verification'}));await waitFor(()=>assert.equal(download,1));
 await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/complete JSON export download has started/));
});


test('failed Google export return displays its error in settings without downloading',()=>{
 sessionStorage.setItem('uniflyleaf.export.error','Google verification failed. No file was created.');
 const service={pending:()=>null,start:async()=>{throw Error('not requested')},password:async()=>{},google:async()=>{},download:async()=>{throw Error('not requested')}};
 const ui=render(<ExportDataAction service={service}/>);assert.match(ui.getByRole('status').textContent!,/No file was created/);assert.equal(sessionStorage.getItem('uniflyleaf.export.error'),null);
});


test('multipart progress requires checksums, correct sequence and complete manifest; exported files omit continuations',async()=>{
 const state:Progress={owner:'fixture',export_id:'fixture-export',expires_at:'2099-01-01',next_token:'a'.repeat(72),next_part:1,chain_sha256:'0'.repeat(64),data_complete:false,counts:Object.fromEntries(sections.map(s=>[s,0]))};
 const payload_json=JSON.stringify([{section:'account',record_id:'account',offset:0,total_bytes:2,encoding:'utf8-json-base64',data:'e30='}]);
 const digest=await sha256(payload_json),chain=await sha256(state.chain_sha256+'1:'+digest);
 const data={format:'uniflyleaf.personal-data.part.v1',export_id:state.export_id,part_number:1,payload_json,sha256:digest,chain_sha256:chain,next_token:'b'.repeat(72),data_complete:true};
 const updated=await acceptPart(data,state);assert.equal(updated.next_part,2);assert.equal(updated.counts.account,1);
 assert.doesNotMatch(JSON.stringify(partFile(data)),/next_token|expires_at|access_token/);
 for(const bad of [{...data,payload_json:'changed'},{...data,part_number:2},{...data,export_id:'other'}])await assert.rejects(acceptPart(bad,state));
 const manifest={format:'uniflyleaf.personal-data.manifest.v1',complete:true,export_id:state.export_id,part_count:1,chain_sha256:chain,record_counts:updated.counts};
 checkManifest(manifest,updated);assert.throws(()=>checkManifest({...manifest,part_count:2},updated));assert.throws(()=>checkManifest(manifest,state));
});
test('multipart settings keep incomplete state and allow explicit next-part and manifest downloads',async()=>{
 let count=0;const challenge={challenge_id:'fixture',owner:'fixture',expires_at:'2099-01-01',methods:{password:false,google:false},multipart:true,data_complete:false};
 const service={pending:()=>({...challenge,data_complete:count>0}),start:async()=>challenge,password:async()=>{},google:async()=>{},download:async()=>{count++;return{done:count>1,keepAvailable:true,message:count===1?'Export incomplete: download manifest.':'Manifest download started.'}}};
 const ui=render(<ExportDataAction service={service}/>);fireEvent.click(ui.getByRole('button',{name:'Download next JSON part'}));await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/incomplete/));
 fireEvent.click(ui.getByRole('button',{name:'Download JSON manifest'}));await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/Manifest download started/));assert.ok(ui.getByRole('button',{name:'Download JSON manifest'}));
});


test('deletion offers optional export, fresh verification and separate irreversible confirmation',async()=>{
 let state:any=null,confirmed=0,finished=0;
 const base={operation_id:'fixture',owner:'owner',expires_at:'2099-01-01',methods:{password:true,google:true}};
 const service={pending:()=>state,start:async()=>{state={...base};return state},password:async()=>{state={...state,verified:true}},google:async()=>{},confirm:async(word:string)=>{assert.equal(word,'DELETE');confirmed++;state={...state,receipt:'a'.repeat(64)};return{status:'pending'}},resume:async()=>({status:'completed'}),finish:async()=>{finished++}};
 const ui=render(<DeleteAccountAction service={service}/>);
 fireEvent.click(ui.getByRole('button',{name:'Delete Account'}));assert.match(ui.getByText(/This is irreversible/).textContent!,/exporting is optional/);
 fireEvent.click(ui.getByRole('button',{name:'Start deletion verification'}));await waitFor(()=>assert.ok(ui.getByLabelText('Current password for deletion')));
 fireEvent.change(ui.getByLabelText('Type DELETE to confirm'),{target:{value:'DELETE'}});
 assert.equal((ui.getByRole('button',{name:'Permanently delete my account'}) as HTMLButtonElement).disabled,true);
 fireEvent.change(ui.getByLabelText('Current password for deletion'),{target:{value:'fixture-only'}});
 fireEvent.click(ui.getByRole('button',{name:'Verify password for deletion'}));await waitFor(()=>assert.equal((ui.getByLabelText('Current password for deletion') as HTMLInputElement).value,''));
 assert.equal(confirmed,0);fireEvent.click(ui.getByRole('button',{name:'Permanently delete my account'}));
 await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/not been reported as complete/));assert.equal(confirmed,1);assert.equal(finished,0);
 fireEvent.click(ui.getByRole('button',{name:'Check and resume deletion'}));await waitFor(()=>assert.equal(finished,1));
});
test('Google-only deletion and failed verification never confirm or display success',async()=>{
 let google=0,confirmed=0;const state={operation_id:'fixture',owner:'owner',expires_at:'2099-01-01',methods:{password:false,google:true}};
 const service={pending:()=>state,start:async()=>state,password:async()=>{},google:async()=>{google++;throw Error('Verification failed. No deletion was authorized.')},confirm:async()=>{confirmed++;return{status:'completed'}},resume:async()=>({status:'pending'}),finish:async()=>{throw Error('must not finish')}};
 const ui=render(<DeleteAccountAction service={service}/>);assert.equal(ui.queryByLabelText('Current password for deletion'),null);
 fireEvent.click(ui.getByRole('button',{name:'Verify Google for deletion'}));await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/No deletion was authorized/));assert.equal(google,1);assert.equal(confirmed,0);
});
test('blocked deletion preserves recovery and cannot clear the session as a success',async()=>{
 let finished=0;const state={operation_id:'fixture',owner:'owner',expires_at:'2099-01-01',methods:{password:false,google:false},receipt:'a'.repeat(64)};
 const service={pending:()=>state,start:async()=>state,password:async()=>{},google:async()=>{},confirm:async()=>({status:'blocked'}),resume:async()=>({status:'blocked'}),finish:async()=>{finished++}};
 const ui=render(<DeleteAccountAction service={service}/>);fireEvent.click(ui.getByRole('button',{name:'Check and resume deletion'}));await waitFor(()=>assert.match(ui.getByRole('status').textContent!,/not been verified/));assert.equal(finished,0);
});

const announcementVersion = {
 document_id:"demo",version:1,title:"Workshop notice",body:"Meet in the library.",
 poster_text:"",poster_verified:false,targets:[],has_poster:false,legacy:false,
 status:"published",published_at:sourceDate,effective_at:sourceDate,expires_at:null,notify:false
};

test("student announcement details and server-backed dismissal persist on remount",async()=>{
 let visible=true;
 const actions:unknown[]=[];
 let reads=0;
 async function request<T>(path:string,body?:unknown){
  if(path.endsWith("/dismiss")){actions.push(body);visible=false;return {} as T}
  reads++;return {versions:visible?[announcementVersion]:[]} as T;
 }
 const image=async()=>{throw new Error("No poster expected")};
 let page=render(<StudentAnnouncements request={request} poster={image}/>);
 assert.ok(await page.findByText("Workshop notice"));
 fireEvent.click(page.getByRole("button",{name:"More information"}));
 assert.ok(page.getByRole("region",{name:"Announcement details"}));
 fireEvent.click(page.getByRole("button",{name:"Ignore"}));
 await waitFor(()=>assert.ok(!page.queryByRole("region",{name:"University announcements"})));
 assert.deepEqual(actions,[{version:1}]);
 page.unmount();
 const completedReads=reads;
 page=render(<StudentAnnouncements request={request} poster={image}/>);
 await waitFor(()=>{assert.ok(reads>completedReads);assert.ok(!page.queryByRole("region",{name:"University announcements"}));});
});

test("announcement admin applies permission gates and sends the chosen revision and re-notification option",async t=>{
 const previousFormData=globalThis.FormData;
 globalThis.FormData=window.FormData;
 t.after(()=>{globalThis.FormData=previousFormData});
 const draft={...announcementVersion,revision:9,updated_at:sourceDate};
 let writable=false;
 const sent:unknown[]=[];
 async function request<T>(path:string,body?:unknown){
  if(path.endsWith("/publish")){sent.push(body);return {version:2} as T}
  return {versions:[announcementVersion],drafts:[draft],audiences:[],audit:[],
   permissions:{write:writable,publish:writable,withdraw:false}} as T;
 }
 const image=async()=>{throw new Error("No poster expected")};
 let page=render(<AdminAnnouncements request={request} poster={image}/>);
 assert.ok(await page.findByText("Working draft"));
 assert.equal(page.queryByRole("button",{name:"New announcement"}),null);
 fireEvent.click(page.getAllByRole("button",{name:"Workshop notice"})[0]);
 assert.equal(page.queryByRole("button",{name:"Publish or schedule"}),null);
 page.unmount();
 writable=true;
 page=render(<AdminAnnouncements request={request} poster={image}/>);
 fireEvent.click((await page.findAllByRole("button",{name:"Workshop notice"}))[0]);
 fireEvent.click(page.getByLabelText("Notify Students Again"));
 fireEvent.click(page.getByRole("button",{name:"Publish or schedule"}));
 await waitFor(()=>assert.deepEqual(sent,[{revision:9,effective_at:null,expires_at:null,notify:true}]));
});

const readableAnnouncements={write:false,publish:false,withdraw:false};
const announcementPosterUnavailable=async()=>{throw new Error('No poster expected');};

test('Design 05 keeps actual unfiltered draft/version counts while limiting record filters to title, text and status',async()=>{
 const draft={...announcementVersion,title:'Library planning draft',revision:2,updated_at:sourceDate};
 const version=(title:string,status:string,number:number,id='demo')=>({...announcementVersion,title,status,version:number,document_id:id,
  body:status==='published'?'Meet at the mechanical laboratory.':'Ordinary details.',
  poster_text:'Private poster transcript'});
 const versions=[version('Library workshop','published',2),version('Library orientation','published',1,'orientation'),
  version('Library update','scheduled',4),version('Earlier workshop','superseded',1),
  version('Old notice','expired',5),version('Withdrawn notice','withdrawn',6),version('Cancelled session','schedule_cancelled',7)];
 const reads:string[]=[];
 const request=async<T,>(path:string)=>{
  reads.push(path);
  return {drafts:[draft],versions,audiences:[],audit:[],permissions:readableAnnouncements} as T;
 };
 const ui=render(<AdminAnnouncements request={request} poster={announcementPosterUnavailable}/>);
 await ui.findByRole('button',{name:'Library planning draft'});
 const counts=ui.getByLabelText('Announcement counts');
 const totals=()=>counts.textContent?.replace(/\s+/g,'');
 assert.equal(totals(),'Draft1Published2Scheduled1Expired1Withdrawn1');
 const search=ui.getByRole('searchbox',{name:'Search announcements'});
 const status=ui.getByRole('button',{name:'Status: All statuses'});
 assert.ok(!ui.queryByText(/date range|group activity|topic search|apply filters/i));
 assert.ok(!ui.queryByRole('button',{name:'New announcement'}));
 assert.ok(!ui.queryByRole('dialog'));

 fireEvent.change(search,{target:{value:'  MECHANICAL LABORATORY  '}});
 assert.ok(ui.getByRole('button',{name:'Library workshop'}));
 assert.ok(!ui.queryByRole('button',{name:'Library update'}));
 fireEvent.change(search,{target:{value:'private poster transcript'}});
 assert.ok(ui.getByText('No announcements match these filters.'));
 fireEvent.change(search,{target:{value:''}});
 fireEvent.keyDown(status,{key:'ArrowDown'});
 const list=within(ui.getByRole('listbox',{name:'Status'}));
 const all=list.getByRole('option',{name:'All statuses'});
 await waitFor(()=>assert.ok(document.activeElement===all));
 const cancelled=list.getByRole('option',{name:'Schedule cancelled'});
 assert.ok(list.getByRole('option',{name:'Superseded'}));
 fireEvent.keyDown(all,{key:'End'});
 await waitFor(()=>assert.ok(document.activeElement===cancelled));
 fireEvent.click(cancelled);
 assert.ok(ui.getByRole('button',{name:'Cancelled session'}));
 assert.ok(!ui.queryByRole('button',{name:'Withdrawn notice'}));
 assert.ok(!ui.queryByRole('listbox',{name:'Status'}));
 assert.equal(totals(),'Draft1Published2Scheduled1Expired1Withdrawn1');
 assert.deepEqual(reads,['']);
});

test('Design 05 starts with history collapsed and handles editable and read-only true empty feeds',async()=>{
 const audit={document_id:'demo',version:1,action:'announcement_schedule_cancelled',occurred_at:sourceDate,detail:{}};
 const feed={drafts:[],versions:[],audiences:[],audit:[audit],permissions:readableAnnouncements};
 const request=async<T,>()=>feed as T;
 let ui=render(<AdminAnnouncements request={request} poster={announcementPosterUnavailable}/>);
 assert.ok(await ui.findByText('No announcements yet.'));
 assert.ok(!ui.queryByRole('button',{name:'New announcement'}));
 const history=ui.getByRole('button',{name:'Publication history'});
 assert.equal(history.getAttribute('aria-expanded'),'false');
 fireEvent.click(history);
 assert.equal(history.getAttribute('aria-expanded'),'true');
 const historyBody=document.getElementById(history.getAttribute('aria-controls')||'');
 assert.ok(historyBody);
 assert.match(historyBody.textContent||'',/schedule cancelled/i);
 fireEvent.click(history);
 assert.equal(history.getAttribute('aria-expanded'),'false');
 ui.unmount();
 feed.permissions={...readableAnnouncements,write:true};
 ui=render(<AdminAnnouncements request={request} poster={announcementPosterUnavailable}/>);
 const actions=await ui.findAllByRole('button',{name:'New announcement'});
 assert.equal(actions.length,2);
 fireEvent.click(actions[1]);
 assert.ok(ui.getByRole('dialog',{name:'New announcement'}));
});

test('Design 05 keeps the desktop panel modeless and protects unsaved fields across close, row changes and navigation',async t=>{
 const originalMedia=window.matchMedia, originalShow=HTMLDialogElement.prototype.show, originalConfirm=window.confirm;
 window.matchMedia=()=>({matches:true,addEventListener(){},removeEventListener(){}} as unknown as MediaQueryList);
 HTMLDialogElement.prototype.show=function(){this.setAttribute('open','');};
 const guard:{current:(()=>boolean)|null}={current:null};
 let prompts=0;
 window.confirm=()=>{prompts++;return false;};
 t.after(()=>{
  window.matchMedia=originalMedia;HTMLDialogElement.prototype.show=originalShow;window.confirm=originalConfirm;
 });
 const request=async<T,>()=>({drafts:[],versions:[announcementVersion],audiences:[],audit:[],
  permissions:{...readableAnnouncements,write:true}}) as T;
 const ui=render(<AdminAnnouncements request={request} poster={announcementPosterUnavailable} leaveGuard={guard}/>);
 const add=await ui.findByRole('button',{name:'New announcement'});
 add.focus();fireEvent.click(add);
 const panel=ui.getByRole('dialog',{name:'New announcement'});
 const form=within(panel);
 const title=form.getByRole<HTMLInputElement>('textbox',{name:'Title'});
 assert.equal(panel.getAttribute('data-presentation'),'split');
 fireEvent.change(title,{target:{value:'Unsaved accessibility notice'}});
 fireEvent.click(form.getByRole('button',{name:'Close New announcement'}));
 fireEvent.click(ui.getByRole('button',{name:'Workshop notice'}));
 assert.equal(guard.current?.(),false);
 assert.equal(prompts,3);
 assert.equal(title.value,'Unsaved accessibility notice');
 assert.ok(ui.getByRole('dialog',{name:'New announcement'})===panel);
 window.confirm=()=>true;
 fireEvent.click(form.getByRole('button',{name:'Close New announcement'}));
 assert.ok(!ui.queryByRole('dialog',{name:'New announcement'}));
 assert.ok(document.activeElement===add);
});

test('Design 05 preserves minute-precision MYT scheduling, expiry and replacement notify payloads',async t=>{
 const previousFormData=globalThis.FormData;
 globalThis.FormData=window.FormData;
 t.after(()=>{globalThis.FormData=previousFormData;});
 const draft={...announcementVersion,title:'Replacement draft',revision:14,updated_at:sourceDate};
 const sent:unknown[]=[];
 const request=async<T,>(path:string,body?:unknown)=>{
  if(path.endsWith('/publish')){sent.push(body);return {version:2} as T;}
  return {drafts:[draft],versions:[announcementVersion],audiences:[],audit:[],
   permissions:{...readableAnnouncements,write:true,publish:true}} as T;
 };
 const ui=render(<AdminAnnouncements request={request} poster={announcementPosterUnavailable}/>);
 fireEvent.click(await ui.findByRole('button',{name:'Replacement draft'}));
 const effective=chooseFutureAdminDate(ui,'Effective date and time (MYT)','04');
 const expiry=chooseFutureAdminDate(ui,'Expiry date and time (MYT)','08');
 const publish=ui.getByRole('button',{name:'Publish or schedule'});
 const times=publish.closest('form')!.querySelectorAll<HTMLInputElement>('input[type="time"]');
 assert.equal(times.length,2);
 fireEvent.change(times[0],{target:{value:'09:35'}});
 fireEvent.change(times[1],{target:{value:'17:20'}});
 fireEvent.click(ui.getByLabelText('Notify Students Again'));
 fireEvent.click(publish);
 await waitFor(()=>assert.deepEqual(sent,[{revision:14,effective_at:effective+'T09:35+08:00',
  expires_at:expiry+'T17:20+08:00',notify:true}]));
});

const studentDashboard = {
 capacity:{allowance:10,occupied:1,reserved:2,available:7,admissible:6},pending_count:1,
 students:[
  {id:"one",email:"student@example.invalid",status:"active",activated_at:sourceDate,created_at:sourceDate,academic:null},
  {id:"two",email:"waiting@example.invalid",status:"pending",activated_at:null,created_at:sourceDate,academic:null}
 ],
 invitations:[],registrations:[],catalog:[],settings:null,
 permissions:{invite:false,approve:false,status:false,academic:false,limits:false},
};

test("student roster uses server seat counts and hides actions without independent grants",async()=>{
 const request=async<T,>()=>studentDashboard as T;
 const screen=render(<StudentsManagement request={request} template={async()=>{}}/>);
 assert.ok(await screen.findByText("The platform rollout cap currently allows 6 more allocations."));
 assert.ok(screen.getByRole("button",{name:"student@example.invalid"}));
 assert.equal(screen.queryByRole("button",{name:"Invitations"}),null);
 assert.equal(screen.queryByRole("button",{name:"Default limits"}),null);
 fireEvent.change(screen.getByRole("searchbox",{name:"Search students"}),{target:{value:"waiting"}});
 assert.equal(screen.queryByRole("button",{name:"student@example.invalid"}),null);
 fireEvent.click(screen.getByRole("button",{name:"waiting@example.invalid"}));
 assert.equal(screen.queryByRole("button",{name:"Revoke"}),null);
});

const studentUsage:StudentUsage={
 configured:true,defaults:{questions_day:1,questions_week:0},overrides:{questions_day:null},
 effective:{questions_day:null,questions_week:0,questions_month:null,conversations_day:2,conversations_week:null,conversations_month:null},
 periods:{day:{questions:1,conversations:1,resets_at:sourceDate}},timezone:"Asia/Kuala_Lumpur"
};

test("student summary and default editor distinguish unlimited, zero and inherited values",async()=>{
 const sent:unknown[]=[];
 async function request<T>(path:string,body?:unknown){
  if(path==="/limits"){if(body)sent.push(body);return studentUsage as T}
  return {...studentDashboard,permissions:{...studentDashboard.permissions,limits:true}} as T;
 }
 const screen=render(<><StudentsManagement request={request} template={async()=>{}}/><StudentLimitSummary usage={studentUsage}/></>);
 assert.ok(screen.getByText("Question and conversation limits"));
 fireEvent.click(await screen.findByRole("button",{name:"Default limits"}));
 const weekly=(await screen.findByRole("spinbutton",{name:"Weekly questions value"})) as HTMLInputElement;
 assert.equal(weekly.value,"0");
 fireEvent.change(screen.getByRole("combobox",{name:"Daily questions mode"}),{target:{value:"unlimited"}});
 fireEvent.click(screen.getByRole("button",{name:"Save usage limits"}));
 await waitFor(()=>assert.deepEqual(sent,[{limits:{questions_day:null,questions_week:0}}]));
});

const defaultBrand={display_name:"City University",light:DEFAULT_COLORS.light,dark:DEFAULT_COLORS.dark};

test("branding preview validates colors, keeps mode local, and publishes only a saved draft",async t=>{
 const oldMatchMedia=globalThis.matchMedia;
 globalThis.matchMedia=(()=>({matches:false})) as typeof matchMedia;
 t.after(()=>{globalThis.matchMedia=oldMatchMedia});
 let data={
  published:{...defaultBrand,version:0,has_logo:false},
  defaults:defaultBrand,revision:0,draft:null as (typeof defaultBrand&{has_logo:boolean})|null,
  permissions:{write:true,publish:true},history:[],
 };
 const requests:{action:string;revision:number;config?:typeof defaultBrand}[]=[];
 async function request<T>(body?:unknown){
  if(!body)return data as T;
  const action=body as (typeof requests)[number];
  requests.push(action);
  if(action.action==="save"){
   data={...data,revision:data.revision+1,draft:{...action.config!,has_logo:false}};
  }else{
   data={...data,revision:data.revision+1,published:{...data.draft!,version:1},draft:null};
  }
  return {} as T;
 }
 let cityReads=0,merantiReads=0;
 const loadCity=async()=>{cityReads++;return data.published;};
 const loadMeranti=async()=>{merantiReads++;return {...defaultBrand,display_name:"Meranti",version:0,has_logo:false};};
 function PublishedBrandName({scope,load}:{scope:string;load:()=>Promise<PublishedBrand>}){
  const brand=usePublishedBranding(scope,load);
  return <output aria-label={"Published "+scope}>{brand?.display_name}</output>;
 }
 const screen=render(<>
  <PublishedBrandName scope="/city" load={loadCity}/>
  <PublishedBrandName scope="/meranti" load={loadMeranti}/>
  <BrandingTheme root="/city" request={request} loadLogo={async()=>new Blob()}/>
 </>);
 const preview=within(await screen.findByRole("region",{name:"Student Chat preview"}));
 assert.equal((screen.getByRole("button",{name:"Publish Theme"}) as HTMLButtonElement).disabled,true);
 fireEvent.click(preview.getByRole("button",{name:"Dark"}));
 assert.equal(preview.getByRole("button",{name:"Dark"}).getAttribute("aria-pressed"),"true");
 assert.equal(localStorage.getItem("uniflyleaf.theme"),null);
 fireEvent.change(screen.getByRole("textbox",{name:/^Dark Mode primary color/}),{target:{value:"#101010"}});
 assert.ok(screen.getByText("Choose a lighter color for sufficient contrast."));
 assert.equal((screen.getByRole("button",{name:"Save Draft"}) as HTMLButtonElement).disabled,true);
 fireEvent.change(screen.getByRole("textbox",{name:/^Dark Mode primary color/}),{target:{value:"#f5c8fd"}});
 fireEvent.change(screen.getByRole("textbox",{name:"University display name"}),{target:{value:"City Campus"}});
 assert.ok(preview.getAllByText("City Campus").length>0);
 fireEvent.click(screen.getByRole("button",{name:"Save Draft"}));
 assert.ok(await screen.findByText("Draft saved. Students still see the published branding."));
 assert.equal(data.published.display_name,"City University");
 assert.equal(screen.getByLabelText("Published /city").textContent,"City University");
 assert.equal(cityReads,1);
 fireEvent.click(screen.getByRole("button",{name:"Publish Theme"}));
 assert.ok(await screen.findByText("Theme published."));
 assert.equal(screen.getByLabelText("Published /city").textContent,"City Campus");
 assert.equal(cityReads,2);
 assert.equal(screen.getByLabelText("Published /meranti").textContent,"Meranti");
 assert.equal(merantiReads,1);
 assert.deepEqual(requests.map(entry=>[entry.action,entry.revision]),[["save",0],["publish",1]]);
});

test("tenant context switches discard pending branding while student appearance persists",async()=>{
 const requested:{[key:string]:(value:PublishedBrand)=>void}={};
 const city=()=>new Promise<PublishedBrand>(resolve=>{requested.city=resolve});
 const meranti=()=>new Promise<PublishedBrand>(resolve=>{requested.meranti=resolve});
 const palette={primary:"#f5c8fd",secondary:"#a4f2cd"};
 function Tenant({scope,load}:{scope:string;load:(signal:AbortSignal)=>Promise<PublishedBrand>}){
  const [mode,setMode]=usePilotAppearance();
  const value=usePublishedBranding(scope,load);
  return <PilotThemeFrame mode={mode} palette={value?.[mode]} className="fixture-tenant">
   <AppearanceToggle mode={mode} change={setMode}/>
   <BrandIdentity name={value?.display_name??scope} logo={null}/>
  </PilotThemeFrame>;
 }
 const first=render(<Tenant scope="city" load={city}/>);
 fireEvent.click(first.getByRole("button",{name:"Dark"}));
 assert.equal(localStorage.getItem("uniflyleaf.theme"),"dark");
 first.rerender(<Tenant scope="meranti" load={meranti}/>);
 await act(()=>requested.city({...defaultBrand,display_name:"Old City result",version:3,has_logo:true}));
 assert.equal(first.queryByText("Old City result"),null);
 await act(()=>requested.meranti({...defaultBrand,dark:palette,display_name:"Meranti Campus",version:1,has_logo:false}));
 assert.ok(first.getByText("Meranti Campus"));
 assert.equal(first.container.querySelector<HTMLElement>(".fixture-tenant")?.style.getPropertyValue("--pilot-brand-primary"),palette.primary);
 first.unmount();
 const second=render(<Tenant scope="city" load={city}/>);
 assert.equal(second.getByRole("button",{name:"Dark"}).getAttribute("aria-pressed"),"true");
 assert.equal(colorIssue("dark","#000000"),"Choose a lighter color for sufficient contrast.");
});

function submitAuditFilters(ui: ReturnType<typeof render>) {
 const nodeFormData=globalThis.FormData;
 try {
  globalThis.FormData=window.FormData;
  fireEvent.submit(ui.getByRole('form',{name:'Audit filters'}));
 } finally {
  globalThis.FormData=nodeFormData;
 }
}

test('audit history filters records, preserves its page cursor and opens safe details',async()=>{
 const calls:string[]=[];
 const row={id:'knowledge-7',original_id:'7',source:'knowledge_audit',occurred_at:'2026-11-21T16:00:00+00:00',
  action:'announcement_scheduled',action_label:'Announcement scheduled',category:'Announcements',resource:'Announcement',
  resource_id:'synthetic-resource',draft_id:null,version:2,actor_id:'00000000-0000-4000-8000-000000000002',actor_role:null};
 const actions=[{code:row.action,label:row.action_label,category:row.category}];
 const ui=render(<AuditHistory request={async<T,>(path:string)=>{
  calls.push(path);
  if(path==='/knowledge-7')return {...row,details:{effective_at:'2026-11-23T02:00:00+00:00',reason:'<script>literal</script>'}} as T;
  const page=new URLSearchParams(path).get('cursor');
  return {items:page==='next'?[]:[row],actions,page_cursor:page==='next'?'next':'first',
    next_cursor:page==='next'?null:'next',timezone:'Asia/Kuala_Lumpur'} as T;
 }}/>);
 await ui.findByRole('button',{name:'View details for knowledge-7'});
 assert.match(ui.getByRole('table').textContent!,/22 Nov 2026/);
 fireEvent.click(ui.getByRole('button',{name:'View details for knowledge-7'}));
 await ui.findByRole('heading',{name:'Announcement scheduled'});
 assert.ok(ui.getAllByText('Not Available',{selector:'dd'}).length);
 assert.ok(ui.getByText('<script>literal</script>'));
 assert.equal(ui.container.querySelector('script'),null);
 fireEvent.click(ui.getByRole('button',{name:'Next'}));
 await ui.findByText('No administrative activity has been recorded yet.');
 assert.equal(ui.queryByRole('heading',{name:'Announcement scheduled'}),null);
 fireEvent.click(ui.getByRole('button',{name:'Previous'}));
 await ui.findByRole('button',{name:'View details for knowledge-7'});
 assert.equal(calls.at(-1),'?cursor=first');
 fireEvent.click(ui.getByRole('button',{name:'Category: All categories'}));
 fireEvent.click(within(ui.getByRole('listbox',{name:'Category'})).getByRole('option',{name:'Announcements'}));
 fireEvent.click(ui.getByRole('button',{name:'Action: All actions'}));
 fireEvent.click(within(ui.getByRole('listbox',{name:'Action'})).getByRole('option',{name:'Announcement scheduled'}));
 fireEvent.click(ui.getByRole('button',{name:'From: Choose date'}));
 const today=ui.getByRole('dialog',{name:'From calendar'}).querySelector<HTMLButtonElement>('button[aria-current="date"]')!;
 fireEvent.click(today);
 fireEvent.change(ui.getByLabelText('Search'),{target:{value:'synthetic-resource'}});
 submitAuditFilters(ui);
 await waitFor(()=>assert.deepEqual(Object.fromEntries(new URLSearchParams(calls.at(-1))),{
  q:'synthetic-resource',category:'Announcements',action:row.action,from:today.dataset.day,
 }));
});

test('audit history displays permission denial and clears stale results on reload',async()=>{
 let denied=false;
 const row={id:'event-3',occurred_at:'2026-11-22T00:00:00Z',action_label:'Legacy event created',category:'Announcements'};
 const ui=render(<AuditHistory request={async<T,>()=>{
  if(denied)throw new Error('Audit History requires View Audit History permission.');
  return {items:[row],actions:[],page_cursor:'first',next_cursor:null} as T;
 }}/>);
 await ui.findByText('Legacy event created');
 denied=true;
 submitAuditFilters(ui);
 await ui.findByRole('alert');
 assert.match(ui.getByRole('alert').textContent!,/View Audit History permission/);
 assert.equal(ui.queryByText('Legacy event created'),null);
});

function universitySettingsFixture(){
 return {
  university:{slug:'city-fixture',name:'City University · Demo',status:'active',timezone:'Asia/Kuala_Lumpur'},
  capacity:{rollout_seat_cap:10,active_students:2,reserved_student_invites:1,available_student_seats:7,
   admin_seat_cap:3,active_admins:2,reserved_admin_invites:1},
  subscription:{contracted_student_seats:null,contracted_admin_seats:null,status:null,starts_at:null,ends_at:null,ai_credits:null},
  registration:{individual:true,bulk:true,domain:true,automatic:false,domains:[{domain:'students.city.invalid',enabled:true}]},
  permission_catalog:[
   {permission:'knowledge_read',module:'knowledge',label:'View knowledge',description:'See university sources.',dependencies:[]},
   {permission:'knowledge_write',module:'knowledge',label:'Edit knowledge drafts',
    description:'Create, edit or delete unpublished drafts.',dependencies:['knowledge_read']},
  ],
  members:[
   {id:'owner',name:'City owner',email:'owner@city.invalid',role:'owner',status:'active',invitation_status:null,
    created_at:'2026-11-25T01:00:00Z',activated_at:'2026-11-25T01:00:00Z',permissions:[],revision:0},
   {id:'member',name:'City editor',email:'editor@city.invalid',role:'university_admin',status:'active',invitation_status:'accepted',
    created_at:'2026-11-25T02:00:00Z',activated_at:'2026-11-25T02:00:00Z',permissions:[] as string[],revision:3},
  ],
  invitations:[{id:'pending',email:'candidate@city.invalid',status:'invited',created_at:'2026-11-25T02:00:00Z',expires_at:'2026-12-02T02:00:00Z'}],
 };
}

test('effective admin grants allow only the corresponding modules',()=>{
 const knowledge={owner:false,permissions:['knowledge_read','knowledge_write']};
 assert.equal(allowsModule(knowledge,'knowledge'),true);
 for(const module of ['settings','academic-catalog','overview','students','announcements','usage'] as const){
  assert.equal(allowsModule(knowledge,module),false);
  assert.equal(allowsModule({owner:true,permissions:[]},module),true);
 }
 assert.equal(allowsModule({owner:false,permissions:[]},'overview'),false);
 assert.equal(allowsModule({owner:false,permissions:['student_read']},'students'),true);
});

test('team settings require permission dependencies and preview without network impersonation',async()=>{
 const settings=universitySettingsFixture(), mutations:{path:string;body:unknown}[]=[];
 const ui=render(<UniversitySettings onChange={()=>{}} request={async<T,>(path:string,body?:unknown)=>{
  if(!path)return settings as T;
  mutations.push({path,body});
  settings.members[1].revision++;
  settings.members[1].permissions=(body as {permissions:string[]}).permissions;
  return {} as T;
 }}/>);
 await ui.findByRole('heading',{name:'Team Management'});
 const owner=ui.getByRole('row',{name:/City owner/});
 assert.equal(within(owner).queryByRole('button'),null);
 assert.ok(ui.getAllByText('Not Configured').length>=4);
 assert.ok(ui.getByText('Manual'));
 fireEvent.click(ui.getByRole('button',{name:'Edit permissions'}));
 fireEvent.click(ui.getByRole('checkbox',{name:/^Edit knowledge drafts/}));
 assert.equal((ui.getByRole('button',{name:'Save permissions'}) as HTMLButtonElement).disabled,true);
 fireEvent.click(ui.getByRole('button',{name:'Discard changes'}));
 assert.equal((ui.getByRole('checkbox',{name:/^Edit knowledge drafts/}) as HTMLInputElement).checked,false);
 fireEvent.click(ui.getByRole('checkbox',{name:/^View knowledge/}));
 fireEvent.click(ui.getByRole('checkbox',{name:/^Edit knowledge drafts/}));
 fireEvent.click(ui.getByRole('button',{name:'Preview administrator access'}));
 const preview=ui.getByRole('region',{name:'Administrator access preview'});
 assert.match(preview.textContent!,/Knowledge Base.*View knowledge.*Edit knowledge drafts/);
 assert.deepEqual(mutations,[]);
 fireEvent.click(ui.getByRole('button',{name:'Save permissions'}));
 await ui.findByText('Administrator permissions saved.');
 assert.deepEqual(mutations,[{path:'/members/member/permissions',body:{revision:3,permissions:['knowledge_read','knowledge_write']}}]);
});

test('team settings filter invitations and confirm sensitive lifecycle changes',async()=>{
 const settings=universitySettingsFixture(), mutations:{path:string;body:unknown}[]=[];
 const ui=render(<UniversitySettings onChange={()=>{}} request={async<T,>(path:string,body?:unknown)=>{
  if(!path)return settings as T;
  mutations.push({path,body});
  settings.invitations[0].status='revoked';
  return {} as T;
 }}/>);
 await ui.findByRole('heading',{name:'Team Management'});
 fireEvent.click(ui.getByRole('button',{name:'Invitations',exact:true}));
 fireEvent.change(ui.getByRole('searchbox',{name:'Search team'}),{target:{value:'nobody'}});
 assert.ok(ui.getByText('No invitations match these filters.'));
 fireEvent.change(ui.getByRole('searchbox',{name:'Search team'}),{target:{value:'candidate'}});
 fireEvent.click(ui.getByRole('button',{name:'Revoke invitation'}));
 assert.deepEqual(mutations,[]);
 fireEvent.click(within(ui.getByRole('group',{name:'Revoke invitation'})).getByRole('button',{name:'Cancel'}));
 assert.deepEqual(mutations,[]);
 fireEvent.click(ui.getByRole('button',{name:'Revoke invitation'}));
 fireEvent.click(within(ui.getByRole('group',{name:'Revoke invitation'})).getByRole('button',{name:'Confirm'}));
 await ui.findByText('Invitation revoked.');
 assert.deepEqual(mutations,[{path:'/invitations/pending',body:{action:'revoke',confirm:true}}]);
});

test('team settings opens an invitation drawer, guards its draft and preserves invite payload',async()=>{
 const settings=universitySettingsFixture(), mutations:{path:string;body:unknown}[]=[];
 const leaveGuard:{current:(()=>boolean)|null}={current:null};
 const confirm=window.confirm;
 try {
  window.confirm=()=>false;
  const ui=render(<UniversitySettings onChange={()=>{}} leaveGuard={leaveGuard}
   publishedName="City published identity" request={async<T,>(path:string,body?:unknown)=>{
    if(!path)return settings as T;
    mutations.push({path,body});
    return {local_delivery_code:'synthetic-this-is-not-a-real-token'} as T;
   }}/>);
  await ui.findByText('City published identity');
  assert.equal(ui.queryByRole('dialog',{name:'Invite administrator'}),null);
  fireEvent.click(ui.getByRole('button',{name:'Invite administrator',exact:true}));
  const panel=ui.getByRole('dialog',{name:'Invite administrator'});
  const controls=within(panel);
  fireEvent.change(controls.getByRole('textbox',{name:'Administrator email'}),{target:{value:'invite@city.invalid'}});
  fireEvent.click(controls.getByRole('button',{name:'Close Invite administrator'}));
  assert.ok(ui.getByRole('dialog',{name:'Invite administrator'})===panel);
  assert.equal(leaveGuard.current?.(),false);
  assert.deepEqual(mutations,[]);
  fireEvent.click(controls.getByRole('button',{name:'Create invitation'}));
  await ui.findByText('Administrator invitation created.');
  assert.equal(ui.queryByRole('dialog',{name:'Invite administrator'}),null);
  assert.deepEqual(mutations,[{path:'/invitations',body:{email:'invite@city.invalid'}}]);
  assert.equal(ui.getByRole('link',{name:'Open administrator invitation acceptance'}).getAttribute('href'),'/pilot/admin/invitation/');
  fireEvent.click(ui.getByRole('button',{name:'Hide code'}));
  assert.equal(ui.queryByRole('textbox',{name:'Local invitation code'}),null);
 }finally{window.confirm=confirm;}
});

const setupTenant:Context={id:'tenant',name:'Northstar University',role:'university_owner',onboarding_status:'setup_in_progress'};

test('Pilot context selection discards a delayed result after the previous request is aborted',async()=>{
 const controller=new AbortController();
 let resolve!:(result:Context)=>void;
 const delayed=new Promise<Context>(done=>{resolve=done});
 const old=authorizeContext(async<T,>()=>delayed as Promise<T>,'tenant',controller.signal);
 controller.abort();
 const second={id:'other',name:'Meranti University',role:'student'} as const;
 const current=await authorizeContext(async<T,>(path:string,body?:unknown)=>{
  assert.equal(path,'/api/pilot/context');assert.deepEqual(body,{context:'other'});
  return second as T;
 },second.id,new AbortController().signal);
 resolve(setupTenant);
 assert.equal(await old,null);
 assert.deepEqual(current,second);
 assert.equal(contextDestination(setupTenant),'/pilot/onboarding/');
 assert.equal(contextDestination({...setupTenant,onboarding_status:'activated'}),'/pilot/admin/');
 assert.equal(contextDestination(second),'/pilot/chat/');
 assert.equal(contextDestination({id:'platform',name:'Platform Owner',role:'platform_owner'}),'/pilot/platform/');
});

test('unified login shows only verified contexts and pending registration states',()=>{
 const selected:Context[]=[];
 const student:Context={id:'other',name:'City',role:'student'};
 const ui=render(<PilotAccessStatus identity={{token:'synthetic',name:'Test account'}}
  data={{contexts:[setupTenant,student],restrictions:[{name:'Separate university',status:'pending'}]}}
  registration={false} signOut={()=>{}} reload={()=>{}} select={context=>{selected.push(context)}}
  request={async<T,>()=>({} as T)} loading={false} bootError=""/>);
 assert.ok(ui.getByText('Separate university · Pending'));
 assert.equal(ui.queryByRole('button',{name:/Separate university/}),null);
 fireEvent.click(ui.getByRole('button',{name:'Northstar University · University Owner'}));
 assert.deepEqual(selected,[setupTenant]);
});

test('Pilot access status never renders a selector for a single context',()=>{
 const ui=render(<PilotAccessStatus identity={{token:'synthetic',name:'Test account'}}
  data={{contexts:[setupTenant],restrictions:[]}} registration={false}
  signOut={()=>{}} reload={()=>{}} select={()=>assert.fail('Context should be selected automatically')}
  request={async<T,>()=>({} as T)} loading={false} bootError=""/>);
 assert.equal(ui.queryByText('Choose your workspace'),null);
 assert.equal(ui.queryByRole('button',{name:/Northstar University/}),null);
 assert.equal(ui.queryByText('Check local invitations'),null);
});

test('standalone university application sends its explicit kind and no attachments',async()=>{
 const submissions:unknown[]=[];
 const ui=render(<PilotApplication request={async<T,>(path:string,body?:unknown)=>{
  assert.equal(path,'/api/pilot/applications');submissions.push(body);return {status:'received'} as T;
 }}/>);
 const form=ui.container.querySelector('form')!;
 assert.equal(form.querySelector('input[type=file]'),null);
 fireEvent.change(ui.getByLabelText('Request type'),{target:{value:'demo'}});
 for(const [label,value] of Object.entries({
  'University name':'Northstar University','Country':'Malaysia','Official university website':'https://northstar.invalid',
  'Representative name':'Synthetic representative','Representative position':'Registrar',
  'Official work email':'lead@northstar.invalid','Contact information':'Registrar office',
 })){
  fireEvent.change(ui.getByLabelText(label),{target:{value}});
 }
 const nodeFormData=globalThis.FormData;
 try{
  globalThis.FormData=window.FormData;
  fireEvent.submit(form);
 }finally{globalThis.FormData=nodeFormData}
 await ui.findByText('Your request was received for review.');
 assert.deepEqual(submissions,[{kind:'demo',university:'Northstar University',country:'Malaysia',website:'https://northstar.invalid',
  representative:'Synthetic representative',position:'Registrar',email:'lead@northstar.invalid',contact:'Registrar office',notes:''}]);
});

test('setup uses server navigation and readiness to enable final submission',async()=>{
 const writes:unknown[]=[];
 let stage=2;
 let status='setup_in_progress';
 let ready=false;
 const request=async<T,>(path:string,body?:unknown)=>{
  if(path.endsWith('/branding'))throw new Error('Synthetic branding absent');
  if(body){
   writes.push(body);
   stage=(body as {stage:number}).stage;
   if((body as {submit:boolean}).submit)status='awaiting_final_activation';
  }
  return {status,current_stage:stage,access_status:'setup_only',completed_stages:[],preview_remaining:5,
   requirements:{branding:true,knowledge:ready,students:true},
   capacity:{allowance:10,occupied:0,reserved:0,available:10},verified_domains:[]} as T;
 };
 const ui=render(<UniversitySetup root="/api/pilot/universities/tenant" request={request}
  asset={async()=>new Blob()} renderStage={current=><p>Stage content {current}</p>}/>);
 await ui.findByText('Stage content 2');
 fireEvent.click(ui.getByRole('button',{name:'Preview & Finish'}));
 const submit=await ui.findByRole('button',{name:'Submit for final activation'});
 assert.equal((submit as HTMLButtonElement).disabled,true);
 ready=true;
 fireEvent.click(ui.getByRole('button',{name:'Refresh setup'}));
 await waitFor(()=>assert.equal((submit as HTMLButtonElement).disabled,false));
 fireEvent.click(submit);
 await ui.findByText('Submitted for final activation.');
 assert.deepEqual(writes,[{stage:4,submit:false},{stage:4,submit:true}]);
});


test('Platform dashboard uses real counts and exposes its seven operator modules',async()=>{
 const descriptor=Object.getOwnPropertyDescriptor(globalThis,'location');
 Object.defineProperty(globalThis,'location',{configurable:true,value:{search:''}});
 try{
  const ui=render(<PilotPlatformDashboard signOut={()=>{}} request={async<T,>(path:string)=>{
   assert.equal(path,'/api/pilot/platform/overview');
   return {total_universities:3,active_universities:2,onboarding_universities:1,awaiting_activation:0,
    suspended_universities:0,pending_applications:1,active_students:9,active_administrators:4,
    subscriptions:{active:1},credits:{allocated:100,consumed:3,reserved:1,available:96},
    usage:{accepted_attempts:14,successful_answers:9,unanswered:4,technical_failures:1},recent_activity:[]} as T;
  }}/>);
  const menu=within(ui.getByRole('navigation',{name:'Platform navigation'}));
  assert.equal(menu.getAllByRole('link').length,7);
  await ui.findByText('96',{exact:true});
  await ui.findByText('Accepted attempts',{exact:true});
  assert.equal(platformView('unknown'),'overview');
 }finally{
  if(descriptor)Object.defineProperty(globalThis,'location',descriptor);else Reflect.deleteProperty(globalThis,'location');
 }
});

test('University commercial summary presents read-only balances and effective Pilot capacity',()=>{
 const ui=render(<CommercialDetails subscription={{status:'active',starts_on:'2026-11-01',ends_on:'2026-12-01',
  contracted_student_seats:25,contracted_admin_seats:4,credits:{allocated:100,available:9,consumed:90,reserved:1}}}
  seats={{student:{contracted:25,pilot_limit:10,effective_limit:10,available:1,occupied:6,reserved:2},
   administrator:{contracted:4,pilot_limit:2,effective_limit:2,occupied:1,reserved:1,available:0}}}/>);
 assert.ok(ui.getByText('25',{exact:true}));
 assert.ok(ui.getByText('Consumed AI credits',{exact:true}));
 assert.equal(ui.queryAllByRole('button').length,0);
 assert.equal(ui.queryAllByRole('textbox').length,0);
});

test("Design 06 shows tenant-reported seat distinctions and read-only student drawers",async()=>{
 const request=async<T,>()=>studentDashboard as T;
 const ui=render(<StudentsManagement presentation="admin" request={request} template={async()=>{}}/>);
 assert.ok(await ui.findByText("The platform rollout cap currently allows 6 more allocations."));
 const seats=ui.getByRole("region",{name:"Seat capacity"});
 const seatValue=(label:string)=>within(seats).getByText(label).nextElementSibling?.textContent;
 assert.deepEqual(["Student seat cap","Occupied","Reserved","Available at university"].map(seatValue),["10","1","2","7"]);
 assert.equal(ui.queryByRole("button",{name:"Invitations"}),null);
 assert.equal(ui.queryByRole("button",{name:"Default limits"}),null);
 assert.equal(ui.queryByRole("dialog"),null);
 fireEvent.click(ui.getByRole("button",{name:/^Status:/}));
 fireEvent.click(ui.getByRole("option",{name:"Pending"}));
 assert.equal(ui.queryByRole("button",{name:"student@example.invalid"}),null);
 fireEvent.click(ui.getByRole("button",{name:"waiting@example.invalid"}));
 const student=ui.getByRole("dialog",{name:"Student details"});
 assert.ok(within(student).getByRole("heading",{name:"waiting@example.invalid"}));
 assert.equal(within(student).queryByRole("button",{name:"Revoke"}),null);
 assert.equal(within(student).queryByRole("button",{name:"Edit student usage limits"}),null);
 fireEvent.click(within(student).getByRole("button",{name:"Close Student details"}));
 assert.equal(ui.queryByRole("dialog"),null);
});

test("Design 06 CSV still distinguishes preview from mutation, reuses the batch key, and protects an unsaved invitation",async t=>{
 const sent:{path:string;body?:any}[]=[];
 const discarded:string[]=[];
 const confirm=window.confirm;
 window.confirm=message=>{discarded.push(message??"");return false;};
 t.after(()=>{window.confirm=confirm;});
 let failed=false;
 const request=async<T,>(path:string,body?:any):Promise<T>=>{
  if(path==="/invitations/bulk"){
   sent.push({path,body});
   if(body.confirm&&!failed){failed=true;throw new Error("Try again");}
   return {rows:[{row:1,email:"invite@synthetic.invalid",status:body.confirm?"invited":"ready"}],replayed:false} as T;
  }
  return {...studentDashboard,permissions:{...studentDashboard.permissions,invite:true}} as T;
 };
 const ui=render(<StudentsManagement presentation="admin" request={request} template={async()=>{}}/>);
 fireEvent.click(await ui.findByRole("button",{name:"Invitations"}));
 const invite=await ui.findByRole("button",{name:"Invite one student"});
 await waitFor(()=>assert.equal((invite as HTMLButtonElement).disabled,false));
 fireEvent.click(invite);
 fireEvent.change(ui.getByRole("textbox",{name:"Student email"}),{target:{value:"later@synthetic.invalid"}});
 fireEvent.click(ui.getByRole("button",{name:"Close Invite one student"}));
 assert.equal(discarded.length,1);
 assert.equal((ui.getByRole("textbox",{name:"Student email"}) as HTMLInputElement).value,"later@synthetic.invalid");
 window.confirm=()=>true;
 fireEvent.click(ui.getByRole("button",{name:"Close Invite one student"}));
 fireEvent.click(ui.getByRole("button",{name:"Import invitations"}));
 const csv="email\ninvite@synthetic.invalid";
 fireEvent.change(ui.getByLabelText("Student CSV"),{target:{files:[{size:csv.length,arrayBuffer:async()=>new TextEncoder().encode(csv).buffer}]}});
 const preview=ui.getByRole("button",{name:"Preview CSV"});
 await waitFor(()=>assert.equal((preview as HTMLButtonElement).disabled,false));
 fireEvent.click(preview);
 await ui.findByRole("cell",{name:"invite@synthetic.invalid"});
 const submit=ui.getByRole("button",{name:"Confirm and create eligible invitations"});
 await waitFor(()=>assert.equal((submit as HTMLButtonElement).disabled,false));
 fireEvent.click(submit);
 await ui.findByRole("alert");
 await waitFor(()=>assert.equal((submit as HTMLButtonElement).disabled,false));
 fireEvent.click(submit);
 await ui.findByRole("cell",{name:"Invited"});
 assert.deepEqual(sent[0],{path:"/invitations/bulk",body:{csv,batch:null,confirm:false}});
 assert.equal(sent[1].body.confirm,true);
 assert.match(sent[1].body.batch,/^[0-9a-f-]{36}$/i);
 assert.deepEqual(sent[2],sent[1]);
});

test("Design 06 usage limit drawer sends zero and unlimited using the original contract",async()=>{
 const sent:unknown[]=[];
 const request=async<T,>(path:string,body?:unknown):Promise<T>=>{
  if(path==="/limits"){if(body)sent.push(body);return studentUsage as T;}
  return {...studentDashboard,permissions:{...studentDashboard.permissions,limits:true}} as T;
 };
 const ui=render(<StudentsManagement presentation="admin" request={request} template={async()=>{}}/>);
 fireEvent.click(await ui.findByRole("button",{name:"Default limits"}));
 const weekly=(await ui.findByRole("spinbutton",{name:"Weekly questions value"})) as HTMLInputElement;
 assert.equal(weekly.value,"0");
 fireEvent.click(ui.getByRole("button",{name:/^Daily questions mode:/}));
 fireEvent.click(ui.getByRole("option",{name:"Unlimited"}));
 fireEvent.click(ui.getByRole("button",{name:"Save usage limits"}));
 await waitFor(()=>assert.deepEqual(sent,[{limits:{questions_day:null,questions_week:0}}]));
});

test("Branding presets and derived reading tokens meet the existing 4.5 contrast contract",()=>{
 function luminance(hex:string){
  return [.2126,.7152,.0722].reduce((total,f,index)=>{
   const value=parseInt(hex.slice(1+2*index,3+2*index),16)/255;
   return total+f*(value<=.04045?value/12.92:((value+.055)/1.055)**2.4);
  },0);
 }
 for(const preset of brandPresets)for(const mode of MODES){
  const colors=preset.palettes[mode];
  for(const key of COLORS)assert.equal(colorIssue(mode,colors[key]),"");
  const tokens=deriveBrandTokens(mode,colors.primary,colors.secondary);
  for(const ink of ["--tenant-accent","--tenant-ink","--tenant-muted"] as const)
   for(const surface of ["--tenant-base","--tenant-surface","--tenant-control","--tenant-glass"] as const){
    const a=luminance(tokens[ink]), b=luminance(tokens[surface]);
    assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,preset.label+" "+mode+" "+ink);
   }
 }
});

test("Admin Design 07 preview retains device, local draft and safe interactions across appearance, save and publish",async t=>{
 const oldMatchMedia=globalThis.matchMedia;
 globalThis.matchMedia=(()=>({matches:false})) as typeof matchMedia;
 t.after(()=>{globalThis.matchMedia=oldMatchMedia});
 let current:BrandConfig={display_name:"City University",...DEFAULT_COLORS};
 let published:PublishedBrand={...current,version:0,has_logo:false};
 let draft:(BrandConfig&{has_logo:boolean})|null=null;
 let revision=0;
 const calls:unknown[]=[];
 async function request<T>(input?:unknown){
  calls.push(input);
  if(input){
   const payload=input as {action:string;revision:number;config?:BrandConfig;logo_action?:string};
   assert.equal(payload.revision,revision);
   if(payload.action==="save"){
    assert.equal(payload.logo_action,"keep");
    assert.ok(payload.config);
    current=payload.config;draft={...current,has_logo:false};
   }else{
    assert.equal(payload.action,"publish");
    assert.ok(draft);published={...draft,version:1};draft=null;
   }
   revision++;
   return {} as T;
  }
  return {published,draft,revision,defaults:{display_name:"City University",...DEFAULT_COLORS},
   history:published.version?[{...published,published_at:"2026-11-25T08:00:00Z"}]:[],
   permissions:{write:true,publish:true}} as T;
 }
 const ui=render(<BrandingTheme root="/synthetic-city" presentation="admin" request={request} loadLogo={async()=>new Blob()}/>);
 const preview=within(await ui.findByRole("region",{name:"Student Chat preview"}));
 assert.equal(ui.getByRole("button",{name:"Publish Theme"}).hasAttribute("disabled"),true);
 fireEvent.click(ui.getByRole("button",{name:"Crimson"}));
 assert.equal(preview.getByRole("button",{name:"Laptop"}).getAttribute("aria-pressed"),"true");
 const textbox=preview.getByRole("textbox",{name:"Message"}) as HTMLTextAreaElement;
 fireEvent.change(textbox,{target:{value:"Only local preview text"}});
 fireEvent.click(preview.getByRole("button",{name:"Mobile"}));
 fireEvent.click(preview.getByRole("button",{name:"Dark"}));
 assert.equal(textbox.value,"Only local preview text");
 assert.equal(preview.getByRole("button",{name:"Dark"}).getAttribute("aria-pressed"),"true");
 assert.equal(localStorage.getItem("uniflyleaf.theme"),null);
 assert.equal(ui.container.querySelector(".student-preview-mobile")?.getAttribute("data-brand-custom"),"true");
 fireEvent.click(preview.getByRole("button",{name:"Send message"}));
 assert.equal(textbox.value,"");
 assert.ok(preview.getByText("Preview message cleared. Nothing was sent."));
 assert.deepEqual(calls,[undefined]);
 const swatch=ui.getByRole("button",{name:"Choose light mode primary color"});
 fireEvent.click(swatch);
 const popup=ui.getByRole("dialog",{name:"Light Mode primary color picker"});
 assert.ok(within(popup).getByRole("slider",{name:"Hue"}));
 fireEvent.keyDown(swatch,{key:"Escape"});
 assert.equal(swatch.getAttribute("aria-expanded"),"false");
 fireEvent.change(ui.getByRole("textbox",{name:"University display name"}),{target:{value:"City Campus"}});
 fireEvent.click(ui.getByRole("button",{name:"Save Draft"}));
 await waitFor(()=>assert.equal(ui.getByRole("button",{name:"Publish Theme"}).hasAttribute("disabled"),false));
 assert.equal(published.display_name,"City University");
 fireEvent.click(ui.getByRole("button",{name:"Publish Theme"}));
 assert.ok(await ui.findByText("Theme published."));
 assert.equal(published.display_name,"City Campus");
 assert.equal(published.light.primary,"#67172d");
 assert.equal(preview.getByRole("button",{name:"Mobile"}).getAttribute("aria-pressed"),"true");
 assert.equal(preview.getByRole("button",{name:"Dark"}).getAttribute("aria-pressed"),"true");
 await act(async()=>{fireEvent.click(ui.getByRole("button",{name:"Published versions"}));});
 assert.ok(ui.getByRole("list"));
});

test('pilot model label accepts only the backend mock/live enums and never guesses', () => {
  assert.equal(providerModeLabel('mock'), 'Local mock');
  assert.equal(providerModeLabel('live'), 'Live AI');
  for (const input of ['unknown','LIVE',null,undefined,{mode:'live'}]) {
    assert.equal(providerModeLabel(input), 'AI mode not verified');
  }
});

test('audience clarification uses the ordinary composer and profile continuation stays accessible',()=>{
 const clicks:string[]=[];
 const {queryByRole,getByRole,rerender}=render(<ClarificationContinuation
  context={{clarification_reason:'student_audience'}} language="ar" busy={false} resume={()=>clicks.push('resume')}/>);
 assert.equal(queryByRole('button'),null);
 rerender(<ClarificationContinuation context={{clarification_reason:'audience_confirmation'}} language="ar"
  busy={false} resume={()=>clicks.push('resume')}/>);
 fireEvent.click(getByRole('button',{name:'متابعة بعد تأكيد صفتي الدراسية'}));
 rerender(<ClarificationContinuation language="en" busy resume={()=>clicks.push('resume')}/>);
 assert.ok(getByRole('button',{name:'Continue after updating my academic profile'}).hasAttribute('disabled'));
 assert.deepEqual(clicks,['resume']);
});

test('the active chat is restored only when the active university returns the same owned conversation',()=>{
 const id='79000000-0000-4000-8000-000000000071';
 rememberActiveChat('city',id);
 assert.equal(ownedActiveChat('city',[{id}]),id);
 assert.equal(ownedActiveChat('city',[]),null);
 assert.equal(ownedActiveChat('city',[{id}]),null);
 rememberActiveChat('city',id);
 assert.equal(ownedActiveChat('other',[{id}]),null);
 rememberActiveChat('city',id);
 rememberActiveChat('city',null);
 assert.equal(ownedActiveChat('city',[{id}]),null);
});

test("restored student chat keeps branding and announcement in their intended slots and uses the existing appearance preference",async t=>{
 const oldMedia=globalThis.matchMedia;
 globalThis.matchMedia=(()=>({matches:false,addEventListener(){},removeEventListener(){}})) as unknown as typeof matchMedia;
 t.after(()=>{globalThis.matchMedia=oldMedia});
 const originalScope=window.localStorage.getItem("uniflyleaf.theme");
 const composer={demo:false,value:"",change:()=>{},send:()=>{},busy:false,options:null,university:"city",chooseUniversity:()=>{},error:"",retry:()=>{}};
 const loadProfile=async()=>({student_audience:"international" as const,state:"confirmed"});
 function Surface({name,logo}:{name:string;logo:string}){
  const [mode,setMode]=usePilotAppearance();
  return <PilotStudentSurface name={name} image={logo} mode={mode} setMode={setMode} composer={composer}
   onStart={()=>{}} extras={<section aria-label="Student announcement slot">University notice</section>}
   settings={{name:"Test student",university:name,remaining:3,loadProfile,signOut:()=>{},usage:{
    configured:true,defaults:{},overrides:{},timezone:"Asia/Kuala_Lumpur",
    effective:{questions_day:10,questions_week:null,questions_month:null,conversations_day:4,conversations_week:null,conversations_month:null},
    periods:{day:{questions:7,conversations:2,resets_at:"2026-11-28T00:00:00+08:00"}},
   }}}/>;
 }
 const ui=render(<Surface name="City University Malaysia" logo="/city-logo.png"/>);
 const sidebar=ui.getByRole("complementary");
 assert.equal(within(sidebar).getByRole("img",{name:"City University Malaysia"}).getAttribute("src"),"/city-logo.png");
 assert.equal(ui.getAllByRole("img",{name:"UniFlyleaf"}).length,1);
 assert.ok(sidebar.contains(ui.getByRole("img",{name:"UniFlyleaf"})));
 const main=ui.getByRole("main");
 const welcome=ui.getByRole("heading",{name:"Welcome to City University Malaysia"});
 assert.equal(welcome.closest(".welcome")?.querySelector("img"),null);
 assert.ok(ui.getByText("Ask anything about your university, its policies, instructions, and academic guidelines."));
 const announcement=ui.getByRole("region",{name:"Student announcement slot"});
 assert.ok(welcome.compareDocumentPosition(announcement)&4);
 assert.ok(announcement.compareDocumentPosition(main.querySelector(".composer")!)&4);
 assert.equal(ui.queryByRole("button",{name:"Sign out"}),null);
 fireEvent.click(ui.getByRole("button",{name:"Settings"}));
 const settings=ui.getByRole("dialog",{name:"Settings"});
 fireEvent.click(within(settings).getByRole("button",{name:"Dark Mode"}));
 assert.equal(within(settings).getByRole("button",{name:"Dark Mode"}).getAttribute("aria-pressed"),"true");
 fireEvent.click(within(settings).getByRole("button",{name:"Usage"}));
 assert.equal(within(settings).getByRole("progressbar",{name:"Daily Questions"}).getAttribute("aria-valuetext"),"7 / 10 used");
 assert.equal(within(settings).getByRole("progressbar",{name:"Questions Remaining"}).getAttribute("aria-valuetext"),"3 left");
 assert.equal(within(settings).getByRole("progressbar",{name:"Daily Conversation Limit"}).getAttribute("aria-valuetext"),"2 / 4 used");
 fireEvent.click(within(settings).getByRole("button",{name:"Academic Profile"}));
 assert.ok(await within(settings).findByText("International"));
 assert.equal(within(settings).queryByText("Faculty"),null);
 assert.equal(within(settings).getAllByRole("button",{name:"Sign out"}).length,1);
 fireEvent.click(within(settings).getByRole("button",{name:"Close settings"}));
 ui.rerender(<Surface name="Second university" logo="/second-logo.png"/>);
 assert.equal(ui.getByRole("img",{name:"Second university"}).getAttribute("src"),"/second-logo.png");
 assert.ok(ui.getByRole("heading",{name:"Welcome to Second university"}));
 if(originalScope===null)window.localStorage.removeItem("uniflyleaf.theme");
 else window.localStorage.setItem("uniflyleaf.theme",originalScope);
});

test("restored student reference navigates distinct source IDs and never requests a locked PDF",async()=>{
 const first:StudentCitation={id:"first",title:"Handbook",pdf_page:7,version:2,quote:"Authorized excerpt.",source_url:"/cite/first"};
 const second:StudentCitation={...first,id:"next",pdf_page:34,quote:"Next cited passage.",source_url:"/cite/next"};
 const calls:string[]=[];
 function Panel(){
  const [index,setIndex]=useState(0);
  const citations=[first,second];
  return <StudentReference selection={{citations,index,source:citations[index]}} university="City University Malaysia"
   close={()=>{}} select={setIndex} openOriginal={async source=>{calls.push(source.id);throw Error("not allowed")}}/>;
 }
 const ui=render(<Panel/>);
 assert.ok(ui.getByText("Authorized excerpt."));
 fireEvent.click(ui.getByRole("button",{name:"Original PDF"}));
 assert.ok(ui.getByText(/university has not made this original available/i));
 assert.deepEqual(calls,[]);
 fireEvent.click(ui.getByRole("button",{name:"UniFlyleaf View"}));
 fireEvent.click(ui.getByRole("button",{name:"Expand reference"}));
 assert.equal(ui.getByRole("button",{name:"Reduce reference"}).getAttribute("aria-pressed"),"true");
 fireEvent.click(ui.getByRole("button",{name:"Next cited source"}));
 assert.ok(ui.getByText("Next cited passage."));
 assert.ok(ui.getByText("PDF page 34"));
 assert.equal(ui.queryByRole("link"),null);
});

test("published image references open the authorized original and can switch back to the quote",async()=>{
 const source:StudentCitation={id:"directory",title:"FOIT contact notice",version:1,kind:"knowledge",
  quote:"Verified directory entry.",source_url:"/cite/directory",image_url:"/cite/directory/image"};
 const calls:string[]=[];
 const ui=render(<StudentReference selection={{source,citations:[source],index:0}} university="City University Malaysia"
  close={()=>{}} select={()=>{}} openOriginal={async picked=>{
   calls.push(picked.image_url!);
   return {url:"blob:local-authorized-image",type:"image/png"};
  }}/>);
 const original=await ui.findByRole("img",{name:"Original FOIT contact notice"});
 assert.equal(original.getAttribute("src"),"blob:local-authorized-image");
 assert.deepEqual(calls,["/cite/directory/image"]);
 fireEvent.click(ui.getByRole("button",{name:"UniFlyleaf View"}));
 assert.ok(ui.getByText("Verified directory entry."));
});

test("authorized PDF can open at the cited page even if the inline viewer fails",async()=>{
 const source:StudentCitation={id:"guide",title:"Handbook",version:1,pdf_page:7,quote:"Credit load.",
  source_url:"/cite/guide",pdf_url:"/cite/guide/pdf"};
 const ui=render(<StudentReference selection={{source,citations:[source],index:0}} university="City University Malaysia"
  close={()=>{}} select={()=>{}} openOriginal={async()=>({url:"blob:local-authorized-guide",type:"application/pdf"})}/>);
 fireEvent.click(ui.getByRole("button",{name:"Original PDF"}));
 const original=await ui.findByRole("link",{name:"Open PDF in new tab"});
 assert.equal(original.getAttribute("href"),"blob:local-authorized-guide#page=7");
});

test("student citations are inline and keep distinct identities on the same page",()=>{
 const opened:string[]=[];
 const first:StudentCitation={id:"doc1-page7",title:"Restricted title 1",quote:"First",source_url:"/one",pdf_page:7,version:3};
 const second:StudentCitation={...first,id:"doc2-page7",title:"Restricted title 2",source_url:"/two",version:4};
 const third:StudentCitation={...first,id:"image",title:"Poster",source_url:"/image",pdf_page:null,image_url:"/image-original"};
 const ui=render(<Message turn={{question:"Example?",answer:"Keep this answer visible.",progress:[]}}
  processing={false} citations={[first,second,third].map((source,index)=>({id:source.id,label:studentCitationLabel(source),
   accessibleLabel:index<2?`PDF p. 7, reference ${index+1}`:undefined,selected:index===1,open:()=>opened.push(source.id)}))}/>);
 const answer=ui.getByRole("group",{name:"UniFlyleaf response"});
 const paragraph=answer.querySelector("p")!;
 const pages=within(paragraph).getAllByRole("button",{name:/PDF p\. 7/});
 assert.deepEqual(pages.map(button=>button.textContent),["PDF p. 7","PDF p. 7"]);
 assert.equal(pages[1].getAttribute("aria-pressed"),"true");
 fireEvent.click(pages[1]);fireEvent.click(pages[0]);
 fireEvent.click(within(paragraph).getByRole("button",{name:"Image"}));
 assert.deepEqual(opened,["doc2-page7","doc1-page7","image"]);
 assert.doesNotMatch(ui.container.textContent||"",/Restricted title|Version|doc1-page7/);
});


test('Pilot proxy response stays safe for gateway text and malformed JSON',async()=>{
 for(const response of [
  new Response('An error occurred in the upstream gateway',{status:504}),
  new Response('<!doctype html><h1>Gateway failed</h1>',{status:502,headers:{'Content-Type':'text/html'}}),
  new Response('An error occurred',{status:502,headers:{'Content-Type':'application/json'}}),
  new Response('null',{headers:{'Content-Type':'application/json'}})
 ])await assert.rejects(readPilotJson(response),error=>error instanceof PilotRequestError&&
  error.code==='unavailable'&&!error.message.includes('Gateway')&&!error.message.includes('JSON'));
 const ready=await readPilotJson<{index:string}>(new Response('{"index":"ready"}',{
  headers:{'Content-Type':'application/json; charset=utf-8'}}));
 assert.equal(ready.index,'ready');
 await assert.rejects(readPilotJson(new Response('{"error":"Please sign in","code":"sign_in_required"}',{
  status:401,headers:{'Content-Type':'application/json'}})),
  error=>error instanceof PilotRequestError&&error.code==='sign_in_required'&&error.status===401);
});

test('Pilot proxy response deadline cancels the transport and returns a retryable failure',async()=>{
 let used:AbortSignal|undefined;
 await assert.rejects(withPilotDeadline(signal=>{
  used=signal;
  return new Promise(()=>{});
 },5),error=>error instanceof PilotRequestError&&error.code==='unavailable');
 assert.equal(used?.aborted,true);
 assert.equal(await withPilotDeadline(async()=>17,500),17);
});

test('Pilot proxy response composer can keep a draft while the index warms',()=>{
 let sent=0;
 const props={demo:false,value:'How can I withdraw?',change:()=>{},send:()=>{sent++},
  busy:false,options:{model:'Live AI',universities:[{id:'city',name:'City'}]},university:'city',
  chooseUniversity:()=>{},error:'',retry:()=>{}};
 const view=render(<Composer {...props} sendPaused status="Preparing your university sources."/>);
 const field=view.getByRole('textbox',{name:'Message'}) as HTMLTextAreaElement;
 const button=view.getByRole('button',{name:'Send message'}) as HTMLButtonElement;
 assert.equal(field.disabled,false);
 assert.equal(field.value,props.value);
 assert.equal(button.disabled,true);
 assert.match(view.getByRole('status').textContent??'',/Preparing/);
 fireEvent.keyDown(field,{key:'Enter'});
 assert.equal(sent,0);
 view.rerender(<Composer {...props}/>);
 fireEvent.click(button);
 assert.equal(sent,1);
});
