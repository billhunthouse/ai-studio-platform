import { appAutoApi, webuiApi } from "@/api";
import type { OneLinerTarget } from "@/api";

/** 定位上下文采集：默认关闭，勾选后才取；只取文本/id，不外发截图。 */
const MAX_LINES = 40;

async function waitCommand(deviceId: string, commandId: string, rounds = 25): Promise<string> {
  for (let i = 0; i < rounds; i++) {
    const cmd = await appAutoApi.panelCommandResult(deviceId, commandId);
    if (cmd.status === "已完成") {
      if (cmd.result?.status !== "通过") throw new Error(cmd.error || cmd.result?.error || "设备命令执行失败");
      return cmd.result?.artifacts?.hierarchy?.text || "";
    }
    if (cmd.status === "超时") throw new Error("读取控件树超时，请确认本地 Maestro 助手在线");
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error("读取控件树超时，请确认本地 Maestro 助手在线");
}

/** App：从在线 maestro-local 设备取真实控件树，抽 resource-id / text（≤40 条）。 */
async function appContext(): Promise<string> {
  const devices = await appAutoApi.devices();
  const node = devices.find((d) => d.executor === "maestro-local" && d.status === "在线");
  if (!node) throw new Error("没有在线的本地 Maestro 设备，请先在设备池接入 Mac 助手");
  const cmd = await appAutoApi.panelCommand(node.id, "hierarchy", { udid: node.udid || "" });
  const xml = await waitCommand(node.id, cmd.id);
  const lines: string[] = [];
  const seen = new Set<string>();
  for (const m of xml.matchAll(/(?:resource-id|text)="([^"]+)"/g)) {
    const value = (m[1] || "").trim();
    if (!value || seen.has(value) || value.includes(":")) continue;
    seen.add(value);
    lines.push(value);
    if (lines.length >= MAX_LINES) break;
  }
  return lines.length ? lines.join("\n") : "";
}

/** WebUI：取项目已登记的页面路径/名称（≤40 条），不抓 DOM、不外发页面内容。 */
async function webContext(): Promise<string> {
  const pages = await webuiApi.pages().catch(() => []);
  return pages.slice(0, MAX_LINES)
    .map((p) => `${p.name} ${p.url}`.trim())
    .filter(Boolean)
    .join("\n");
}

export async function collectContext(target: OneLinerTarget): Promise<string> {
  if (target === "app") return appContext();
  if (target === "webui") return webContext();
  return "";
}
