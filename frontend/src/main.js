import { jsx as _jsx, jsxs as _jsxs, Fragment as _Fragment } from "react/jsx-runtime";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, BarChart3, HeartPulse, LayoutDashboard, Map, Radio, ShoppingBag, Users } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import "./styles.css";
const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
const STORE = "ST1008";
const pages = [
    ["Overview", LayoutDashboard], ["Live Events", Radio], ["Funnel", BarChart3],
    ["Heatmap", Map], ["Anomalies", AlertTriangle], ["Store Health", HeartPulse],
];
const get = async (path) => {
    const response = await fetch(`${API}${path}`);
    if (!response.ok)
        throw new Error("Service unavailable");
    return response.json();
};
const fmt = (n) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(n || 0);
function App() {
    const client = useQueryClient();
    const [page, setPage] = useState("Overview");
    const metrics = useQuery({ queryKey: ["metrics"], queryFn: () => get(`/stores/${STORE}/metrics`), refetchInterval: 5000 });
    const funnel = useQuery({ queryKey: ["funnel"], queryFn: () => get(`/stores/${STORE}/funnel`), refetchInterval: 5000 });
    const heatmap = useQuery({ queryKey: ["heatmap"], queryFn: () => get(`/stores/${STORE}/heatmap`), refetchInterval: 5000 });
    const anomalies = useQuery({ queryKey: ["anomalies"], queryFn: () => get(`/stores/${STORE}/anomalies`), refetchInterval: 5000 });
    const events = useQuery({ queryKey: ["events"], queryFn: () => get(`/stores/${STORE}/events?limit=80`), refetchInterval: 4000 });
    const health = useQuery({ queryKey: ["health"], queryFn: () => get("/health"), refetchInterval: 5000 });
    const [trend, setTrend] = useState([]);
    useEffect(() => {
        const socket = new WebSocket(`${API.replace(/^http/, "ws")}/ws`);
        socket.onmessage = () => client.invalidateQueries();
        socket.onopen = () => socket.send("dashboard-ready");
        return () => socket.close();
    }, [client]);
    useEffect(() => {
        if (metrics.data)
            setTrend(old => [...old.slice(-13), { time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }), visitors: metrics.data.unique_visitors, queue: metrics.data.queue_depth, conversion: metrics.data.conversion_rate * 100, revenue: metrics.data.revenue }]);
    }, [metrics.data]);
    return _jsxs("div", { className: "shell", children: [_jsxs("aside", { children: [_jsxs("div", { className: "brand", children: [_jsx("div", { className: "brand-mark", children: _jsx(Activity, { size: 19 }) }), _jsxs("div", { children: [_jsx("b", { children: "Store Intelligence" }), _jsx("span", { children: "Retail operations" })] })] }), _jsx("nav", { children: pages.map(([label, Icon]) => _jsxs("button", { className: page === label ? "active" : "", onClick: () => setPage(label), children: [_jsx(Icon, { size: 17 }), label] }, label)) }), _jsxs("div", { className: "sidebar-foot", children: [_jsx("span", { className: "live-dot" }), " Live system", _jsx("div", { children: "Brigade Road \u00B7 ST1008" })] })] }), _jsxs("main", { children: [_jsxs("header", { children: [_jsxs("div", { children: [_jsx("h1", { children: page }), _jsx("p", { children: "Brigade Road \u00B7 Bangalore \u00B7 Live intelligence" })] }), _jsxs("div", { className: "status", children: [_jsx("span", { className: "live-dot" }), "Realtime"] })] }), page === "Overview" && _jsx(Overview, { metrics: metrics.data || {}, trend: trend }), page === "Live Events" && _jsx(Events, { rows: events.data?.events || [] }), page === "Funnel" && _jsx(Funnel, { stages: funnel.data?.stages || [] }), page === "Heatmap" && _jsx(Heatmap, { zones: heatmap.data?.zones || [] }), page === "Anomalies" && _jsx(Anomalies, { rows: anomalies.data?.anomalies || [] }), page === "Store Health" && _jsx(Health, { health: health.data || {} })] })] });
}
function Overview({ metrics, trend }) {
    const cards = [
        ["Active visitors", metrics.active_visitors, Users], ["Total visitors", metrics.unique_visitors, Users],
        ["Conversion rate", `${fmt(metrics.conversion_rate * 100)}%`, ShoppingBag], ["Revenue", `₹${fmt(metrics.revenue)}`, BarChart3],
        ["Queue depth", metrics.queue_depth, Activity], ["Avg dwell", `${fmt(metrics.avg_dwell / 1000)}s`, Activity],
    ];
    return _jsxs(_Fragment, { children: [_jsx("section", { className: "cards", children: cards.map(([label, value, Icon]) => _jsxs("article", { className: "metric", children: [_jsxs("div", { children: [_jsx("span", { children: label }), _jsx("strong", { children: value || 0 })] }), _jsx(Icon, { size: 18 })] }, label)) }), _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Live operating trend" }), _jsx("span", { children: "5-second refresh" })] }), _jsx("div", { className: "chart", children: _jsx(ResponsiveContainer, { width: "100%", height: "100%", children: _jsxs(AreaChart, { data: trend, children: [_jsx("defs", { children: _jsxs("linearGradient", { id: "visitors", x1: "0", x2: "0", y1: "0", y2: "1", children: [_jsx("stop", { offset: "5%", stopColor: "#6d5dfc", stopOpacity: .35 }), _jsx("stop", { offset: "95%", stopColor: "#6d5dfc", stopOpacity: 0 })] }) }), _jsx(CartesianGrid, { stroke: "#e8e9ef", vertical: false }), _jsx(XAxis, { dataKey: "time", tick: { fontSize: 11 } }), _jsx(YAxis, { tick: { fontSize: 11 } }), _jsx(Tooltip, {}), _jsx(Area, { type: "monotone", dataKey: "visitors", stroke: "#6d5dfc", fill: "url(#visitors)", strokeWidth: 2 }), _jsx(Area, { type: "monotone", dataKey: "queue", stroke: "#ee7752", fillOpacity: 0, strokeWidth: 2 })] }) }) })] })] });
}
function Events({ rows }) { return _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Live event stream" }), _jsxs("span", { children: [rows.length, " recent events"] })] }), _jsxs("table", { children: [_jsx("thead", { children: _jsxs("tr", { children: [_jsx("th", { children: "Timestamp" }), _jsx("th", { children: "Event" }), _jsx("th", { children: "Visitor" }), _jsx("th", { children: "Zone" }), _jsx("th", { children: "Camera" }), _jsx("th", { children: "Confidence" })] }) }), _jsx("tbody", { children: rows.map((r) => _jsxs("tr", { children: [_jsx("td", { children: new Date(r.timestamp).toLocaleTimeString() }), _jsx("td", { children: _jsx("b", { children: r.event_type }) }), _jsx("td", { children: r.visitor_id }), _jsx("td", { children: r.zone_id || "—" }), _jsx("td", { children: r.camera_id }), _jsxs("td", { children: [fmt(r.confidence * 100), "%"] })] }, r.event_id)) })] })] }); }
function Funnel({ stages }) { return _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Session-based conversion funnel" }), _jsx("span", { children: "Re-entry deduplicated" })] }), _jsx("div", { className: "funnel", children: stages.map((s, i) => _jsxs("div", { className: "funnel-row", style: { width: `${100 - i * 14}%` }, children: [_jsx("b", { children: s.stage }), _jsx("strong", { children: s.count }), _jsxs("span", { children: [s.drop_off_percent, "% drop-off"] })] }, s.stage)) })] }); }
function Heatmap({ zones }) { return _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Zone engagement heatmap" }), _jsx("span", { children: "Normalized visit intensity" })] }), _jsx("div", { className: "zone-grid", children: zones.map((z) => _jsxs("article", { className: "zone", style: { background: `rgba(109,93,252,${.08 + z.normalized_score / 150})` }, children: [_jsx("b", { children: z.zone_id }), _jsx("strong", { children: z.normalized_score }), _jsxs("span", { children: [z.visits, " visits \u00B7 ", fmt(z.avg_dwell / 1000), "s dwell \u00B7 ", z.data_confidence] })] }, z.zone_id)) })] }); }
function Anomalies({ rows }) { return _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Operational anomaly center" }), _jsxs("span", { children: [rows.length, " active"] })] }), rows.length === 0 ? _jsx(Empty, { text: "No active anomalies" }) : rows.map((r) => _jsxs("article", { className: "anomaly", children: [_jsx(AlertTriangle, { size: 18 }), _jsxs("div", { children: [_jsxs("b", { children: [r.type, " \u00B7 ", r.severity] }), _jsx("p", { children: r.message }), _jsx("span", { children: r.suggested_action })] })] }, `${r.type}-${r.message}`))] }); }
function Health({ health }) { return _jsxs("section", { className: "panel", children: [_jsxs("div", { className: "panel-head", children: [_jsx("h2", { children: "Service and feed health" }), _jsx("span", { children: "On-call view" })] }), _jsx("div", { className: "health-grid", children: ["api", "postgresql", "redis"].map(k => _jsxs("article", { children: [_jsx("span", { children: k }), _jsx("b", { children: health[k] || "checking" })] }, k)) }), health.feeds?.map((f) => _jsxs("article", { className: "feed", children: [_jsx("b", { children: f.store_id }), _jsx("span", { children: f.last_event_timestamp ? new Date(f.last_event_timestamp).toLocaleString() : "No events received" }), _jsx("em", { children: f.warning || "HEALTHY" })] }, f.store_id))] }); }
function Empty({ text }) { return _jsxs("div", { className: "empty", children: [_jsx(Activity, { size: 24 }), _jsx("b", { children: text }), _jsx("span", { children: "Incoming events will appear here automatically." })] }); }
createRoot(document.getElementById("root")).render(_jsx(QueryClientProvider, { client: new QueryClient(), children: _jsx(App, {}) }));
