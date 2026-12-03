import { useState } from "react";
import { marketRegistryApi, mcpMarketApi, skillHubApi } from "@/api";
import type { ExternalCatalogItem, MarketRegistry, MarketSyncLog } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useAuth } from "@/store/auth";
import { Btn, Card, Empty, Field, Input, Modal, Select, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

type Kind = "skill" | "mcp";
const CATEGORY_LABEL: Record<string, string> = {
  spec: "规范类", executor: "执行类", tool: "工具类", assertion: "断言类", case_gen: "用例生成类",
};
const SOURCE_LABEL: Record<Kind, string> = { skill: "skills.sh", mcp: "mcpserverhub.com" };

interface Props {
  kind: Kind;
  onClose: () => void;
  onImported: () => void;
}

/** 外部市场接入面板：目录检索与一键导入 + 注册中心配置与同步。技能市场 / MCP 市场共用。 */
export function ExternalMarketPanel({ kind, onClose, onImported }: Props) {
  const [view, setView] = useState<"catalog" | "registry">("catalog");
  const [keyword, setKeyword] = useState("");
  const [importingId, setImportingId] = useState("");
  const [note, setNote] = useState("");
  const [adding, setAdding] = useState(false);
  const [regForm, setRegForm] = useState<{ name: string; baseUrl: string; description: string; type: Kind }>(
    { name: "", baseUrl: "", description: "", type: kind });
  const { toast } = useApp();
  const { user } = useAuth();
  const canEdit = user?.role === "管理员" || user?.role === "开发者";

  const catalogApi = kind === "skill" ? skillHubApi.externalCatalog : mcpMarketApi.externalCatalog;
  const importApi = kind === "skill" ? skillHubApi.importExternal : mcpMarketApi.importExternal;
  const { data: catalog, reload: reloadCatalog } = useAsync(
    () => catalogApi(keyword), [kind, keyword, view], [] as ExternalCatalogItem[]);
  const { data: registries, reload: reloadRegs } = useAsync(
    () => marketRegistryApi.list(), [kind, view], [] as MarketRegistry[]);
  const { data: logs, reload: reloadLogs } = useAsync(
    () => marketRegistryApi.syncLogs(), [view], [] as MarketSyncLog[]);

  const visibleRegs = registries.filter((r) => r.type === kind && !r.deleted);

  const doImport = async (id: string) => {
    setImportingId(id);
    setNote("");
    try {
      const r = await importApi(id);
      if (r.gate === "scan_blocked") {
        const msg = `安全扫描发现高危漏洞（${r.scanReport.summary.critical} 项），已阻断导入`;
        setNote(msg);
        toast(msg);
      } else {
        const msg = `导入成功：扫描${r.scanReport.verdict === "passed" ? "通过" : "已豁免"}，已自动标记稳定版并上架`;
        setNote(msg);
        toast(msg);
        onImported();
      }
      reloadCatalog();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "导入失败";
      setNote(msg);
      toast(msg);
    } finally {
      setImportingId("");
    }
  };

  const act = async (fn: () => Promise<unknown>, msg: string) => {
    try {
      await fn();
      toast(msg);
      reloadRegs();
      reloadLogs();
      reloadCatalog();
    } catch (err) {
      toast(err instanceof Error ? err.message : "操作失败");
    }
  };

  const createReg = async () => {
    if (!regForm.name || !regForm.baseUrl) {
      toast("请填写名称与目录数据地址");
      return;
    }
    try {
      const created = await marketRegistryApi.create(regForm);
      setAdding(false);
      setRegForm({ name: "", baseUrl: "", description: "", type: kind });
      await act(() => marketRegistryApi.sync(created.id), "注册中心已创建并完成首次同步");
    } catch (err) {
      toast(err instanceof Error ? err.message : "创建失败");
    }
  };

  return (
    <Modal open title={`接入外部${kind === "skill" ? "技能" : "MCP 服务"}市场`} onClose={onClose} width="max-w-4xl"
      footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
      <div className="text-xs space-y-3">
        <div className="flex gap-2 items-center">
          <button onClick={() => setView("catalog")}
            className={cx("px-3 h-7 rounded-full text-xs border", view === "catalog" ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>外部目录</button>
          <button onClick={() => setView("registry")}
            className={cx("px-3 h-7 rounded-full text-xs border", view === "registry" ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>注册中心</button>
          <div className="flex-1" />
          <span className="text-[11px] text-ink-500">参考目录：{SOURCE_LABEL[kind]}</span>
        </div>

        {view === "catalog" ? (
          <>
            <div className="text-ink-500 leading-relaxed">
              平台默认内置 6 个热门资源（已扫描通过并上架）。下方可检索 {SOURCE_LABEL[kind]} 目录并一键导入，导入统一经过安全扫描卡点，高危直接阻断。
            </div>
            <div className="flex gap-2">
              <Input className="flex-1" placeholder="搜索名称 / 描述 / 仓库" value={keyword}
                onChange={(e) => setKeyword(e.target.value)} />
              <Btn v="ghost" onClick={() => reloadCatalog()}>刷新目录</Btn>
            </div>
            {note && <div className="rounded-lg border border-ink-200 bg-ink-50 px-3 py-2 text-ink-700">{note}</div>}
            {catalog.length === 0 ? <Card><Empty text="目录中没有匹配的资源" /></Card> : (
              <div className="grid grid-cols-2 gap-3 max-h-[46vh] overflow-auto pr-1">
                {catalog.map((item) => (
                  <Card key={item.id}>
                    <div className="flex justify-between items-start gap-2">
                      <div className="font-medium text-sm">{item.name}</div>
                      <Tag t={item.imported ? "已导入" : "未导入"} c={item.imported ? "green" : "gray"} />
                    </div>
                    <div className="text-xs text-ink-500 mt-1 h-8 line-clamp-2">{item.description}</div>
                    <div className="flex gap-1.5 mt-2 flex-wrap">
                      <Tag t={item.source} c="blue" dot={false} />
                      {item.official && <Tag t="官方" c="green" dot={false} />}
                      {item.category && <Tag t={CATEGORY_LABEL[item.category] ?? item.category} dot={false} />}
                      {item.installs && <Tag t={`安装 ${item.installs}`} dot={false} />}
                      {item.protocol && <Tag t={item.protocol} dot={false} />}
                      {item.syncedFrom && <Tag t={`同步自 ${item.syncedFrom}`} c="amber" dot={false} />}
                    </div>
                    <div className="text-[11px] text-ink-400 mt-2 truncate">{item.repo ?? item.endpoint}</div>
                    <div className="flex justify-end mt-2">
                      {canEdit && (
                        <Btn size="sm" disabled={item.imported || importingId === item.id}
                          onClick={() => void doImport(item.id)}>
                          {item.imported ? "已导入" : importingId === item.id ? "导入中…" : "一键导入"}
                        </Btn>
                      )}
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="flex gap-2 items-start">
              <div className="flex-1 text-ink-500 leading-relaxed">
                配置外部目录数据地址（返回 JSON 数组即可）。同步失败会自动回退平台离线精选目录并留痕，不影响导入。
              </div>
              {canEdit && <Btn size="sm" onClick={() => setAdding(!adding)}>新增注册中心</Btn>}
            </div>

            {adding && (
              <Card>
                <div className="grid grid-cols-2 gap-2">
                  <Field label="名称"><Input className="w-full" value={regForm.name}
                    onChange={(e) => setRegForm({ ...regForm, name: e.target.value })} /></Field>
                  <Field label="类型"><Select className="w-full" opts={["skill", "mcp"]} value={regForm.type}
                    onChange={(e) => setRegForm({ ...regForm, type: e.target.value as Kind })} /></Field>
                  <Field label="目录数据地址" hint="例如 https://your-host/api/skills">
                    <Input className="w-full font-mono" placeholder="https://..." value={regForm.baseUrl}
                      onChange={(e) => setRegForm({ ...regForm, baseUrl: e.target.value })} />
                  </Field>
                  <Field label="说明"><Input className="w-full" value={regForm.description}
                    onChange={(e) => setRegForm({ ...regForm, description: e.target.value })} /></Field>
                </div>
                <div className="flex gap-2 mt-2 justify-end">
                  <Btn v="ghost" size="sm" onClick={() => setAdding(false)}>取消</Btn>
                  <Btn size="sm" onClick={() => void createReg()}>保存并同步</Btn>
                </div>
              </Card>
            )}

            {visibleRegs.length === 0 ? <Card><Empty text="暂无注册中心" /></Card> : (
              <table className="w-full text-xs">
                <thead><tr className="bg-ink-50 text-ink-500 text-left">
                  <th className="px-2 py-1.5">名称</th><th className="px-2 py-1.5">目录地址</th>
                  <th className="px-2 py-1.5">状态</th><th className="px-2 py-1.5">最近同步</th><th className="px-2 py-1.5">操作</th>
                </tr></thead>
                <tbody>
                  {visibleRegs.map((r) => (
                    <tr key={r.id} className="border-t border-ink-100">
                      <td className="px-2 py-1.5">{r.name} {r.builtin && <Tag t="内置" c="blue" dot={false} />}</td>
                      <td className="px-2 py-1.5 font-mono text-[11px] max-w-[220px] truncate text-ink-500">{r.baseUrl}</td>
                      <td className="px-2 py-1.5"><Tag t={r.enabled ? "启用" : "停用"} c={r.enabled ? "green" : "gray"} /></td>
                      <td className="px-2 py-1.5 text-ink-500">
                        {r.lastSyncAt ? `${r.lastSyncAt.slice(5, 16).replace("T", " ")} · ${r.lastSyncMode === "online" ? "在线" : "离线回退"} · ${r.lastSyncCount} 项` : "未同步"}
                      </td>
                      <td className="px-2 py-1.5 whitespace-nowrap">
                        {canEdit && <Btn v="text" size="sm" onClick={() => void act(() => marketRegistryApi.sync(r.id), "目录同步完成")}>同步</Btn>}
                        {canEdit && <Btn v="text" size="sm" onClick={() => void act(() => marketRegistryApi.update(r.id, { enabled: !r.enabled }), r.enabled ? "已停用" : "已启用")}>{r.enabled ? "停用" : "启用"}</Btn>}
                        {canEdit && !r.builtin && <Btn v="text" size="sm" onClick={() => void act(() => marketRegistryApi.remove(r.id), "注册中心已删除")}>删除</Btn>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            <div>
              <div className="font-medium text-ink-700 mb-1">同步日志（最近 {logs.length} 条）</div>
              {logs.length === 0 ? <div className="text-ink-400">暂无同步记录</div> : logs.slice(0, 8).map((l) => (
                <div key={l.id} className="flex gap-2 py-1 border-t border-ink-100 items-center text-[11px]">
                  <Tag t={l.mode === "online" ? "在线" : "离线回退"} c={l.mode === "online" ? "green" : "amber"} />
                  <span className="text-ink-500 truncate">{l.registryName} · {l.itemCount} 项 · {l.detail}</span>
                  <span className="ml-auto text-ink-400 whitespace-nowrap">{l.createdAt.slice(5, 16).replace("T", " ")} · {l.operator}</span>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
