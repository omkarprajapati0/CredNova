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
  const q = useQuery({ queryKey: ["me", userId], queryFn: async () => (await api.get("/me")).data, retry: 2, staleTime: 30000 });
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
export function GpsProvider({ children }) {
  const [active, setActive] = useState(false);
  const [pos, setPos] = useState(null);
  const [error, setError] = useState("");
  const watch = useRef(null);

  const stop = useCallback(() => {
    if (watch.current !== null) navigator.geolocation.clearWatch(watch.current);
    watch.current = null;
    setActive(false);
  }, []);

  const start = useCallback(() => {
    if (!navigator.geolocation) return setError("Geolocation is not supported on this device");
    setError("");
    watch.current = navigator.geolocation.watchPosition(
      (p) => { setPos({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }); setActive(true); },
      (e) => { setError(e.code === 1 ? "Location permission denied" : "Location unavailable"); stop(); },
      { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 },
    );
  }, [stop]);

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

  useEffect(() => () => stop(), [stop]);
  return <GpsCtx.Provider value={{ active, pos, error, start, stop, getOnce }}>{children}</GpsCtx.Provider>;
}

export const useGps = () => useContext(GpsCtx);
