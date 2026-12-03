import {useEffect,useState,type ReactNode} from "react";
import {CircleCheck,Sparkles,ChevronDown} from "lucide-react";
import {Accordion,AccordionItem,AccordionTrigger,AccordionContent} from "./accordion";
import {cn} from "../../lib/utils";
export function ChatReasoning({processing,partsInAccordion,renderMessagePart,defaultValue,className}:{processing:boolean;partsInAccordion:string[];renderMessagePart:(part:string)=>ReactNode;defaultValue:string;className?:string}){
const [value,setValue]=useState(defaultValue);
useEffect(()=>{setValue(processing?"progress":"")},[processing]);
return <Accordion type="single" collapsible value={value} onValueChange={setValue} className={cn("reason",className)}><AccordionItem value="progress"><AccordionTrigger>{processing?<Sparkles/>:<CircleCheck/>}{processing?"Reasoning…":"Done reasoning."}<ChevronDown className="chevron"/></AccordionTrigger><AccordionContent><ol>{partsInAccordion.map(part=><li key={part}>{renderMessagePart(part)}</li>)}</ol></AccordionContent></AccordionItem></Accordion>;
}
