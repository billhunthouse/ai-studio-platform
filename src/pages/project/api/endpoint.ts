/** API 用例的 relatedApi 统一为 "METHOD path"，这里做拆分与接口身份归一。 */
export function splitEndpoint(relatedApi: string): { method: string; path: string } {
  const text = (relatedApi || "").trim();
  const index = text.indexOf(" ");
  if (index < 0) return { method: "", path: text };
  return { method: text.slice(0, index).toUpperCase(), path: text.slice(index + 1).trim() };
}

export function endpointKey(relatedApi: string): string {
  const text = (relatedApi || "").trim();
  return text || "未关联接口";
}

/** 与接口台账对齐的路径归一：参数/数字段统一为 {}，用于查找目录归属。 */
export function normalizedEndpointKey(relatedApi: string): string {
  const { method, path } = splitEndpoint(relatedApi);
  const clean = path
    .split("?")[0]
    .replace(/\{[^}]+\}/g, "{}")
    .replace(/:[A-Za-z_][\w-]*/g, "{}")
    .replace(/\/\d+(?=\/|$)/g, "/{}")
    .replace(/\/+$/, "");
  return method ? `${method} ${clean || "/"}` : relatedApi;
}
