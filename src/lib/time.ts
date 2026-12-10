export const nowTime = () =>
  new Date().toLocaleTimeString("zh-CN", { hour12: false });

/** ISO 时间串 → `MM-DD HH:mm` 友好格式；解析失败回退为原串截断，不阻塞渲染。 */
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
