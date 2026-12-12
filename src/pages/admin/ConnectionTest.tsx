import { useState } from "react";
import { adminApi } from "@/api";
import type { ModelProvider } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Progress, Table, Tag } from "@/components/ui";

export function ConnectionTest() {
  const { data, setData } = useAsync(() => adminApi.providers(), [], [] as ModelProvider[]);
  const [busy, setBusy] = useState<string | null>(null);
  const [allBusy, setAllBusy] = useState(false);
  const { toast } = useApp();

  const testOne = async (id: string) => {
    setBusy(id);
    try { setData(await adminApi.testProvider(id)); }
    catch (error) { toast(error instanceof Error ? error.message : "检测请求失败"); }
    finally { setBusy(null); }
  };

  const testAll = async () => {
    setAllBusy(true);
    try {
      for (const p of data) {
        setBusy(p.id);
        setData(await adminApi.testProvider(p.id));
      }
      toast("供应商检测已结束，请查看各项实际结果");
    } catch (error) { toast(error instanceof Error ? error.message : "检测请求失败"); }
    finally { setBusy(null); setAllBusy(false); }
  };

  const normal = data.filter((p) => p.status === "正常").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-4">
        <Card><div className="text-xs text-ink-500">供应商总数</div><div className="text-2xl font-semibold mt-1">{data.length}</div></Card>
        <Card><div className="text-xs text-ink-500">连通正常</div><div className="text-2xl font-semibold mt-1 text-emerald-600">{normal}</div></Card>
        <Card><div className="text-xs text-ink-500">平均延迟</div><div className="text-2xl font-semibold mt-1">{normal ? Math.round(data.filter((p) => p.latencyMs > 0).reduce((n, p) => n + p.latencyMs, 0) / normal) : 0}ms</div></Card>
      </div>

      <Card title="连接测试" extra={<Btn onClick={testAll} disabled={allBusy}>{allBusy ? "检测中…" : "全部检测"}</Btn>}>
        <Table
          cols={["供应商", "Base URL", "状态", "延迟", "可用模型"]}
          rows={data.map((p) => [
            p.name,
            <code key="u" className="text-[11px]">{p.baseUrl}</code>,
            p.status,
            p.latencyMs > 0 ? <div key="l" className="w-28"><Progress value={Math.min(100, p.latencyMs / 8)} /><span className="text-[10px] text-ink-500">{p.latencyMs}ms</span></div> : "-",
            p.models,
          ])}
          actions={(i) => <Btn v="ghost" disabled={busy === data[i].id} onClick={() => testOne(data[i].id)}>{busy === data[i].id ? "检测中…" : "测试"}</Btn>}
        />
      </Card>

      <Card title="检测日志">
        <div className="space-y-1 text-[11px] font-mono text-ink-600">
          {data.map((p) => (
            <div key={p.id} className="flex gap-2">
              <span className="text-ink-500">{p.checkedAt ? new Date(p.checkedAt).toLocaleTimeString("zh-CN", { hour12: false }) : "未检测"}</span>
              <Tag t={p.status} />
              <span>{p.name}</span>
              <span className="text-ink-500">{p.checkedAt ? `${p.httpStatus ? `HTTP ${p.httpStatus}` : "未获得HTTP响应"} · ${p.lastError || "模型目录验证成功"}` : "尚未进行真实连接检测"}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
