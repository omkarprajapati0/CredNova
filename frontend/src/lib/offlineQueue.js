import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useApi, apiError } from "@/lib/api";

const KEY = "riq-offline-queue";
const read = () => JSON.parse(localStorage.getItem(KEY) || "[]");
const write = (q) => {
  localStorage.setItem(KEY, JSON.stringify(q));
  window.dispatchEvent(new Event("riq-queue"));
};

export const newClientId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

// Post an activity; when offline, queue it (with its client_id so the server dedupes on replay).
export async function postOrQueue(api, path, body) {
  const payload = { ...body, client_id: body.client_id || newClientId() };
  if (!navigator.onLine) {
    write([...read(), { path, body: payload, queued_at: new Date().toISOString() }]);
    return { queued: true };
  }
  try {
    return (await api.post(path, payload)).data;
  } catch (e) {
    if (!e.response) {
      write([...read(), { path, body: payload, queued_at: new Date().toISOString() }]);
      return { queued: true };
    }
    throw e;
  }
}

export function useOfflineQueue() {
  const api = useApi();
  const [pending, setPending] = useState(read().length);
  const [online, setOnline] = useState(navigator.onLine);

  const sync = useCallback(async () => {
    const q = read();
    if (!q.length || !navigator.onLine) return;
    const left = [];
    let ok = 0;
    for (const item of q) {
      try {
        await api.post(item.path, item.body);
        ok += 1;
      } catch (e) {
        if (!e.response) left.push(item);
        else toast.error(`Queued activity rejected: ${apiError(e)}`);
      }
    }
    write(left);
    if (ok) toast.success(`Synced ${ok} offline activit${ok === 1 ? "y" : "ies"}`);
  }, [api]);

  useEffect(() => {
    const upd = () => setPending(read().length);
    const on = () => { setOnline(true); sync(); };
    const off = () => setOnline(false);
    window.addEventListener("riq-queue", upd);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    sync();
    return () => {
      window.removeEventListener("riq-queue", upd);
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, [sync]);

  return { pending, online, sync };
}
