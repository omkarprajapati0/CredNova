import { useMemo } from "react";
import axios from "axios";
import { useAuth, useClerk } from "@clerk/react";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export function useApi() {
  const { getToken } = useAuth();
  const { signOut } = useClerk();
  return useMemo(() => {
    const inst = axios.create({ baseURL: API, timeout: 60000 });
    inst.interceptors.request.use(async (cfg) => {
      const token = await getToken();
      if (token) cfg.headers.Authorization = `Bearer ${token}`;
      return cfg;
    });
    inst.interceptors.response.use((r) => r, (e) => {
      // A manager signed this session out: end it here too instead of failing every request.
      if (e?.response?.status === 401 && /signed out/i.test(e.response.data?.detail || "")) {
        sessionStorage.setItem("cn-signed-out", "1");
        signOut({ redirectUrl: "/sign-in" });
      }
      return Promise.reject(e);
    });
    return inst;
  }, [getToken, signOut]);
}

export const publicApi = axios.create({ baseURL: API, timeout: 30000 });

export function apiError(e) {
  if (!e?.response) return "Network error – check your connection and try again.";
  const d = e.response.data?.detail;
  if (e.response.status === 429 && typeof d !== "string") return "Too many requests – please wait a moment and try again.";
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => `${(x.loc || []).slice(-1)[0]}: ${x.msg}`).join("; ");
  if (d?.message) return d.missing_columns ? `${d.message}: ${d.missing_columns.join(", ")}` : d.message;
  return `Request failed (${e.response.status})`;
}
