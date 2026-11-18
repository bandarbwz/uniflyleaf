import {test,afterEach} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {render,fireEvent,cleanup,waitFor,act} from '@testing-library/react';
import {useState} from 'react';
import {Sidebar} from '../src/components/Sidebar';
import {Selector} from '../src/components/Selector';
import {ReferencePanel} from '../src/components/ReferencePanel';
import {SettingsDialog} from '../src/components/SettingsDialog';
import {Message} from '../src/components/Message';
import {ConfirmedProfiles} from '../src/lib/confirmed-profile';
import {automaticTitle,displayTitle,orderedChats} from '../src/lib/conversations';
import {saveName} from '../src/lib/account-data';
import {previewChats,savePreviewChats} from '../src/lib/preview-data';
import type {Conversation} from '../src/lib/utils';
afterEach(()=>{cleanup();localStorage.clear()});
const item:Conversation={id:'synthetic-only',title:'Late Exam Arrival',turns:[]};
const props={items:[item],active:'',open:true,onClose(){},onNew(){},onSelect(){},onFeedback(){},openSettings(){},manage:async()=>{}};
const sidebar=(extra={})=>render(<div className="workspace"><Sidebar {...props} {...extra}/></div>);
const profile=(name:string)=>({name,university:'City University Malaysia'});
const deferred=()=>{let resolve!:(value:ReturnType<typeof profile>)=>void;let reject!:(value:Error)=>void;const promise=new Promise<ReturnType<typeof profile>>((yes,no)=>{resolve=yes;reject=no});return{promise,resolve,reject}};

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
