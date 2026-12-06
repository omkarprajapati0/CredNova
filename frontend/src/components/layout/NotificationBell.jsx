import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useApi } from "@/lib/api";
import { useRealtimeInterval } from "@/context/RealtimeContext";
import { fmtDateTime } from "@/lib/format";

export default function NotificationBell() {
  const api = useApi();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data } = useQuery({
    queryKey: ["notifications"],
    queryFn: async () => (await api.get("/notifications")).data,
    refetchInterval: useRealtimeInterval(20000),
  });
  const markRead = async (ids = []) => {
    await api.post("/notifications/read", { ids });
    qc.invalidateQueries({ queryKey: ["notifications"] });
  };
  const items = data?.items || [];
  const latestId = items[0]?.id;
  const seen = useRef(null);
  useEffect(() => {
    if (seen.current && latestId && latestId !== seen.current) {
      ["dash-agent", "dash-manager", "cases", "case"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    }
    seen.current = latestId || seen.current;
  }, [latestId, qc]);
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button className="relative rounded-full p-2 text-slate-300 hover:bg-white/5" aria-label="Notifications" data-testid="notification-bell">
          <Bell className="h-5 w-5" />
          {data?.unread > 0 && (
            <span data-testid="notification-unread-count" className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-red-500 px-1 text-[10px] font-bold text-white">
              {data.unread > 99 ? "99+" : data.unread}
            </span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[340px] border-slate-700 bg-[#0d1329] p-0" data-testid="notification-panel">
        <div className="flex items-center justify-between border-b border-white/5 px-4 py-3">
          <span className="text-sm font-semibold">Notifications</span>
          <button onClick={() => markRead()} className="flex items-center gap-1 text-xs text-sky-400 hover:text-sky-300" data-testid="notification-mark-all">
            <CheckCheck className="h-3.5 w-3.5" />Mark all read
          </button>
        </div>
        <div className="max-h-[380px] overflow-y-auto">
          {items.length === 0 && <p className="p-6 text-center text-xs text-slate-400">You're all caught up.</p>}
          {items.map((n) => (
            <button key={n.id} data-testid={`notification-item-${n.id}`}
              onClick={() => { markRead([n.id]); if (n.link) nav(n.link); }}
              className={`block w-full border-b border-white/5 px-4 py-3 text-left transition-colors hover:bg-white/5 ${n.read ? "opacity-60" : ""}`}>
              <div className="flex items-center gap-2">
                {!n.read && <span className="h-2 w-2 rounded-full bg-violet-400" />}
                <span className="text-sm font-semibold text-slate-100">{n.title}</span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">{n.message}</p>
              <p className="mt-1 text-[10px] text-slate-500">{fmtDateTime(n.created_at)}</p>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
