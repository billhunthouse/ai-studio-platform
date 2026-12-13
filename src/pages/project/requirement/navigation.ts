type LocationLike = { pathname: string; search: string; hash?: string; state?: unknown };
type ReturnState = { requirementReturnTo?: unknown; requirementBackTo?: unknown };

function safePath(value: unknown, pid: string, detail = false): string | null {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u001f]/.test(value)) return null;
  const base = `/project/${encodeURIComponent(pid)}`;
  try {
    const url = new URL(value, "http://navigation.local");
    const list = [`${base}/requirements`, `${base}/requirements-workbench`, `${base}/trace`, `${base}/trace/panorama`].includes(url.pathname);
    const suffix = url.pathname.slice(`${base}/requirements/`.length);
    const child = detail && url.pathname.startsWith(`${base}/requirements/`) && !!suffix && !suffix.includes("/");
    return url.origin === "http://navigation.local" && (list || child) ? url.pathname + url.search + url.hash : null;
  } catch { return null; }
}

function returnState(state: unknown): ReturnState {
  return state && typeof state === "object" ? state as ReturnState : {};
}

export function requirementEntryState(location: LocationLike, pid: string) {
  const current = location.pathname + location.search + (location.hash || "");
  const previous = returnState(location.state);
  const requirementReturnTo = safePath(current, pid) || safePath(previous.requirementReturnTo, pid) || `/project/${encodeURIComponent(pid)}/requirements`;
  const requirementBackTo = safePath(current, pid, true);
  return { requirementReturnTo, ...(requirementBackTo ? { requirementBackTo } : {}) };
}

export function requirementReturnTarget(location: LocationLike, pid: string) {
  const state = returnState(location.state);
  const root = safePath(state.requirementReturnTo, pid) || `/project/${encodeURIComponent(pid)}/requirements`;
  const back = safePath(state.requirementBackTo, pid, true);
  const href = back && back.split(/[?#]/)[0] !== location.pathname ? back : root;
  const path = href.split(/[?#]/)[0];
  const label = path.endsWith("/requirements-workbench") ? "返回需求工作台"
    : path.endsWith("/trace/panorama") ? "返回全景追踪矩阵"
    : path.endsWith("/trace") ? "返回需求追踪"
    : path.endsWith("/requirements") ? "返回需求列表" : "返回上一条需求";
  return { href, label, state: { requirementReturnTo: root } };
}

export function requirementFilterParams(params: URLSearchParams, values: Record<string, string>) {
  const next = new URLSearchParams(params);
  const defaults: Record<string, string> = { status: "全部状态", priority: "全部优先级", owner: "全部负责人" };
  for (const [key, value] of Object.entries(values)) {
    const defaultValue = defaults[key];
    if (!value || value === defaultValue) next.delete(key);
    else next.set(key, value);
  }
  return next;
}
