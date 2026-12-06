import { useState, type FormEvent } from "react";
import type { QualityEvidence, QualityEvidenceKind } from "@/api/types";
import { DetailDrawer } from "@/components/business";
import { Btn, Card, Field, Input, Table, Textarea } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { Code, date, errorClass, errorText, ResultTag, selectClass, type QualityProps } from "./shared";

export function QualityEvidencePage({ api, workspace, catalog, refresh }: QualityProps) {
  const { data: sources, loading: sourcesLoading, error: sourcesError } = useAsync(api.sources, [], []);
  const [requirement, setRequirement] = useState("");
  const [sourceType, setSourceType] = useState<"requirement" | "design" | "api">("requirement");
  const [kind, setKind] = useState<QualityEvidenceKind>("requirement");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [address, setAddress] = useState(workspace.appUrl);
  const [detail, setDetail] = useState<QualityEvidence>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const source = sources.find(item => item.id === requirement);

  async function action(name: string, callback: () => Promise<void>) {
    setBusy(name);
    setError("");
    setMessage("");
    try {
      await callback();
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy("");
    }
  }

  function add(event: FormEvent) {
    event.preventDefault();
    void action("add", async () => {
      await api.addEvidence({ kind, title, body });
      setTitle("");
      setBody("");
      await refresh();
      setMessage("证据已保存");
    });
  }

  return <div className="space-y-4">
    {(error || message) && <Card><p role={error ? "alert" : "status"} className={error ? errorClass : "text-sm text-ink-700"}>{error || message}</p></Card>}
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Card title="项目证据">
        {workspace.evidence.length ? <Table cols={["证据", "类型", "创建时间"]} rows={workspace.evidence.map(item => [
          item.title, catalog.evidenceTypes[item.kind], date(item.createdAt),
        ])} actions={index => <Btn v="ghost" size="sm" disabled={!!busy}
          onClick={() => action("detail", async () => setDetail(await api.evidence(workspace.evidence[index].id)))}>查看</Btn>} />
          : <p className="text-sm text-ink-500">暂无质量证据。可以从现有需求生成快照，或导入报告和测试材料。</p>}
      </Card>
      <div className="space-y-4">
        <Card title="被测应用">
          <form className="space-y-3" onSubmit={event => {
            event.preventDefault();
            void action("target", async () => { await api.target(address); await refresh(); setMessage("应用地址已保存"); });
          }}>
            <Field label="应用地址" hint="可选，用于登记测试对象。">
              <Input className="w-full" type="url" value={address} maxLength={500} placeholder="https://test.example.com"
                disabled={!workspace.canEdit} onChange={event => setAddress(event.target.value)} />
            </Field>
            {workspace.canEdit && <Btn v="secondary" type="submit" loading={busy === "target"} disabled={!!busy}>保存地址</Btn>}
          </form>
        </Card>
        {workspace.canEdit && <>
          <Card title="引用项目需求">
            <form className="space-y-3" onSubmit={event => {
              event.preventDefault();
              void action("source", async () => {
                await api.snapshot(requirement, sourceType);
                await refresh();
                setMessage("已保存带需求版本的证据快照");
              });
            }}>
              <Field label="需求">
                <select className={selectClass} required value={requirement} onChange={event => {
                  setRequirement(event.target.value); setSourceType("requirement");
                }}>
                  <option value="">{sourcesLoading ? "正在加载…" : "选择需求"}</option>
                  {sources.map(item => <option key={item.id} value={item.id}>{item.title} · {item.version}</option>)}
                </select>
              </Field>
              {sourcesError && <p className={errorClass} role="alert">{sourcesError}</p>}
              <Field label="快照内容">
                <select className={selectClass} value={sourceType} onChange={event => setSourceType(event.target.value as typeof sourceType)}>
                  <option value="requirement">需求正文</option>
                  <option value="design" disabled={!source?.design}>产品原型</option>
                  <option value="api" disabled={!source?.api}>API 契约</option>
                </select>
              </Field>
              <Btn v="secondary" type="submit" disabled={!source || !!busy} loading={busy === "source"}>保存快照</Btn>
            </form>
          </Card>
          <Card title="导入证据">
            <form className="space-y-3" onSubmit={add}>
              <Field label="证据类型">
                <select className={selectClass} value={kind} onChange={event => setKind(event.target.value as QualityEvidenceKind)}>
                  {Object.entries(catalog.evidenceTypes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
              </Field>
              <Field label="证据标题"><Input required maxLength={120} className="w-full" value={title} onChange={event => setTitle(event.target.value)} /></Field>
              <Field label="从文件读取">
                <Input className="w-full py-1.5" type="file" accept=".txt,.md,.json,.log,.csv,.xml,.yaml,.yml,application/json,text/plain"
                  onChange={event => {
                    const file = event.target.files?.[0];
                    if (!file) return;
                    void action("file", async () => {
                      if (file.size > 80000) throw new Error("证据文件最多支持 20,000 字符");
                      const text = await file.text();
                      if (text.length > 20000) throw new Error("证据文件最多支持 20,000 字符");
                      setBody(text);
                      setTitle(current => current || file.name.slice(0, 120));
                    });
                  }} />
              </Field>
              <Field label="证据内容" hint="支持文本、Markdown、JSON、API 契约及 JUnit XML。">
                <Textarea required maxLength={20000} rows={6} className="w-full font-mono" value={body} onChange={event => setBody(event.target.value)} />
              </Field>
              <Btn type="submit" disabled={!!busy} loading={busy === "add"}>保存证据</Btn>
            </form>
          </Card>
        </>}
      </div>
    </div>
    <DetailDrawer open={!!detail} title={detail?.title ?? ""} onClose={() => setDetail(undefined)} fields={detail ? [
      { label: "证据类型", value: catalog.evidenceTypes[detail.kind] },
      { label: "来源", value: detail.source ? detail.source.id + " · " + detail.source.version : "项目导入" },
      { label: "创建时间", value: date(detail.createdAt) },
    ] : []}>
      {detail && <div className="space-y-3">
        {detail.analysis && <section className="space-y-2">
          <h4 className="text-sm font-semibold">性能阈值评估 · {detail.analysis.requests} 个请求</h4>
          {detail.analysis.metrics.map(metric => <div className="flex flex-wrap items-center justify-between gap-2 text-xs" key={metric.key}>
            <span>{metric.key === "p95_ms" ? "P95 延迟" : "失败率"}：{metricValue(metric.key, metric.value)} / 上限 {metricValue(metric.key, metric.limit)}</span>
            <ResultTag status={metric.passed ? "pass" : "review"} />
          </div>)}
        </section>}
        {detail.analysisNote && <p className="text-xs text-ink-500">{detail.analysisNote}</p>}
        <Code value={detail.body} />
      </div>}
    </DetailDrawer>
  </div>;
}

function metricValue(key: string, value: number) {
  return key === "p95_ms" ? value + " ms" : (value * 100).toLocaleString("zh-CN", { maximumFractionDigits: 4 }) + "%";
}
