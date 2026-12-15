import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "@/api/http";
import { uiRunProcessApi } from "@/api/webui";
import type { UiRunProcess } from "@/api/types";
import { assertUiRunIdentity, uiRunActive } from "./uiRunProcess";

type Recovery = { jobId: string; idempotencyKey: string; force: boolean };
const keyFor = (pid: string, caseId: string) => `ui-run-view:${pid}:${caseId}`;
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);
function readRecovery(key: string): Recovery | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || "null") as Recovery | null;
    return value && typeof value.idempotencyKey === "string" && value.idempotencyKey
      && typeof value.jobId === "string" && typeof value.force === "boolean" ? value : null;
  } catch { return null; }
}

export function useUiRunProcess(pid: string, caseId: string) {
  const api = useMemo(() => uiRunProcessApi(pid), [pid]);
  const storageKey = keyFor(pid, caseId);
  const [run, setRun] = useState<UiRunProcess | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState("");
  const [recovered, setRecovered] = useState(false);
  const current = useRef<UiRunProcess | null>(null);
  const recovery = useRef<Recovery | null>(readRecovery(storageKey));
  const alive = useRef(false), submitting = useRef(false), observing = useRef(false);
  const epoch = useRef(0), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const observeRef = useRef<() => Promise<void>>(async () => {});

  const save = useCallback((value: Recovery | null) => {
    recovery.current = value;
    try {
      if (value) sessionStorage.setItem(storageKey, JSON.stringify(value));
      else sessionStorage.removeItem(storageKey);
    } catch { /* The backend remains the source of truth. */ }
  }, [storageKey]);
  const stopTimer = useCallback(() => { clearTimeout(timer.current); }, []);
  const schedule = useCallback((delay = 1000) => {
    stopTimer();
    if (alive.current) timer.current = setTimeout(() => void observeRef.current(), delay);
  }, [stopTimer]);
  const accept = useCallback((value: UiRunProcess, expectedJob?: string) => {
    assertUiRunIdentity(value, pid, caseId, expectedJob);
    current.current = value; setRun(value); setStarting(false); setUncertain(false); setRecovered(true); setError("");
    save(uiRunActive(value) ? { jobId: value.jobId, idempotencyKey: value.idempotencyKey, force: recovery.current?.force ?? false } : null);
  }, [caseId, pid, save]);

  const observe = useCallback(async () => {
    if (!alive.current || observing.current || submitting.current) return;
    stopTimer(); observing.current = true;
    const version = epoch.current;
    const pending = recovery.current;
    const jobId = current.current?.jobId || pending?.jobId;
    try {
      const value = jobId ? await api.status(jobId) : await api.latest(caseId, pending?.idempotencyKey);
      if (!alive.current || version !== epoch.current) return;
      if (value) {
        if (pending?.idempotencyKey && !jobId && value.idempotencyKey !== pending.idempotencyKey
            && value.lookupIdempotencyKey !== pending.idempotencyKey) throw new Error("未找到本次请求对应的运行");
        accept(value, jobId || undefined);
        if (uiRunActive(value)) schedule();
      } else {
        setRecovered(true);
        setUncertain(!!pending);
        if (pending) {
          setError("本次启动尚未确认。可继续查询，或使用相同请求键重试提交；不会自动重跑。");
          schedule(2000);
        } else setError("");
      }
    } catch (e) {
      if (!alive.current || version !== epoch.current) return;
      if (e instanceof ApiError && [401, 403, 404].includes(e.status)) {
        setRecovered(false);
        setError(`${errorText(e)}；无法继续查看这次运行。已停止自动查询，不会重新执行。`);
      } else {
        setError(`${errorText(e)}；状态未更新，保留最后快照。查询状态不会重新执行。`);
        if (uiRunActive(current.current) || recovery.current) schedule(2000);
      }
    } finally {
      observing.current = false;
      if (alive.current && version === epoch.current) setLoading(false);
      else if (alive.current && !submitting.current) schedule(0);
    }
  }, [accept, api, caseId, schedule, stopTimer]);
  observeRef.current = observe;
  useEffect(() => {
    alive.current = true;
    void observeRef.current();
    return () => { alive.current = false; epoch.current++; stopTimer(); };
  }, [stopTimer]);

  const start = useCallback(async (force: boolean) => {
    if (submitting.current || observing.current || !recovered || uiRunActive(current.current)) return;
    const previous = recovery.current;
    const retryPending = uncertain && previous;
    const key = retryPending ? previous.idempotencyKey : crypto.randomUUID();
    const effectiveForce = retryPending ? previous.force : force;
    submitting.current = true; stopTimer(); epoch.current++;
    const version = epoch.current;
    current.current = null; setRun(null); setStarting(true); setUncertain(false); setError("");
    save({ jobId: "", idempotencyKey: key, force: effectiveForce });
    try {
      const value = await api.start({ caseId, delayMs: 300, force: effectiveForce, idempotencyKey: key });
      if (!alive.current || version !== epoch.current) return;
      accept(value);
      if (uiRunActive(value)) schedule();
    } catch (e) {
      if (!alive.current || version !== epoch.current) return;
      if (e instanceof ApiError && [400, 401, 403, 404, 409, 422].includes(e.status)) {
        save(null); setUncertain(false); setError(errorText(e));
      } else {
        setUncertain(true);
        setError(`启动结果未确认：${errorText(e)}。将只读查询本次请求，不自动重新提交。`);
        schedule();
      }
    } finally {
      submitting.current = false;
      if (alive.current && version === epoch.current) setStarting(false);
    }
  }, [accept, api, caseId, recovered, save, schedule, stopTimer, uncertain]);

  return { run, loading, starting, uncertain, error, recovered, start, refresh: observe };
}
