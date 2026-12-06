import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@clerk/react";
import { useApi } from "@/lib/api";

const MeCtx = createContext(null);
const GpsCtx = createContext(null);

export function MeProvider({ children }) {
  const api = useApi();
  const { userId } = useAuth();
  const qc = useQueryClient();
  const last = useRef(userId);
  useEffect(() => {
    if (last.current !== userId) { qc.clear(); last.current = userId; }
  }, [userId, qc]);
  const q = useQuery({ queryKey: ["me", userId], queryFn: async () => (await api.get("/me")).data, retry: 3, retryDelay: (n) => Math.min(1000 * 2 ** n, 5000), staleTime: 30000 });
  const me = q.data;
  const value = {
    me,
    loading: q.isLoading,
    error: q.error,
    refetch: q.refetch,
    isManager: me && ["manager_l1", "manager_l2"].includes(me.role),
    isL2: me?.role === "manager_l2",
    isAgent: me?.role === "agent",
  };
  return <MeCtx.Provider value={value}>{children}</MeCtx.Provider>;
}

export const useMe = () => useContext(MeCtx);

// GPS is opt-in: watching starts only when the agent switches it on and stops when switched off.
// For agents, switching GPS on means "on duty": the position is shared with managers (throttled) for nearest-agent allocation.
const SEND_EVERY_MS = 60000;
const SEND_MOVE_M = 150;

function metres(a, b) {
  const p = Math.PI / 180;
  const h = 0.5 - Math.cos((b.lat - a.lat) * p) / 2 + Math.cos(a.lat * p) * Math.cos(b.lat * p) * (1 - Math.cos((b.lng - a.lng) * p)) / 2;
  return 12742000 * Math.asin(Math.sqrt(h));
}

export function GpsProvider({ children }) {
  const api = useApi();
  const { me, isAgent } = useMe() || {};
  const [active, setActive] = useState(false);
  const [pos, setPos] = useState(null);
  const [error, setError] = useState("");
  const [lastSent, setLastSent] = useState(null);
  const watch = useRef(null);
  const sent = useRef(null);
  const resumed = useRef(false);
  const linked = isAgent && !!me?.agent;

  const setDuty = useCallback((on) => {
    if (!linked) return Promise.resolve();
    const req = api.post("/agents/me/duty", { on_duty: on });
    return on ? req : req.catch(() => {});
  }, [api, linked]);

  const stop = useCallback((silent) => {
    if (watch.current !== null && watch.current !== -1) navigator.geolocation.clearWatch(watch.current);
    watch.current = null;
    sent.current = null;
    setActive(false);
    setLastSent(null);
    if (silent !== true) setDuty(false);
  }, [setDuty]);

  const start = useCallback(() => {
    if (!navigator.geolocation) return setError("Geolocation is not supported on this device");
    if (watch.current !== null) return;
    setError("");
    watch.current = -1; // reserved while the duty call is in flight
    setDuty(true).then(() => {
      if (watch.current !== -1) return; // stopped meanwhile
      watch.current = navigator.geolocation.watchPosition(
      (p) => { setPos({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }); setActive(true); },
      (e) => { setError(e.code === 1 ? "Location permission denied" : "Location unavailable"); stop(); },
      { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 },
      );
    }).catch(() => {
      watch.current = null;
      setActive(false);
      setError("Could not go on duty – check your connection and try again");
    });
  }, [stop, setDuty]);

  // Share the live position while on duty, at most once a minute unless the agent moved noticeably.
  useEffect(() => {
    if (!linked || !active || !pos) return;
    const last = sent.current;
    if (last && Date.now() - last.t < SEND_EVERY_MS && metres(last, pos) < SEND_MOVE_M) return;
    sent.current = { ...pos, t: Date.now() };
    api.post("/agents/me/location", pos).then(() => setLastSent(new Date())).catch(() => { sent.current = null; });
  }, [api, linked, active, pos]);

  // Heartbeat: a stationary phone may stop firing updates, so re-send the last fix every minute while on duty.
  const posRef = useRef(null);
  useEffect(() => { posRef.current = pos; }, [pos]);
  useEffect(() => {
    if (!linked || !active) return undefined;
    const id = setInterval(() => {
      const p = posRef.current;
      if (!p) return;
      sent.current = { ...p, t: Date.now() };
      api.post("/agents/me/location", p).then(() => setLastSent(new Date())).catch(() => {});
    }, SEND_EVERY_MS);
    return () => clearInterval(id);
  }, [api, linked, active]);

  // Resume sharing after a reload if the agent was still on duty.
  useEffect(() => {
    if (resumed.current || !linked) return;
    resumed.current = true;
    if (me.agent.on_duty) start();
  }, [linked, me, start]);

  useEffect(() => () => { if (watch.current !== null && watch.current !== -1) navigator.geolocation.clearWatch(watch.current); }, []);
  const getOnce = useCallback(
    () => new Promise((resolve, reject) => {
      if (pos && active) return resolve(pos);
      if (!navigator.geolocation) return reject(new Error("Geolocation is not supported"));
      navigator.geolocation.getCurrentPosition(
        (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }),
        (e) => reject(new Error(e.code === 1 ? "Location permission denied" : "Location unavailable")),
        { enableHighAccuracy: true, timeout: 20000 },
      );
    }),
    [pos, active],
  );

  return <GpsCtx.Provider value={{ active, pos, error, start, stop, getOnce, lastSent, onDuty: linked && active }}>{children}</GpsCtx.Provider>;
}

export const useGps = () => useContext(GpsCtx);
