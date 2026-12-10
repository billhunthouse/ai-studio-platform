/** AI 造数：自然语言 / JSON 示例 / Schema → DSL → 执行，产物四个出口。 */
import { useState } from "react";
import { dataToolsApi } from "@/api";
import type { AiDsl } from "@/api/types";
import { useApp } from "@/store/app";
import { MonacoEditor } from "@/components/business";
import { Btn, Card, Field, Input, Modal, Select, Stat, Table, Tag } from "@/components/ui";

const SOURCES = [
  { value: "text", label: "自然语言描述" },
  { value: "json_example", label: "JSON 示例" },
  { value: "json_schema", label: "JSON Schema" },
];

const PLACEHOLDER: Record<string, string> = {
  text: "例如：生成 20 条订单数据，订单号唯一，金额 10~500，状态从待支付/已支付/已取消中随机",
  json_example: '例如：{"orderNo":"ORD-1","amount":99.5,"status":"待支付"}',
  json_schema: '例如：{"type":"object","properties":{"orderNo":{"type":"string"},"amount":{"type":"number"}}}',
};

export function AiFactoryTab() {
  const { toast } = useApp();
  const [sourceType, setSourceType] = useState("text");
  const [content, setContent] = useState("");
  const [dslText, setDslText] = useState("");
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [columns, setColumns] = useState<string[]>([]);
  const [count, setCount] = useState(20);
  const [busy, setBusy] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const [exitOpen, setExitOpen] = useState<"" | "dataset" | "perf" | "function">("");
  const [exitName, setExitName] = useState("");

  const parseDsl = (): AiDsl | null => {
    try {
      const dsl = JSON.parse(dslText) as AiDsl;
      if (!dsl?.fields?.length) {
        toast("DSL 缺少 fields");
        return null;
      }
      return dsl;
    } catch {
      toast("DSL 不是合法 JSON");
      return null;
    }
  };

  const compile = async () => {
    if (!content.trim()) { toast("请先描述需要什么数据"); return; }
    setBusy(true);
    try {
      const result = await dataToolsApi.aiCompile({
        sourceType: sourceType as "text" | "json_example" | "json_schema",
        content,
        baseDsl: dslText ? parseDsl() : null,
      });
      setDslText(JSON.stringify(result.dsl, null, 2));
      setAttempts(result.attempts);
      toast(`DSL 已生成（第 ${result.attempts} 次尝试）`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "编译失败");
    } finally {
      setBusy(false);
    }
  };

  const execute = async () => {
    const dsl = parseDsl();
    if (!dsl) return;
    setBusy(true);
    try {
      const result = await dataToolsApi.aiExecute(dsl, count);
      setRows(result.rows);
      setColumns(result.columns);
      toast(`已生成 ${result.count} 行`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setBusy(false);
    }
  };

  const doExit = async () => {
    const dsl = parseDsl();
    if (!dsl) return;
    setBusy(true);
    try {
      if (exitOpen === "dataset") {
        const doc = await dataToolsApi.aiSaveAsDataset(dsl, exitName || "AI 造数数据集", count);
        toast(`已存为接口数据集 ${doc.id}（${doc.rowCount} 行），可在接口用例中以 ${"${列名}"} 引用`);
      } else if (exitOpen === "perf") {
        const doc = await dataToolsApi.aiSaveAsPerfDataset(dsl, exitName || "AI 造数数据集", count);
        toast(`已存为性能测试数据集 ${doc.id}（${doc.rowCount} 行），可在压测场景中绑定`);
      } else if (exitOpen === "function") {
        if (!exitName.trim()) { toast("请填写函数名"); setBusy(false); return; }
        const doc = await dataToolsApi.aiRegisterFunction(dsl, exitName.trim(), "由 AI 造数生成");
        toast(`已注册函数 ${doc.name}()，可在任意 ${"${}"} 位置调用`);
      }
      setExitOpen("");
      setExitName("");
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    } finally {
      setBusy(false);
    }
  };

  const exportCsv = async () => {
    const dsl = parseDsl();
    if (!dsl) return;
    try {
      const blob = await dataToolsApi.aiExportCsv(dsl, count);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "ai-dataset.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导出失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="生成行数" value={rows.length} />
        <Stat label="字段数" value={columns.length} />
        <Stat label="编译轮次" value={attempts || "—"} />
        <Stat label="目标条数" value={count} />
      </div>

      <Card
        title="描述需要的数据"
        extra={<span className="text-[11px] text-ink-400">模型只产出 DSL，数据由平台执行生成</span>}
      >
        <div className="space-y-3">
          <div className="flex items-end gap-3">
            <Field label="输入方式" className="w-48">
              <Select opts={SOURCES} value={sourceType} onChange={(e) => setSourceType(e.target.value)} />
            </Field>
            <Field label="生成条数" className="w-32">
              <Input type="number" min={1} max={10000} value={count}
                onChange={(e) => setCount(Number(e.target.value) || 1)} />
            </Field>
            <Btn loading={busy} onClick={() => void compile()}>编译为 DSL</Btn>
          </div>
          <Field label="需求描述" hint={PLACEHOLDER[sourceType]}>
            <textarea
              className="min-h-[96px] w-full rounded-lg border border-line px-2.5 py-2 font-mono text-[12px] outline-none focus:border-brand-400"
              value={content}
              placeholder={PLACEHOLDER[sourceType]}
              onChange={(e) => setContent(e.target.value)}
            />
          </Field>
        </div>
      </Card>

      <Card
        title="造数 DSL"
        extra={<div className="flex items-center gap-2">
          <Tag t={attempts ? `第 ${attempts} 次编译` : "未编译"} c="gray" dot={false} />
          <Btn v="secondary" size="sm" loading={busy} disabled={!dslText} onClick={() => void execute()}>
            执行 DSL
          </Btn>
        </div>}
      >
        {dslText ? (
          <>
            <MonacoEditor value={dslText} language="json" height={220}
              onChange={(value) => setDslText(value ?? "")} />
            <div className="mt-2 text-[11px] text-ink-400">
              可直接修改 DSL 后再次执行；DSL 会作为出口的输入。
            </div>
          </>
        ) : (
          <div className="py-8 text-center text-[12px] text-ink-400">
            还没有 DSL。填写上面的需求后点「编译为 DSL」。
          </div>
        )}
      </Card>

      <Card
        title="生成结果"
        extra={rows.length > 0 ? (
          <div className="flex items-center gap-2">
            <Btn v="secondary" size="sm" onClick={() => setExitOpen("dataset")}>存接口数据集</Btn>
            <Btn v="secondary" size="sm" onClick={() => setExitOpen("perf")}>存性能数据集</Btn>
            <Btn v="secondary" size="sm" onClick={() => setExitOpen("function")}>注册为函数</Btn>
            <Btn v="ghost" size="sm" onClick={() => void exportCsv()}>导出 CSV</Btn>
          </div>
        ) : undefined}
      >
        {rows.length === 0 ? (
          <div className="py-8 text-center text-[12px] text-ink-400">执行 DSL 后在这里查看数据</div>
        ) : (
          <Table
            cols={columns}
            rows={rows.slice(0, 50).map((row) => columns.map((column) => (
              <span className="font-mono text-[11px]">{String(row[column] ?? "")}</span>
            )))}
            empty="没有数据"
          />
        )}
        {rows.length > 50 && <div className="mt-2 text-[11px] text-ink-400">仅展示前 50 行，共 {rows.length} 行</div>}
      </Card>

      <Modal
        open={Boolean(exitOpen)}
        title={exitOpen === "dataset" ? "保存为接口数据集" : exitOpen === "perf" ? "保存为性能测试数据集" : "注册为变量函数"}
        onClose={() => setExitOpen("")}
        footer={<><Btn v="ghost" onClick={() => setExitOpen("")}>取消</Btn>
          <Btn loading={busy} onClick={() => void doExit()}>确认</Btn></>}
      >
        <div className="space-y-2 text-[12px] text-ink-600">
          <div>
            {exitOpen === "dataset" && "将写入数据工厂的 dataSets，接口用例可按 ${列名} 引用。"}
            {exitOpen === "perf" && "将写入性能测试的数据集，可在压测场景中绑定作为参数化 CSV。"}
            {exitOpen === "function" && "将 DSL 注册为可直接调用的函数，每次返回一行数据。"}
          </div>
          <Field label="名称">
            <Input value={exitName} placeholder="数据集名称 / 函数名"
              onChange={(e) => setExitName(e.target.value)} />
          </Field>
          <div className="text-[11px] text-ink-400">影响范围：当前项目；共 {count} 行。</div>
        </div>
      </Modal>
    </div>
  );
}
