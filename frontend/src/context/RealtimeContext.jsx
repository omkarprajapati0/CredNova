import { createContext, useContext, useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { useQueryClient } from "@tanstack/react-query";
import { API } from "@/lib/api";

const RealtimeCtx = createContext(false);

export function RealtimeProvider({ children }) {
  const { getToken, isSignedIn } = useAuth();
  const queryClient = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!isSignedIn) {
      setConnected(false);
      return undefined;
    }
    let active = true;
    let socket;
    let timer;
    let retry = 0;
    const connect = async () => {
      if (!API.startsWith("http")) return;
      try {
        const token = await getToken();
        if (!active) return;
        if (!token) throw new Error("No session token available");
        socket = new WebSocket(`${API.replace(/^http/, "ws")}/ws/updates`);
        socket.onopen = () => socket.send(JSON.stringify({ token }));
        socket.onmessage = (event) => {
          const message = JSON.parse(event.data);
          if (message.type === "ready") {
            retry = 0;
            setConnected(true);
          }
          if (message.type === "refresh") queryClient.invalidateQueries();
        };
        socket.onclose = () => {
          setConnected(false);
          if (active) {
            timer = setTimeout(connect, Math.min(1000 * 2 ** retry++, 30000));
          }
        };
        socket.onerror = () => socket.close();
      } catch (error) {
        console.warn("Live updates are unavailable; using the polling fallback.", error);
        setConnected(false);
        if (active) timer = setTimeout(connect, Math.min(1000 * 2 ** retry++, 30000));
      }
    };
    connect();
    return () => {
      active = false;
      clearTimeout(timer);
      socket?.close();
      setConnected(false);
    };
  }, [getToken, isSignedIn, queryClient]);

  return <RealtimeCtx.Provider value={connected}>{children}</RealtimeCtx.Provider>;
}

export function useRealtimeInterval(fallbackMs) {
  return useContext(RealtimeCtx) ? false : fallbackMs;
}
