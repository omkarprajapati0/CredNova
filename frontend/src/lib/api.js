import { useMemo } from "react";
import axios from "axios";
import { useAuth } from "@clerk/react";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export function useApi() {
  const { getToken } = useAuth();
  return useMemo(() => {
    const inst = axios.create({ baseURL: API, timeout: 60000 });
    inst.interceptors.request.use(async (cfg) => {
      const token = await getToken();
      if (token) cfg.headers.Authorization = `Bearer ${token}`;
      return cfg;
    });
    return inst;
  }, [getToken]);
}

export const publicApi = axios.create({ baseURL: API, timeout: 30000 });

export function apiError(e) {
  if (!e?.response) return "Network error – check your connection and try again.";
  const d = e.response.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => `${(x.loc || []).slice(-1)[0]}: ${x.msg}`).join("; ");
  if (d?.message) return d.missing_columns ? `${d.message}: ${d.missing_columns.join(", ")}` : d.message;
  return `Request failed (${e.response.status})`;
}
