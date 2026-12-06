import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from "react-leaflet";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { inr } from "@/lib/format";
import { RISK_COLORS } from "@/components/charts";

const Fit = ({ points }) => {
  const map = useMap();
  useEffect(() => {
    if (points.length) map.fitBounds(points.map((p) => [p.lat, p.lng]), { padding: [30, 30], maxZoom: 13 });
  }, [map, points]);
  return null;
};

// points: [{lat,lng,kind:'case'|'me'|'visit'|'agent'|'agent-area', risk, title, subtitle, link}]
const KIND_COLOR = { me: "#38bdf8", visit: "#a78bfa", agent: "#22c55e", "agent-area": "#94a3b8" };
export default function FieldMap({ points = [], height = 300 }) {
  const valid = points.filter((p) => p.lat != null && p.lng != null);
  return (
    <div style={{ height }} className="overflow-hidden rounded-xl" data-testid="field-map">
      <MapContainer center={[19.1, 72.95]} zoom={10} style={{ height: "100%", width: "100%" }} scrollWheelZoom={false}>
        <TileLayer
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        />
        <Fit points={valid} />
        {valid.map((p, i) => (
          <CircleMarker key={i} center={[p.lat, p.lng]} radius={p.kind === "me" || p.kind === "agent" ? 10 : p.radius || 8}
            pathOptions={{ color: KIND_COLOR[p.kind] || RISK_COLORS[p.risk] || "#8b5cf6", dashArray: p.kind === "agent-area" ? "4 4" : undefined,
              fillOpacity: p.kind === "agent-area" ? 0.25 : 0.75, weight: p.kind === "me" || p.kind === "agent" ? 3 : 2 }}>
            <Popup>
              <div className="text-xs">
                <div className="font-semibold">{p.title}</div>
                {p.subtitle && <div className="opacity-80">{p.subtitle}</div>}
                {p.amount !== undefined && <div>{inr(p.amount)}</div>}
                {p.link && <Link to={p.link} className="text-violet-300 underline">Open case</Link>}
                {p.kind === "case" && (
                  <a className="ml-2 text-sky-300 underline" target="_blank" rel="noreferrer"
                    href={`https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}`}>Navigate</a>
                )}
              </div>
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}
