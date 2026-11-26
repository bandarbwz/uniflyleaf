import {useEffect, useId, useLayoutEffect, useRef, useState} from "react";
import {ArrowDownRight, ArrowRight, ArrowUpRight, Tag} from "lucide-react";

export type DailyActivity = {day: string; answered: number; unanswered: number};
type Series = "answered" | "unanswered";
const seriesLabels = {answered: "Answered", unanswered: "Unanswered"};
const series = Object.keys(seriesLabels) as Series[];
const dateLabel = new Intl.DateTimeFormat("en-MY", {day: "numeric", month: "short", timeZone: "UTC"});
const fullDate = new Intl.DateTimeFormat("en-MY", {dateStyle: "long", timeZone: "UTC"});
const percentage = new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 1});
const chartDate = (day: string, format = dateLabel) => format.format(new Date(day + "T00:00:00Z"));

export function AnimatedNumber({value}: {value: number}) {
  const [shown, setShown] = useState(typeof matchMedia === "function" &&
    !matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : value);
  const displayed = useRef(shown);
  useEffect(() => {
    function show(number: number) {
      displayed.current = number;
      setShown(number);
    }
    if (typeof matchMedia !== "function") { show(value); return; }
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    function sync() {
      cancelAnimationFrame(frame);
      const from = displayed.current;
      if (reduced.matches || from === value) { show(value); return; }
      const start = performance.now();
      function step(now: number) {
        const progress = Math.min(1, (now - start) / 760);
        show(Math.round(from + (value - from) * (1 - (1 - progress) ** 3)));
        if (progress < 1) frame = requestAnimationFrame(step);
      }
      frame = requestAnimationFrame(step);
    }
    sync();
    reduced.addEventListener("change", sync);
    return () => { cancelAnimationFrame(frame); reduced.removeEventListener("change", sync); };
  }, [value]);
  return <span aria-label={shown === value ? undefined : String(value)}>{shown.toLocaleString("en-MY")}</span>;
}

export function TrendIndicator({current, previous, lowerIsBetter = false}: {
  current: number; previous?: number; lowerIsBetter?: boolean;
}) {
  if (previous === undefined || previous <= 0 || !Number.isFinite(previous) || !Number.isFinite(current)) {
    return <span className="admin-trend" title="Comparable historical data is unavailable">
      <ArrowRight aria-hidden="true"/><span>Trend unavailable</span>
    </span>;
  }
  const change = (current - previous) / previous;
  const Icon = change > 0 ? ArrowUpRight : change < 0 ? ArrowDownRight : ArrowRight;
  const tone = change === 0 ? "neutral" : (current < previous) === lowerIsBetter ? "positive" : "attention";
  return <span className="admin-trend" data-tone={tone}>
    <Icon aria-hidden="true"/>{change === 0 ? "Unchanged" : (change > 0 ? "+" : "") + percentage.format(change)}
  </span>;
}

function TopicEmpty() {
  return <div className="admin-chart-empty">
    <div className="admin-empty-icon" data-topics={true}><Tag aria-hidden="true"/></div>
    <strong>Topic classification data is not available yet.</strong>
  </div>;
}

export function ActivityChart({activity}: {activity: DailyActivity[]}) {
  if (!Array.isArray(activity) || activity.length === 0) {
    return <p className="admin-chart-detail" role="status">Question activity is unavailable.</p>;
  }
  return <ActivityPlot activity={activity}/>;
}

function ActivityPlot({activity}: {activity: DailyActivity[]}) {
  const gradient = useId();
  const reveal = useId();
  const svgRef = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({width: 628, height: 156});
  const [visible, setVisible] = useState<Record<Series, boolean>>({answered: true, unanswered: true});
  const [focus, setFocus] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  useLayoutEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    function resize() {
      const bounds = svg!.getBoundingClientRect();
      if (bounds.width < 160 || bounds.height < 90) return;
      const width = Math.round(bounds.width), height = Math.round(bounds.height);
      setSize(current => current.width === width && current.height === height ? current : {width, height});
    }
    resize();
    if (typeof ResizeObserver !== "function") return;
    const observer = new ResizeObserver(resize);
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  const usable = series.filter(name => visible[name]);
  const highest = Math.max(1, ...activity.flatMap(day => usable.map(name => day[name])));
  const step = Math.max(1, Math.ceil(highest / 4));
  const topTick = highest < 4 ? highest : step * 4;
  const ticks = Array.from({length: topTick / step + 1}, (_, index) => index * step);
  const widestValue = String(topTick).length;
  const box = {left: Math.max(28, 12 + 7 * widestValue), right: size.width - 21, top: 12, bottom: size.height - 23};
  const x = (index: number) => activity.length < 2 ? (box.left + box.right) / 2
    : box.left + index * (box.right - box.left) / (activity.length - 1);
  const y = (value: number) => box.bottom - value * (box.bottom - box.top) / topTick;
  const cursor = hover ?? focus;
  const activeDay = activity.find(day => day.day === cursor);
  const hint = activity.some(day => day.answered || day.unanswered)
    ? "Focus or hover over a date for exact counts."
    : "No answered or unanswered questions in this period.";
  const activeIndex = activeDay ? activity.indexOf(activeDay) : -1;
  const summary = (day: DailyActivity) => chartDate(day.day, fullDate) +
    " · " + day.answered + " answered · " + day.unanswered + " unanswered";

  return <div className="admin-activity-chart">
    <div className="admin-chart-plot" onPointerLeave={() => setHover(null)}>
      <svg ref={svgRef} className="admin-activity-svg" viewBox={`0 0 ${size.width} ${size.height}`} aria-hidden="true">
        <defs>
          <clipPath id={reveal}><rect className="admin-chart-reveal" width={size.width} height={size.height}/></clipPath>
          {series.map(name => <linearGradient key={name} id={gradient+name} x2="0" y2="1">
            <stop className={"admin-series-" + name} stopColor="currentColor" stopOpacity=".24"/>
            <stop offset="1" className={"admin-series-" + name} stopColor="currentColor" stopOpacity=".02"/>
          </linearGradient>)}
        </defs>
        {ticks.map(value => <g key={value}>
          <line className="admin-chart-guide" x1={box.left} x2={box.right} y1={y(value)} y2={y(value)}/>
          <text x={box.left - 9} y={y(value) + 4} textAnchor="end">{value}</text>
        </g>)}
        {activeIndex >= 0 && <line className="admin-chart-cursor" x1={x(activeIndex)} x2={x(activeIndex)}
          y1={box.top} y2={box.bottom}/>}
        <g clipPath={"url(#" + reveal + ")"}>
          {usable.map(name => {
            const points = activity.map((day, index) => x(index) + " " + y(day[name])).join(" L");
            const line = "M" + points;
            const area = line + " L" + box.right + " " + box.bottom + " H" + box.left + " Z";
            return <g key={name} className={"admin-series-" + name}>
              {activity.length > 1 && <>
                <path className="admin-chart-area" d={area} style={{d: 'path("' + area + '")'}}
                  fill={"url(#" + gradient + name + ")"}/>
                <path className="admin-chart-line" d={line} style={{d: 'path("' + line + '")'}} fill="none"/>
              </>}
              {activity.map((day, index) => <circle key={day.day} className="admin-chart-point"
                data-active={cursor === day.day}
                data-ring={name === "unanswered" && visible.answered && day.answered === day.unanswered}
                cx={x(index)} cy={y(day[name])}/>)}
            </g>;
          })}
        </g>
        {activity.map((day, index) => size.width < 300 && index % 2 !== 0 && index !== activity.length - 1 ? null :
          <text className="admin-chart-date" key={day.day} x={x(index)} y={size.height - 5}
            textAnchor="middle">{chartDate(day.day)}</text>)}
      </svg>
      <div className="admin-chart-hitbox">
        {activity.map((day, index) => <button key={day.day} type="button" aria-label={summary(day)}
          onFocus={() => setFocus(day.day)} onBlur={() => setFocus(null)}
          onPointerEnter={() => setHover(day.day)} onClick={() => setFocus(day.day)}
          style={{left: x(index) / size.width * 100 + "%"}}/>)}
      </div>
    </div>
    <div className="admin-chart-detail" data-active={!!activeDay}>
      <span key={activeDay?.day ?? "idle"}>{activeDay ? summary(activeDay) : hint}</span>
    </div>
    <div className="admin-chart-legend" role="group" aria-label="Question activity series">
      {series.map(name => <button type="button" key={name} aria-pressed={visible[name]}
        disabled={usable.length === 1 && visible[name]}
        onClick={() => setVisible(values => ({...values, [name]: !values[name]}))}>
        <i className={"admin-series-" + name}/>{seriesLabels[name]}
      </button>)}
    </div>
    <details className="admin-chart-values">
      <summary>View daily counts</summary>
      <table>
        <thead><tr><th scope="col">Date (MYT)</th><th scope="col">Answered</th><th scope="col">Unanswered</th></tr></thead>
        <tbody>{activity.map(day => <tr key={day.day}>
          <th scope="row">{chartDate(day.day)}</th><td>{day.answered}</td><td>{day.unanswered}</td>
        </tr>)}</tbody>
      </table>
    </details>
  </div>;
}

export type TopicCount = {id: string; label: string; count: number};

export function TopicDonut({topics}: {topics: TopicCount[]}) {
  const [hover, setHover] = useState<string | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [selection, setSelection] = useState<string | null>(null);
  const counts = topics.filter(topic => Number.isSafeInteger(topic.count) && topic.count > 0);
  const total = counts.reduce((sum, item) => sum + item.count, 0);
  const active = counts.find(topic => topic.id === (hover ?? focus ?? selection));
  if (!total) return <TopicEmpty/>;
  let start = 0;
  const describe = (topic: TopicCount) => topic.label + " · " + topic.count +
    " questions · " + percentage.format(topic.count / total);
  return <div className="admin-topic-chart">
    <div className="admin-donut">
      <svg viewBox="0 0 140 140" role="img" aria-label={active ? describe(active) : total + " classified questions"}
        onPointerLeave={() => setHover(null)}>
        <circle cx="70" cy="70" r="54" className="admin-donut-track"/>
        {counts.map((topic, index) => {
          const size = topic.count / total * 100;
          const offset = start;
          start += size;
          return <circle key={topic.id} className={"admin-donut-segment admin-donut-color-" + index % 5}
            cx="70" cy="70" r="54" transform="rotate(-90 70 70)" pathLength="100"
            strokeDasharray={size + " " + (100 - size)} strokeDashoffset={-offset}
            data-active={topic.id === active?.id} data-muted={Boolean(active && topic.id !== active.id)}
            onPointerEnter={() => setHover(topic.id)}
            onClick={() => setSelection(value => value === topic.id ? null : topic.id)}>
            <title>{describe(topic)}</title>
          </circle>;
        })}
      </svg>
      <div className="admin-donut-center"><strong>{active?.count ?? total}</strong>
        <span>{active ? percentage.format(active.count / total) : "Classified"}</span></div>
    </div>
    <div className="admin-donut-detail">{active ? describe(active) : total + " classified questions"}</div>
    <div className="admin-donut-legend" role="group" aria-label="Question topics">
      {counts.map((topic, index) => <button type="button" key={topic.id} title={describe(topic)}
        aria-label={describe(topic)} aria-pressed={topic.id === selection} data-active={topic.id === active?.id}
        onFocus={() => setFocus(topic.id)} onBlur={() => setFocus(null)}
        onPointerEnter={() => setHover(topic.id)} onPointerLeave={() => setHover(null)}
        onClick={() => setSelection(value => value === topic.id ? null : topic.id)}>
        <i className={"admin-donut-color-" + index % 5}/><span>{topic.label}</span>
        <strong>{percentage.format(topic.count / total)}</strong>
      </button>)}
    </div>
  </div>;
}
