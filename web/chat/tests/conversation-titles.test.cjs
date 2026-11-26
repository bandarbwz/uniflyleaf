const assert=require('node:assert/strict');
const path=require('node:path');
const {test}=require('node:test');
const {buildSync}=require('esbuild');
const bundle=buildSync({
 entryPoints:[path.join(__dirname,'../src/lib/conversations.ts')],bundle:true,
 platform:'node',format:'cjs',write:false,
}).outputFiles[0].text;
const localModule={exports:{}};
new Function('module','exports',bundle)(localModule,localModule.exports);
const {studentConversationTitle}=localModule.exports;
test('student titles are short, stable, multilingual, and do not reproduce a whole question',()=>{
 assert.equal(studentConversationTitle("I can't register"), 'Register');
 assert.equal(studentConversationTitle("What's the minimum CGPA for graduation?"), 'Graduation');
 assert.equal(studentConversationTitle("Can I enter my exam late?"), 'Late Exam');
 assert.equal(studentConversationTitle("كيف أسجل المواد؟"), 'أسجل المواد');
 assert.equal(studentConversationTitle("me@example.edu"), 'New Chat');
 assert.equal(studentConversationTitle(undefined), 'New Chat');
 assert.ok(studentConversationTitle("Please tell me the available bus timetable schedules").split(/\s+/u).length<=2);
 assert.ok(studentConversationTitle("x".repeat(70)).length<=22);
});
