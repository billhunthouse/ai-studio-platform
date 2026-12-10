/** 变量函数：内置函数目录 + 自定义函数（创建、校验、调试、启停、删除）。 */
import { useMemo, useState } from "react";
import { dataToolsApi } from "@/api";
import type { VariableFunction, VariableFunctionDef } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { MonacoEditor } from "@/components/business";
import { Btn, Card, Empty, Field, Input, Modal, Stat, Tag } from "@/components/ui";

const SAMPLE = `# 参数在右侧声明，这里直接使用参数名
import random
return f"{prefix}-{random.randint(1000, 9999)}"`;

export function VariableFunctionsTab() {
  const { toast } = useApp();
  const { data: builtins } = useAsync<VariableFunctionDef[]>(
    () => dataToolsApi.variableCatalog().catch(() => []), [], [] as VariableFunctionDef[]);
  const { data: custom, reload } = useAsync<VariableFunction[]>(
    () => dataToolsApi.functions().catch(() => []), [], [] as VariableFunction[]);
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<Partial<VariableFunction> | null>(null);
  const [debugging, setDebugging] = useState<VariableFunction | null>(null);
  const [debugArgs, setDebugArgs] = useState("{}");
  const [debugResult, setDebugResult] = useState("");
  const [busy, setBusy] = useState(false);

  const visibleBuiltins = useMemo(() => {
    const text = query.trim().toLowerCase();
    return builtins.filter((fn) => !text || `${fn.key} ${fn.name} ${fn.description}`.toLowerCase().includes(text));
  }, [builtins, query]);

  const save = async () => {
    if (!editing) return;
    setBusy(true);
    try {
      const payload = {
        name: editing.name ?? "",
        category: editing.category ?? "自定义",
        description: editing.description ?? "",
        params: editing.params ?? [],
        script: editing.script ?? "",
        enabled: editing.enabled ?? true,
      };
      if (editing.id) await dataToolsApi.updateFunction(editing.id, payload);
      else await dataToolsApi.createFunction(payload);
      setEditing(null);
      reload();
      toast("已保存（已通过静态校验与试运行）");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  const runDebug = async () => {
    if (!debugging) return;
    setBusy(true);
    try {
      let args: Record<string, unknown> = {};
      try {
        args = JSON.parse(debugArgs || "{}");
      } catch {
        toast("调试参数必须是合法 JSON");
        return;
      }
      const res = await dataToolsApi.debugFunction(debugging.id, args);
      setDebugResult(res.ok ? String(res.value) : res.error ?? "执行失败");
    } catch (e) {
      setDebugResult(e instanceof Error ? e.message : "调试失败");
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (fn: VariableFunction) => {
    try {
      await dataToolsApi.toggleFunction(fn.id, !fn.enabled);
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    }
  };

  const remove = async (fn: VariableFunction) => {
    if (!window.confirm(`删除函数「${fn.name}」？`)) return;
    try {
      await dataToolsApi.removeFunction(fn.id);
      reload();
      toast("已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="内置函数" value={builtins.length} />
        <Stat label="自定义函数" value={custom.length} />
        <Stat label="启用中" value={custom.filter((fn) => fn.enabled).length} />
        <Stat label="不可用" value={builtins.filter((fn) => !fn.available).length} />
      </div>

      <Card
        title="内置函数"
        extra={<Input className="w-56" placeholder="搜索函数" value={query}
          onChange={(e) => setQuery(e.target.value)} />}
      >
        <div className="max-h-72 space-y-1 overflow-auto">
          {visibleBuiltins.map((fn) => (
            <div key={fn.key} className="flex items-center justify-between gap-3 rounded-lg px-2 py-1.5 hover:bg-ink-50">
              <div className="min-w-0">
                <span className="font-mono text-[12px] text-ink-800">
                  {"${" + fn.key + "(" + fn.params.map((p) => p.name).join(", ") + ")"}
                </span>
                <span className="ml-2 text-[11px] text-ink-500">{fn.description}</span>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                {fn.hidden && <Tag t="仅变量可用" c="gray" dot={false} />}
                {!fn.available && <Tag t="依赖未安装" c="amber" dot={false} />}
              </div>
            </div>
          ))}
          {visibleBuiltins.length === 0 && <Empty text="没有匹配的函数" />}
        </div>
      </Card>

      <Card
        title="自定义函数"
        extra={<Btn size="sm" onClick={() => setEditing({ params: [{ name: "prefix", example: "ORD" }], script: SAMPLE })}>
          + 新建函数</Btn>}
      >
        {custom.length === 0 ? (
          <Empty title="还没有自定义函数"
            description="用 Python 片段实现自己的造数逻辑，保存前会做 AST 白名单校验与试运行"
            actionText="新建函数" onAction={() => setEditing({ params: [], script: SAMPLE })} />
        ) : (
          <div className="space-y-1.5">
            {custom.map((fn) => (
              <div key={fn.id} className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[12px] text-ink-800">{fn.name}({fn.params.map((p) => p.name).join(", ")})</span>
                    <Tag t={fn.enabled ? "启用" : "停用"} c={fn.enabled ? "green" : "gray"} dot={false} />
                    {fn.dsl && <Tag t="AI 造数" c="blue" dot={false} />}
                  </div>
                  <div className="truncate text-[11px] text-ink-500">{fn.description || "—"}</div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  {!fn.dsl && <Btn v="text" size="sm" onClick={() => setEditing(fn)}>编辑</Btn>}
                  {!fn.dsl && (
                    <Btn v="text" size="sm" onClick={() => { setDebugging(fn); setDebugResult(""); setDebugArgs("{}"); }}>
                      调试
                    </Btn>
                  )}
                  <Btn v="ghost" size="sm" onClick={() => void toggle(fn)}>{fn.enabled ? "停用" : "启用"}</Btn>
                  <Btn v="danger" size="sm" onClick={() => void remove(fn)}>删除</Btn>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Modal
        open={Boolean(editing)}
        title={editing?.id ? "编辑自定义函数" : "新建自定义函数"}
        width="max-w-3xl"
        onClose={() => setEditing(null)}
        footer={<><Btn v="ghost" onClick={() => setEditing(null)}>取消</Btn>
          <Btn loading={busy} onClick={() => void save()}>保存并试运行</Btn></>}
      >
        {editing && (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <Field label="函数名" hint="字母数字下划线">
                <Input value={editing.name ?? ""} placeholder="order_no"
                  onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
              </Field>
              <Field label="分类">
                <Input value={editing.category ?? ""} placeholder="自定义"
                  onChange={(e) => setEditing({ ...editing, category: e.target.value })} />
              </Field>
              <Field label="说明">
                <Input value={editing.description ?? ""} placeholder="这个函数生成什么"
                  onChange={(e) => setEditing({ ...editing, description: e.target.value })} />
              </Field>
            </div>
            <Field label="参数" hint="逗号分隔，如 prefix, length">
              <Input value={(editing.params ?? []).map((p) => p.name).join(",")}
                onChange={(e) => setEditing({
                  ...editing,
                  params: e.target.value.split(",").map((s) => s.trim()).filter(Boolean).map((name) => ({ name })),
                })} />
            </Field>
            <Field label="实现（Python 片段，必须 return）"
              hint="禁止文件/网络/进程/动态导入；执行有 2 秒上限">
              <MonacoEditor value={editing.script ?? ""} language="python" height={260}
                onChange={(value) => setEditing({ ...editing, script: value })} />
            </Field>
          </div>
        )}
      </Modal>

      <Modal
        open={Boolean(debugging)}
        title={`调试 · ${debugging?.name ?? ""}`}
        onClose={() => setDebugging(null)}
        footer={<><Btn v="ghost" onClick={() => setDebugging(null)}>关闭</Btn>
          <Btn loading={busy} onClick={() => void runDebug()}>执行</Btn></>}
      >
        <div className="space-y-2">
          <Field label="参数（JSON）">
            <Input value={debugArgs} onChange={(e) => setDebugArgs(e.target.value)} />
          </Field>
          {debugResult && (
            <pre className="max-h-48 overflow-auto rounded bg-ink-50 p-2 font-mono text-[11px]">{debugResult}</pre>
          )}
        </div>
      </Modal>
    </div>
  );
}
