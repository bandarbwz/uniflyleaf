import {ArrowUp, Landmark, Layers} from "lucide-react";

export type ChatOptions = {model: string; universities: {id: string; name: string}[]};
type Props = {
  demo: boolean; value: string; change: (value: string) => void; send: () => void; busy: boolean;
  options: ChatOptions | null; university: string; chooseUniversity: (id: string) => void;
  error: string; retry: () => void;
};

export function Composer({demo,value, change, send, busy, options, university, chooseUniversity, error, retry}: Props) {
  return <footer className="composer">
    <form onSubmit={event => { event.preventDefault(); send(); }}>
      <textarea aria-label="Message" rows={2} maxLength={1000} placeholder="Ask me anything…"
        value={value} onChange={event => change(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (!busy && (demo || options) && value.trim()) send();
          }
        }}/>
      <div className="composer-controls">
        <label><Layers/><select aria-label="AI model" disabled={!options || busy} value={options?.model ?? ""} onChange={()=>{}}>
          <option value={options?.model ?? ""}>{options?.model ?? "AI model"}</option>
        </select></label>
        <label><Landmark/><select aria-label="University handbook" disabled={!options || busy} value={university}
          onChange={event => chooseUniversity(event.target.value)}>
          {!options && <option value="">University handbook</option>}
          {options?.universities.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <button type="submit" className="send" aria-label="Send message" disabled={(!demo && !options) || busy || !value.trim()}><ArrowUp/></button>
      </div>
    </form>
    {demo && <small>Local design preview</small>}
    {!demo && error && <small role="alert">{error} {!options && <button onClick={retry}>Retry</button>}</small>}
    <i>AI can make mistakes (not official product)</i>
  </footer>;
}
