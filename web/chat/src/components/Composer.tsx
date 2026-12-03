import {Selector} from "./Selector";
import {ArrowUp, Landmark, Layers} from "lucide-react";

export type ChatOptions = {model: string; universities: {id: string; name: string}[]};
type Props = {
  demo: boolean; value: string; change: (value: string) => void; send: () => void; busy: boolean;
  options: ChatOptions | null; university: string; chooseUniversity: (id: string) => void;
  error: string; retry: () => void; sendPaused?: boolean; status?: string;
};

export function Composer({demo,value, change, send, busy, options, university, chooseUniversity, error, retry, sendPaused = false, status}: Props) {
  return <footer className="composer">
    <form onSubmit={event => { event.preventDefault(); if (!sendPaused) send(); }}>
      <textarea aria-label="Message" rows={2} maxLength={1000} placeholder="Ask me anything…"
        value={value} onChange={event => change(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (!busy && !sendPaused && (demo || options) && value.trim()) send();
          }
        }}/>
      <div className="composer-controls">
        <Selector label="AI model" icon={<Layers/>} disabled={!options||busy} value={options?.model??""} options={options?[{value:options.model,label:options.model}]:[]} onChange={()=>{}}/>
        <Selector label="University handbook" icon={<Landmark/>} disabled={!options||busy} value={university} options={options?.universities.map(item=>({value:item.id,label:item.name}))??[]} onChange={chooseUniversity}/>
        <button type="submit" className="send" aria-label="Send message" disabled={(!demo && !options) || busy || sendPaused || !value.trim()}><ArrowUp/></button>
      </div>
    </form>
    {demo && <small>Local design preview</small>}
    {!demo && !error && status && <small role="status">{status}</small>}
    {!demo && error && <small role="alert">{error} {!options && <button onClick={retry}>Retry</button>}</small>}
    <i>AI can make mistakes (not official product)</i>
  </footer>;
}
