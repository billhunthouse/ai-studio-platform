/** row35 压测节点：接入码、节点列表、容量规划、分片记录。
 *
 * 与「设备管理」的区别：那个管 App 真机节点（Maestro），这个管跑 k6 的压测节点。
 */
import { useState } from "react";
import { perfNodesApi } from "@/api";
import type { PerfNode, PerfNodeStats, PerfShard, ShardPlan } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Stat, Table, Tag } from "@/components/ui";

const EMPTY_STATS: PerfNodeStats = {
  total: 0, online: 0, offline: 0, busy: 0, totalMaxVus: 0, engines: {},
};

export function PerfNodes() {
  const { projectId, toast } = useApp();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [maxVus, setMaxVus] = useState("500");
  const [pairCode, setPairCode] = useState<{ code: string; name: string; maxVus: number } | null>(null);

  const [planOpen, setPlanOpen] = useState(false);
  const [planVus, setPlanVus] = useState("200");
  const [plan, setPlan] = useState<ShardPlan | null>(null);

  const { data, reload } = useAsync(
    () => perfNodesApi.list(projectId),
    [projectId],
    { nodes: [] as PerfNode[], stats: EMPTY_STATS });

  const { data: shards } = useAsync<PerfShard[]>(
    () => perfNodesApi.recentShards(projectId), [], [] as PerfShard[]);

  const nodes = data.nodes;
  const stats = data.stats ?? EMPTY_STATS;

  const createCode = async () => {
    if (!name.trim()) { toast("请填写节点名称"); return; }
    const vus = Number(maxVus);
    if (!Number.isFinite(vus) || vus < 1) { toast("并发上限需为正整数"); return; }
    try {
      const res = await perfNodesApi.createPairCode(projectId, name.trim(), vus);
      setPairCode({ code: res.code, name: res.name, maxVus: res.maxVus });
      setName("");
      toast(`接入码已生成，${Math.round(res.expiresInSeconds / 60)} 分钟内有效`);
    } catch (e) { toast(`生成失败：${(e as Error).message}`); }
  };

  const remove = async (node: PerfNode) => {
    if (!confirmDelete(node.name || node.id)) return;
    try { await perfNodesApi.remove(node.id); reload(); toast("节点已移除"); }
    catch (e) { toast(`移除失败：${(e as Error).message}`); }
  };

  const runPlan = async () => {
    const vus = Number(planVus);
    if (!Number.isFinite(vus) || vus < 1) { toast("并发需为正整数"); return; }
    try {
      setPlan(await perfNodesApi.plan(projectId, vus));
    } catch (e) { toast(`规划失败：${(e as Error).message}`); }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-5 gap-4">
        <Stat label="节点总数" value={stats.total} />
        <Stat label="在线" value={stats.online} />
        <Stat label="离线" value={stats.offline} />
        <Stat label="总并发上限" value={stats.totalMaxVus} />
        <Stat label="执行中" value={stats.busy} />
      </div>

      <Card
        title="压测节点"
        extra={
          <div className="flex gap-2">
            <Btn v="ghost" size="sm" onClick={() => { setPlanOpen(true); setPlan(null); }}>容量规划</Btn>
            <Btn size="sm" onClick={() => { setOpen(true); setPairCode(null); }}>+ 接入节点</Btn>
          </div>
        }
      >
        {nodes.length === 0 ? (
          <Empty text="还没有压测节点。点「接入节点」生成一次性接入码，在待接入机器上运行压测助手完成配对。" />
        ) : (
          <Table
            cols={["节点", "状态", "并发上限", "引擎", "k6 版本", "主机", "命令数", "最近心跳"]}
            rows={nodes.map((n) => [
              <span key="n" className="font-medium text-ink-800">{n.name || n.id}</span>,
              <Tag key="s" t={n.status} c={n.status === "在线" ? "green" : "gray"} dot={false} />,
              <span key="v" className="tabular-nums">{n.maxVus}</span>,
              <span key="e" className="text-[11px]">{(n.engines || []).join(" / ") || "—"}</span>,
              <span key="k" className="text-[11px]">{n.k6Version || "—"}</span>,
              <code key="h" className="text-[11px]">{n.host || "—"}</code>,
              <span key="c" className="tabular-nums">
                {n.totalCommands}
                {n.failedCommands ? <span className="text-red-600"> / {n.failedCommands} 失败</span> : null}
              </span>,
              <span key="t" className="tabular-nums text-ink-500">
                {n.idleSeconds != null ? `${n.idleSeconds}s 前` : "—"}
              </span>,
            ])}
            actions={(i) => (
              <Btn v="danger" size="sm" onClick={() => void remove(nodes[i])}>移除</Btn>
            )}
          />
        )}
        <div className="mt-3 rounded-md bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-500">
          心跳超过 45 秒未上报即判离线，调度时自动跳过。并发上限由节点在心跳中上报，
          平台按各节点上限加权切分并发，再用样本数加权合并分位数（不是算术平均）。
        </div>
      </Card>

      <Card title="最近分片" extra={<span className="text-[11px] text-ink-400">按创建时间倒序</span>}>
        {shards.length === 0 ? (
          <Empty text="暂无分片记录。发起压测时平台会自动按在线节点切分。" />
        ) : (
          <Table
            cols={["执行", "节点", "并发", "引擎", "状态", "样本数", "P95"]}
            rows={shards.map((s) => [
              <code key="r" className="text-[11px]">{s.runId}</code>,
              s.nodeName || s.nodeId,
              <span key="v" className="tabular-nums">{s.vus}</span>,
              s.engine,
              <Tag key="st" t={s.status}
                c={s.status === "完成" ? "green" : s.status === "失败" ? "red" : "amber"} dot={false} />,
              <span key="sa" className="tabular-nums">{s.summary?.samples ?? "—"}</span>,
              <span key="p" className="tabular-nums">{s.summary?.p95 != null ? `${s.summary.p95}ms` : "—"}</span>,
            ])}
          />
        )}
      </Card>

      <Modal open={open} title="接入压测节点" onClose={() => setOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setOpen(false)}>关闭</Btn><Btn onClick={() => void createCode()}>生成接入码</Btn></>}>
        <div className="space-y-3">
          <Field label="节点名称" hint="便于在列表里识别，如「压测机-上海-01」">
            <Input className="w-full" value={name} aria-label="节点名称"
              onChange={(e) => setName(e.target.value)} autoFocus />
          </Field>
          <Field label="并发上限（VU）" hint="该机器最多能承载的虚拟用户数，心跳可覆盖">
            <Input className="w-full" value={maxVus} aria-label="并发上限"
              onChange={(e) => setMaxVus(e.target.value)} />
          </Field>
          {pairCode && (
            <div className="rounded-md border border-ink-200 bg-ink-50 p-3">
              <div className="mb-1 text-[11px] font-medium text-ink-600">一次性接入码（10 分钟内有效）</div>
              <div className="font-mono text-[20px] font-semibold tracking-widest">{pairCode.code}</div>
              <div className="mt-2 text-[11px] leading-5 text-ink-500">
                在待接入机器上运行：<br />
                <code className="text-[11px]">perf-agent pair --code {pairCode.code} --max-vus {pairCode.maxVus}</code>
              </div>
            </div>
          )}
        </div>
      </Modal>

      <Modal open={planOpen} title="容量规划预演" onClose={() => setPlanOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setPlanOpen(false)}>关闭</Btn><Btn onClick={() => void runPlan()}>计算分片</Btn></>}>
        <div className="space-y-3">
          <Field label="目标并发（VU）" hint="平台按在线节点上限加权切分，不会超过单节点容量">
            <Input className="w-full" value={planVus} aria-label="目标并发"
              onChange={(e) => setPlanVus(e.target.value)} />
          </Field>
          {plan && (
            <div className="rounded-md border border-ink-200 bg-ink-50 p-3">
              <div className="mb-2 text-[12px]">
                请求 {plan.vus} VU · 可分配 <b>{plan.grantedVus}</b> VU ·
                {plan.feasible
                  ? <span className="text-emerald-700"> 可执行（{plan.shards.length} 个分片）</span>
                  : <span className="text-red-600"> 无可用节点</span>}
              </div>
              {plan.shards.length > 0 && (
                <table className="w-full text-[12px]">
                  <thead><tr className="text-ink-500">
                    <th className="text-left font-medium">节点</th>
                    <th className="text-right font-medium">分配 VU</th>
                    <th className="text-right font-medium">容量</th>
                  </tr></thead>
                  <tbody>
                    {plan.shards.map((s) => (
                      <tr key={s.nodeId}>
                        <td>{s.nodeName}</td>
                        <td className="text-right tabular-nums">{s.vus}</td>
                        <td className="text-right tabular-nums text-ink-500">{s.maxVus}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {plan.grantedVus < plan.vus && (
                <div className="mt-2 text-[11px] text-amber-700">
                  并发超出节点总容量，实际只能跑到 {plan.grantedVus} VU。接入更多节点或提高上限后再发起。
                </div>
              )}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
