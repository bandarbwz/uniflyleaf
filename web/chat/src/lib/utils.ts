export function cn(...names: (string | undefined | false)[]) {return names.filter(Boolean).join(" ")}
export const logo="../landing/components/footer-wordmark.png";
export const example="What is the sum of the first six positive even numbers?";
export const historyTitles=["Java Program Compilation","OOP Concepts Explanation","Data Structures in Java","University Policies","Exam Preparation Tips"];
export type Turn={question:string; answer:string; sources?:{pdf_page:number;quote:string}[]; calculation?:string; progress:string[]};
export type Conversation={id:string;title:string;turns:Turn[];pinned?:boolean;title_custom?:boolean;updated_at?:string};
export function previewAnswer(question:string):Turn {
 const numbers=Array.from({length:6},(_,i)=>2*(i+1));
 if(question.trim().toLowerCase()===example.toLowerCase()) return {question,answer:"The sum of the first six positive even numbers is "+numbers.reduce((a,b)=>a+b,0)+".",calculation:numbers.join(" + ")+" = 42",progress:["Received your question","Calculated the sum locally","Prepared the answer"]};
 return {question,answer:"This design preview supports the sample calculation. Open the + menu to try the example question.",progress:["Received your question","Checked available preview examples"]};
}
