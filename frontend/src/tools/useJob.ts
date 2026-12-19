import { useCallback, useEffect, useRef, useState } from "react";
import type { Job } from "@/lib/types";
import { api } from "@/lib/api";
import { track } from "@/lib/analytics";
import { TERMINAL } from "@/components/JobResult";

type Saved = { jobId: string; token: string };

/** A running job: polled until it finishes. The retrieval token lives only in this tab's sessionStorage
 *  (cleared when the tab closes), so a refresh picks the job up again. */
export function useJob(storageKey: string, trackAs: string, onError: (msg: string) => void) {
  const [saved, setSaved] = useState<Saved | null>(() => {
    try { return JSON.parse(sessionStorage.getItem(storageKey) || "null"); } catch { return null; }
  });
  const [job, setJob] = useState<Job | null>(null);
  const timer = useRef<number>();

  const poll = useCallback(async (s: Saved) => {
    try {
      const j = await api<Job>(`/api/v1/jobs/${s.jobId}`, { headers: { "X-Retrieval-Token": s.token } });
      setJob(j);
      if (TERMINAL.has(j.state)) {
        if (j.state === "COMPLETED") track("processing_completed", { tool: trackAs });
        if (j.state === "FAILED") track("processing_failed", { tool: trackAs });
        return;
      }
      timer.current = window.setTimeout(() => poll(s), 1500);
    } catch {
      sessionStorage.removeItem(storageKey);
      setSaved(null);
      setJob(null);
    }
  }, [storageKey, trackAs]);

  useEffect(() => {
    if (saved) poll(saved);
    return () => window.clearTimeout(timer.current);
  }, [saved, poll]);

  const started = (j: Job, token: string) => {
    const s = { jobId: j.id, token };
    sessionStorage.setItem(storageKey, JSON.stringify(s));
    setJob(j);
    setSaved(s);
    track("processing_started", { tool: trackAs });
  };
  const clear = () => {
    sessionStorage.removeItem(storageKey);
    window.clearTimeout(timer.current);
    setSaved(null);
    setJob(null);
  };
  const cancel = async () => {
    if (!saved) return;
    try { setJob(await api<Job>(`/api/v1/jobs/${saved.jobId}/cancel`, { method: "POST", headers: { "X-Retrieval-Token": saved.token } })); }
    catch (e) { onError((e as Error).message); }
  };
  const deleteNow = async () => {
    if (!saved) return;
    try { await api(`/api/v1/jobs/${saved.jobId}`, { method: "DELETE", headers: { "X-Retrieval-Token": saved.token } }); clear(); }
    catch (e) { onError((e as Error).message); }
  };
  return { job, token: saved?.token ?? null, started, clear, cancel, deleteNow };
}

/** POST multipart form data with upload progress; resolves with the created job or rejects with the server's message. */
export function uploadForm(url: string, fd: FormData, headers: Record<string, string>, onProgress: (pct: number) => void) {
  return new Promise<{ job: Job; retrieval_token: string }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    Object.entries(headers).forEach(([k, v]) => xhr.setRequestHeader(k, v));
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let data: { job?: Job; retrieval_token?: string; detail?: string } = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* non-JSON error */ }
      if (xhr.status === 201 && data.job && data.retrieval_token) resolve({ job: data.job, retrieval_token: data.retrieval_token });
      else reject(new Error(typeof data.detail === "string" ? data.detail : `Upload failed (${xhr.status}).`));
    };
    xhr.onerror = () => reject(new Error("Network error during upload."));
    xhr.send(fd);
  });
}
