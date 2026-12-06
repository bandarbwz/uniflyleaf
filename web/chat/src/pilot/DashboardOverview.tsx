import {adminHref} from "./UniversityAdminShell";
import {useEffect, useState, type ReactNode} from "react";
import {ArrowRight, BookOpen, ChartNoAxesColumn, CircleCheck, CircleHelp, Database, Layers, Users} from "lucide-react";
import {CommercialDetails, type CommercialSeats, type SubscriptionSummary} from "./UniversityCommercialSummary";
import {outcomeLabel, type OutcomeCounts, type OutcomeGroup} from "./QuestionsAnalyticsCharts";
import {useAdminCardMotion} from "./useAdminCardMotion";
import {ActivityChart, AnimatedNumber, TopicDonut, TrendIndicator, type DailyActivity, type TopicCount} from "./AdminOverviewCharts";

export type Overview = {
  university: string;
  credit_balance: {available: number; allocated: number} | null;
  subscription?: SubscriptionSummary | null;
  commercial_seats?: CommercialSeats | null;
  active_students: number;
  received?: number;
  outcomes?: OutcomeCounts;
  knowledge_status?: Partial<Record<keyof typeof statusLabels, number>>;
  recent_activity?: {category: string; label: string; at: string}[];
  answered: number;
  unanswered: number;
  activity: DailyActivity[];
  topics?: TopicCount[];
};

const statusLabels = {
  drafts: "Drafts", in_review: "In review", approved: "Approved", published: "Currently published",
  scheduled: "Scheduled", superseded: "Superseded", expired: "Expired", withdrawn: "Withdrawn",
} as const;
const overviewTime = new Intl.DateTimeFormat("en-MY", {
  dateStyle:"medium", timeStyle:"short", timeZone:"Asia/Kuala_Lumpur",
});
function SeatUse({label, seat}: {label: string; seat: CommercialSeats["student"]}) {
  return <div><dt>{label} seat utilization</dt><dd>
    {seat.occupied+seat.reserved} of {seat.effective_limit} effective seats committed
    <small> ({seat.occupied} occupied, {seat.reserved} reserved)</small>
  </dd></div>;
}

function Metric({label, caption, value, icon, children}: {
  label: string; caption?: string; value?: number; icon: ReactNode; children?: ReactNode;
}) {
  return <div className="admin-glass admin-metric" data-admin-card-motion="tilt">
    <dt><span className="admin-metric-icon">{icon}</span>{label}</dt>
    <dd>{value === undefined ? children : <AnimatedNumber value={value}/>}</dd>
    {caption && <dd className="admin-metric-caption">{caption}</dd>}
    {value !== undefined && <dd className="admin-metric-trend">
      <TrendIndicator current={value}/>
    </dd>}
  </div>;
}

function Shortcut({students = false, value}: {students?: boolean; value?: number}) {
  const Icon = students ? Users : BookOpen;
  return <section className="admin-glass admin-shortcut" data-admin-card-motion="tilt">
    <div>
      <h2><Icon aria-hidden="true"/>{students ? "Students Management" : "Academic Catalog"}</h2>
      {value === undefined ? <p>Faculties, programmes and intakes</p> :
        <p><strong><AnimatedNumber value={value}/></strong><span>
          {students ? value === 1 ? "Active student" : "Active students" : value === 1 ? "Catalog entry" : "Catalog entries"}
        </span></p>}
      <a className="admin-pill" href={adminHref(students ? "students" : "academic-catalog")}>
        {students ? "View Students" : "Manage Catalog"}<ArrowRight aria-hidden="true"/>
      </a>
    </div>
  </section>;
}

function OverviewLoading() {
  return <div className="admin-overview" role="status" aria-label="Loading university overview">
    <span className="admin-visually-hidden">Loading university overview…</span>
    {[["admin-metrics", 4], ["admin-chart-panels", 2], ["admin-shortcuts", 2]].map(([layout, count]) =>
      <div key={layout} className={String(layout)} aria-hidden="true">
        {Array.from({length: Number(count)}, (_, index) => <div className="admin-glass admin-skeleton" key={index}>
          <i/><i/><i/>
        </div>)}
      </div>)}
  </div>;
}

export function DashboardOverview({load, catalog, showStudents, refreshOnFocus = false}: {
  load: () => Promise<Overview>; catalog?: (signal: AbortSignal) => Promise<number>; showStudents?: boolean; refreshOnFocus?: boolean;
}) {
  const cardMotion = useAdminCardMotion<HTMLDivElement>();
  const [snapshot, setSnapshot] = useState<Overview | null>(null);
  const [catalogCount, setCatalogCount] = useState<number>();
  const [failure, setFailure] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(()=>{
    if(!refreshOnFocus)return;
    const refresh=()=>{if(!document.hidden)setAttempt(value=>value+1);};
    const interval=window.setInterval(refresh,30_000);
    window.addEventListener("focus",refresh);
    return()=>{window.clearInterval(interval);window.removeEventListener("focus",refresh);};
  },[refreshOnFocus]);
  useEffect(() => {
    let current = true;
    load().then(data => {
      if (current) setSnapshot(data);
    }, error => {
      if (current) setFailure(error instanceof Error ? error.message : "Overview is unavailable.");
    });
    return () => { current = false; };
  }, [load, attempt]);
  useEffect(() => {
    if (!catalog) return;
    const controller = new AbortController();
    catalog(controller.signal).then(value => {
      if (!controller.signal.aborted) setCatalogCount(value);
    }).catch(() => {});
    return () => controller.abort();
  }, [catalog]);

  if (failure) return <section className="admin-glass admin-overview-error">
    <p role="alert">{failure}</p>
    <button className="admin-pill" onClick={() => {
      setFailure("");
      setAttempt(value => value + 1);
    }}>Retry overview</button>
  </section>;
  if (!snapshot) return <OverviewLoading/>;

  const balance = snapshot.credit_balance;
  const creditPercent = balance?.allocated ? Math.max(0, Math.min(100, balance.available / balance.allocated * 100)) : 0;
  return <div className="admin-overview" ref={cardMotion}>
    <dl className="admin-metrics" aria-label="University metrics">
      <Metric label="University AI Credits" icon={<Database aria-hidden="true"/>}>
        {balance ? <>
          <span className="admin-credit-value"><AnimatedNumber value={balance.available}/> <small>/ {balance.allocated.toLocaleString("en-MY")}</small></span>
          <div className="admin-credit-track" role="progressbar" aria-label="Available share of allocated AI credits"
            aria-valuetext={balance.available + " available of " + balance.allocated + " allocated"} aria-valuenow={creditPercent}>
            <span style={{width: creditPercent + "%"}}/>
          </div>
        </> : <span className="admin-credit-unconfigured">Credit Balance Not Configured</span>}
      </Metric>
      <Metric label="Active Students" icon={<Users aria-hidden="true"/>} value={snapshot.active_students} caption="Current memberships"/>
      <Metric label="Answered Questions" icon={<CircleCheck aria-hidden="true"/>} value={snapshot.answered} caption="Last 7 days"/>
      <Metric label="Unanswered Questions" icon={<CircleHelp aria-hidden="true"/>} value={snapshot.unanswered}
        caption="Insufficient university sources · last 7 days"/>
    </dl>
    <div className="admin-chart-panels">
      <section className="admin-glass admin-overview-panel" aria-labelledby="pilot-activity-title">
        <header><ChartNoAxesColumn aria-hidden="true"/><div><h2 id="pilot-activity-title">Question Activity</h2>
          <p>Malaysia time (Asia/Kuala_Lumpur)</p></div><span className="admin-period">Last 7 Days</span></header>
        <ActivityChart activity={snapshot.activity}/>
      </section>
      <section className="admin-glass admin-overview-panel" aria-labelledby="pilot-topics-title">
        <header><Layers aria-hidden="true"/><h2 id="pilot-topics-title">Top Topics</h2></header>
        <TopicDonut topics={snapshot.topics??[]}/>
      </section>
    </div>
    {(catalog || showStudents) && <div className="admin-shortcuts">
      {catalog && <Shortcut value={catalogCount}/>}
      {showStudents && <Shortcut students value={snapshot.active_students}/>}
    </div>}
    {(snapshot.subscription || snapshot.commercial_seats) && <details className="admin-glass admin-commercial">
      <summary>Subscription, AI credits and seats</summary>
      <CommercialDetails subscription={snapshot.subscription} seats={snapshot.commercial_seats}/>
      {snapshot.commercial_seats && <dl className="pilot-platform-facts" aria-label="Seat utilization">
        <SeatUse label="Student" seat={snapshot.commercial_seats.student}/>
        <SeatUse label="Administrator" seat={snapshot.commercial_seats.administrator}/>
      </dl>}
    </details>}
    {snapshot.outcomes && <details className="admin-glass admin-commercial">
      <summary>Question outcomes · last 7 days</summary>
      {snapshot.received ? <dl className="pilot-platform-facts" aria-label="Question outcomes">
        <div><dt>Accepted requests</dt><dd>{snapshot.received}</dd></div>
        {Object.entries(snapshot.outcomes).map(([outcome, count]) => <div key={outcome}>
          <dt>{outcomeLabel(outcome as OutcomeGroup)}</dt><dd>{count}</dd>
        </div>)}
      </dl> : <p>No accepted requests in the last 7 days.</p>}
    </details>}
    {snapshot.knowledge_status && <details className="admin-glass admin-commercial">
      <summary>Knowledge Base status</summary>
      <dl className="pilot-platform-facts">
        {(Object.entries(statusLabels) as [keyof typeof statusLabels, string][]).map(([status,label]) =>
          <div key={status}><dt>{label}</dt><dd>{snapshot.knowledge_status?.[status]??0}</dd></div>)}
      </dl>
    </details>}
    {snapshot.recent_activity && <details className="admin-glass admin-commercial">
      <summary>Recent administrative activity</summary>
      {snapshot.recent_activity.length ? <ul className="qa-gap-list">
        {snapshot.recent_activity.map((event,index) => <li key={event.at+"-"+index}>
          <span><strong>{event.label}</strong> · {event.category}</span>
          <time dateTime={event.at}>{overviewTime.format(new Date(event.at))} MYT</time>
        </li>)}
      </ul> : <p>No administrative activity has been recorded yet.</p>}
    </details>}
  </div>;
}
