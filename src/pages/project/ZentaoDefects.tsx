/**
 * row46 缺陷看板 · 禅道关联
 *
 * Excel G 列要求：「在测试平台中，增加和禅道的关联，缺陷管理模块，
 *   只展示概览信息，点击 bug 详情，跳转到禅道系统中」
 *
 * 本页只做概览统计 + 跳转，不在平台内编辑禅道缺陷。
 */
import { useState } from "react";
import { defectsApi } from "@/api";
import type { Bucket, ZentaoBug, ZentaoOverview } from "@/api/defects";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Stat, Table, Tag } from "@/components/ui";

const EMPTY: ZentaoOverview = {
  connected: false, baseUrl: "", latencyMs: 0, product: "",
  total: 0, openCount: 0,
  byStatus: [], bySeverity: [], byAssignee: [], bugs: [], error: "",
  browseUrl: "", instanceHealthy: false,
};

function Bars({ data }: { data: Bucket[] }) {
  if (data.length === 0) return <Empty text="暂无数据" />;
  const max = Math.max(...data.map((d) => d.count), 1);
  return (
    <div className="space-y-2">
      {data.map((item) => (
        <div key={item.name} className="flex items-center gap-3">
          <span className="w-24 shrink-0 truncate text-[12px] text-ink-600" title={item.name}>
            {item.name}
          </span>
          <div className="h-4 flex-1 overflow-hidden rounded bg-ink-100">
            <div
              className="h-full rounded bg-brand-500 transition-all"
              style={{ width: `${Math.round((item.count / max) * 100)}%` }}
            />
          </div>
          <span className="w-8 shrink-0 text-right text-[12px] tabular-nums text-ink-700">{item.count}</span>
        </div>
      ))}
    </div>
  );
}

/** 点击跳转到禅道缺陷详情（新窗口打开） */
function openZentao(url: string) {
  if (!url) return;
  window.open(url, "_blank", "noopener,noreferrer");
}

export function ZentaoDefectBoard() {
  const { toast } = useApp();
  const { data, reload } = useAsync<ZentaoOverview>(
    () => defectsApi.zentaoOverview(),
    [],
    EMPTY,
  );
  const [syncing, setSyncing] = useState(false);

  const doSync = async () => {
    setSyncing(true);
    try {
      const result = await defectsApi.zentaoSync();
      if (result.error) {
        toast(`同步失败：${result.error}`);
      } else {
        toast(`同步完成：${result.synced} 条缺陷概览`);
        reload();
      }
    } catch (error) {
      toast(`同步失败：${(error as Error).message}`);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card
        title="禅道缺陷系统"
        extra={<Btn v="ghost" onClick={reload}>刷新</Btn>}
      >
        <div className="grid grid-cols-3 gap-4">
          <div>
            <div className="text-xs text-ink-500">连接状态</div>
            <div className="mt-1">
              <Tag t={data.connected ? "正常" : "异常"} />
            </div>
          </div>
          <div>
            <div className="text-xs text-ink-500">服务地址</div>
            <code className="text-[11px]">{data.baseUrl || "未配置 ZENTAO_BASE_URL"}</code>
          </div>
          <div>
            <div className="text-xs text-ink-500">响应延迟</div>
            <div className="mt-1 text-lg font-semibold">{data.latencyMs || "-"}ms</div>
          </div>
        </div>
        {data.error && (
          <div className="mt-3 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {data.error}
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Btn onClick={doSync} disabled={syncing || !data.connected}>
            {syncing ? "同步中…" : "同步缺陷概览到本平台"}
          </Btn>
          <Btn
            v="ghost"
            onClick={() => openZentao(data.browseUrl || `${data.baseUrl}/index.php?m=bug&f=browse`)}
          >
            在禅道中打开缺陷列表
          </Btn>
          <span className="text-[11px] text-ink-500">
            只同步概览统计，不复制缺陷正文；详情请在禅道中查看
          </span>
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-3">
        <Stat label="缺陷总数" value={data.total} hint="禅道当前产品全部缺陷" />
        <Stat label="未关闭" value={data.openCount} hint="激活 / 已确认 / 修复中" />
        <Stat
          label="产品"
          value={data.product || "-"}
          hint="可通过 ZENTAO_PRODUCT 指定"
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="按状态分布">
          <Bars data={data.byStatus} />
        </Card>
        <Card title="按严重级别分布">
          <Bars data={data.bySeverity} />
        </Card>
        <Card title="按指派人分布">
          <Bars data={data.byAssignee} />
        </Card>
      </div>

      <Card
        title="缺陷列表（点击跳转禅道）"
        extra={<span className="text-[11px] text-ink-500">共 {data.bugs.length} 条</span>}
      >
        <Table
          cols={["ID", "标题", "状态", "级别", "指派人", "创建时间"]}
          rows={data.bugs.map((bug: ZentaoBug) => [
            <code key="id" className="text-[11px]">{bug.id}</code>,
            <span key="t" className="text-[12px]">{bug.title}</span>,
            <Tag key="s" t={bug.statusLabel || bug.status} />,
            bug.severity || "-",
            bug.assignedTo || "-",
            <span key="d" className="text-[11px] text-ink-500">{bug.openedDate || "-"}</span>,
          ])}
          actions={(i) => (
            <Btn v="ghost" onClick={() => openZentao(data.bugs[i].zentaoUrl)}>
              在禅道查看
            </Btn>
          )}
          onRowClick={(i) => openZentao(data.bugs[i].zentaoUrl)}
        />
        {data.bugs.length === 0 && (
          <Empty text={data.connected ? "禅道暂无缺陷" : "未连接禅道，请检查 ZENTAO_* 配置"} />
        )}
      </Card>
    </div>
  );
}
