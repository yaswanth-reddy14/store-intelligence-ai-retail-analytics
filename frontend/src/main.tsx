import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, BarChart3, HeartPulse, LayoutDashboard, Map, Radio, ShoppingBag, Users } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import "./styles.css";

const API = (import.meta.env.VITE_API_URL?.trim() || "/api").replace(/\/+$/, "");
const STORE = "ST1008";
const pages = [
  ["Overview", LayoutDashboard], ["Live Events", Radio], ["Funnel", BarChart3],
  ["Heatmap", Map], ["Anomalies", AlertTriangle], ["Store Health", HeartPulse],
] as const;
const get = async (path: string) => {
  const response = await fetch(`${API}${path}`);
  if (!response.ok) throw new Error("Service unavailable");
  return response.json();
};
const fmt = (n: number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(n || 0);

function App() {
  const client = useQueryClient();
  const [page, setPage] = useState("Overview");
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: () => get(`/stores/${STORE}/metrics`), refetchInterval: 5000 });
  const funnel = useQuery({ queryKey: ["funnel"], queryFn: () => get(`/stores/${STORE}/funnel`), refetchInterval: 5000 });
  const heatmap = useQuery({ queryKey: ["heatmap"], queryFn: () => get(`/stores/${STORE}/heatmap`), refetchInterval: 5000 });
  const anomalies = useQuery({ queryKey: ["anomalies"], queryFn: () => get(`/stores/${STORE}/anomalies`), refetchInterval: 5000 });
  const events = useQuery({ queryKey: ["events"], queryFn: () => get(`/stores/${STORE}/events?limit=80`), refetchInterval: 4000 });
  const health = useQuery({ queryKey: ["health"], queryFn: () => get("/health"), refetchInterval: 5000 });
  const [trend, setTrend] = useState<any[]>([]);
  useEffect(() => {
    const wsURL = new URL(`${API.startsWith("/") ? "" : API}/ws`, location.origin);
    wsURL.protocol = wsURL.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(wsURL);
    socket.onmessage = () => client.invalidateQueries();
    socket.onopen = () => socket.send("dashboard-ready");
    return () => socket.close();
  }, [client]);
  useEffect(() => {
    if (metrics.data) setTrend(old => [...old.slice(-13), { time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }), visitors: metrics.data.unique_visitors, queue: metrics.data.queue_depth, conversion: metrics.data.conversion_rate * 100, revenue: metrics.data.revenue }]);
  }, [metrics.data]);

  return <div className="shell">
    <aside>
      <div className="brand"><div className="brand-mark"><Activity size={19} /></div><div><b>Store Intelligence</b><span>Retail operations</span></div></div>
      <nav>{pages.map(([label, Icon]) => <button className={page === label ? "active" : ""} onClick={() => setPage(label)} key={label}><Icon size={17} />{label}</button>)}</nav>
      <div className="sidebar-foot"><span className="live-dot" /> Live system<div>Brigade Road · ST1008</div></div>
    </aside>
    <main>
      <header><div><h1>{page}</h1><p>Brigade Road · Bangalore · Live intelligence</p></div><div className="status"><span className="live-dot" />Realtime</div></header>
      {metrics.isError && <p className="panel" role="alert">The dashboard API is unavailable. It will retry automatically.</p>}
      {page === "Overview" && metrics.data && <Overview metrics={metrics.data} trend={trend} />}
      {page === "Overview" && metrics.isPending && <p className="panel" role="status">Loading store metrics…</p>}
      {page === "Live Events" && <Events rows={events.data?.events || []} />}
      {page === "Funnel" && <Funnel stages={funnel.data?.stages || []} />}
      {page === "Heatmap" && <Heatmap zones={heatmap.data?.zones || []} />}
      {page === "Anomalies" && <Anomalies rows={anomalies.data?.anomalies || []} />}
      {page === "Store Health" && <Health health={health.data || {}} />}
    </main>
  </div>;
}

function Overview({ metrics, trend }: any) {
  const cards = [
    ["Active visitors", metrics.active_visitors, Users], ["Total visitors", metrics.unique_visitors, Users],
    ["Conversion rate", `${fmt(metrics.conversion_rate * 100)}%`, ShoppingBag], ["Revenue", `₹${fmt(metrics.revenue)}`, BarChart3],
    ["Queue depth", metrics.queue_depth, Activity], ["Avg dwell", `${fmt(metrics.avg_dwell / 1000)}s`, Activity],
  ];
  return <><section className="cards">{cards.map(([label, value, Icon]: any) => <article className="metric" key={label}><div><span>{label}</span><strong>{value || 0}</strong></div><Icon size={18} /></article>)}</section>
  <section className="panel"><div className="panel-head"><h2>Live operating trend</h2><span>5-second refresh</span></div><div className="chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={trend}><defs><linearGradient id="visitors" x1="0" x2="0" y1="0" y2="1"><stop offset="5%" stopColor="#6d5dfc" stopOpacity={.35}/><stop offset="95%" stopColor="#6d5dfc" stopOpacity={0}/></linearGradient></defs><CartesianGrid stroke="#e8e9ef" vertical={false}/><XAxis dataKey="time" tick={{fontSize:11}}/><YAxis tick={{fontSize:11}}/><Tooltip/><Area type="monotone" dataKey="visitors" stroke="#6d5dfc" fill="url(#visitors)" strokeWidth={2}/><Area type="monotone" dataKey="queue" stroke="#ee7752" fillOpacity={0} strokeWidth={2}/></AreaChart></ResponsiveContainer></div></section></>;
}
function Events({ rows }: any) { return <section className="panel"><div className="panel-head"><h2>Live event stream</h2><span>{rows.length} recent events</span></div><table><thead><tr><th>Timestamp</th><th>Event</th><th>Visitor</th><th>Zone</th><th>Camera</th><th>Confidence</th></tr></thead><tbody>{rows.map((r:any) => <tr key={r.event_id}><td>{new Date(r.timestamp).toLocaleTimeString()}</td><td><b>{r.event_type}</b></td><td>{r.visitor_id}</td><td>{r.zone_id || "—"}</td><td>{r.camera_id}</td><td>{fmt(r.confidence * 100)}%</td></tr>)}</tbody></table></section> }
function Funnel({ stages }: any) { return <section className="panel"><div className="panel-head"><h2>Session-based conversion funnel</h2><span>Re-entry deduplicated</span></div><div className="funnel">{stages.map((s:any, i:number) => <div className="funnel-row" style={{width:`${100 - i*14}%`}} key={s.stage}><b>{s.stage}</b><strong>{s.count}</strong><span>{s.drop_off_percent}% drop-off</span></div>)}</div></section> }
function Heatmap({ zones }: any) { return <section className="panel"><div className="panel-head"><h2>Zone engagement heatmap</h2><span>Normalized visit intensity</span></div><div className="zone-grid">{zones.map((z:any) => <article className="zone" style={{background:`rgba(109,93,252,${.08 + z.normalized_score/150})`}} key={z.zone_id}><b>{z.zone_id}</b><strong>{z.normalized_score}</strong><span>{z.visits} visits · {fmt(z.avg_dwell/1000)}s dwell · {z.data_confidence}</span></article>)}</div></section> }
function Anomalies({ rows }: any) { return <section className="panel"><div className="panel-head"><h2>Operational anomaly center</h2><span>{rows.length} active</span></div>{rows.length === 0 ? <Empty text="No active anomalies" /> : rows.map((r:any) => <article className="anomaly" key={`${r.type}-${r.message}`}><AlertTriangle size={18}/><div><b>{r.type} · {r.severity}</b><p>{r.message}</p><span>{r.suggested_action}</span></div></article>)}</section> }
function Health({ health }: any) { return <section className="panel"><div className="panel-head"><h2>Service and feed health</h2><span>On-call view</span></div><div className="health-grid">{["api","postgresql","redis"].map(k => <article key={k}><span>{k}</span><b>{health[k] || "checking"}</b></article>)}</div>{health.feeds?.map((f:any) => <article className="feed" key={f.store_id}><b>{f.store_id}</b><span>{f.last_event_timestamp ? new Date(f.last_event_timestamp).toLocaleString() : "No events received"}</span><em>{f.warning || "HEALTHY"}</em></article>)}</section> }
function Empty({text}:{text:string}) { return <div className="empty"><Activity size={24}/><b>{text}</b><span>Incoming events will appear here automatically.</span></div> }

createRoot(document.getElementById("root")!).render(<QueryClientProvider client={new QueryClient()}><App /></QueryClientProvider>);
