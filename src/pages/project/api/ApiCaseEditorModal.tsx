import { useEffect, useState } from "react";
import { apiTestApi, testcasesApi, traceApi } from "@/api";
import type { Assertion, CasePriority, CaseRunReport, MiddlewareCheck, TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Modal } from "@/components/ui";
import { CaseBasicInfoSection } from "./CaseBasicInfoSection";
import { CaseStepsSection } from "./CaseStepsSection";
import { CaseChecksSection, toLastResult } from "./CaseChecksSection";
import { buildCaseDescription } from "./caseDescription";

/** AITS 式宽幅用例编辑：基本信息、用例步骤、校验点同页；测试脚本仅后端保存，不暴露。 */
export function ApiCaseEditorModal({ open, mode, initial, relatedApi, onClose, onSaved }: {
  open: boolean;
  mode: "create" | "edit";
  initial: TestCase | null;
  relatedApi: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { toast } = useApp();
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<CasePriority>("P1");
  const [type, setType] = useState("正向");
  const [precondition, setPrecondition] = useState("");
  const [expected, setExpected] = useState("");
  const [filledPath, setFilledPath] = useState("");
  const [sampleBusy, setSampleBusy] = useState(false);
  const [assertions, setAssertions] = useState<Assertion[]>([]);
  const [extractions, setExtractions] = useState<Array<{ name: string; expression: string }>>([]);
  const [dbCheck, setDbCheck] = useState("");
  const [verifyDbMode, setVerifyDbMode] = useState("");
  const [middlewareChecks, setMiddlewareChecks] = useState<MiddlewareCheck[]>([]);
  const [query, setQuery] = useState("");
  const [headers, setHeaders] = useState<Array<{ key: string; value: string }>>([]);
  const [body, setBody] = useState("");
  const [runReport, setRunReport] = useState<CaseRunReport | null>(null);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  /** 用接口真实样本填充查询串、请求体与路径值，避免页面上出现空参数。 */
  const fillSample = async () => {
    const related = (relatedApi || initial?.relatedApi || "").trim();
    if ((initial?.protocol || "http").toLowerCase() !== "http" || related.toUpperCase().startsWith("WS ")) {
      return; // WebSocket 用例没有 HTTP 样本可探测
    }
    const [method, ...rest] = related.split(" ");
    const path = rest.join(" ");
    if (!method || !path) return;
    setSampleBusy(true);
    try {
      const sample = await apiTestApi.sample(method, path);
      if (sample.filledPath) setFilledPath(sample.filledPath);
      if (sample.query) setQuery(sample.query.replace(/^\?/, ""));
      if (sample.body) setBody(JSON.stringify(sample.body, null, 2));
    } catch {
      // 取不到真实样本时保留手填，不阻断编辑
    } finally {
      setSampleBusy(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setError("");
    setTitle(initial?.title ?? "");
    setPriority(initial?.priority ?? "P1");
    setType(initial?.type ?? "正向");
    setPrecondition(initial?.precondition ?? "");
    const initialChecks = initial?.middlewareChecks ?? [];
    const genericDescription = !initial?.expected
      || initial.expected === "HTTP 200，业务码为 0"
      || initial.expected === "HTTP 200 且业务码为 0";
    setExpected(genericDescription && initial
      ? buildCaseDescription({
          assertions: initial.assertions ?? [],
          dbMode: initial.verifyDb?.mode,
          middlewareChecks: initialChecks,
        })
      : initial?.expected ?? "");
    setFilledPath("");
    setAssertions(initial?.assertions ?? []);
    setExtractions(initial?.extractions ?? []);
    setDbCheck(initial?.dbCheck ?? "");
    setVerifyDbMode(initial?.verifyDb?.mode ?? "");
    setMiddlewareChecks(initialChecks);
    setQuery(initial?.requestQuery ?? "");
    setHeaders(Object.entries(initial?.requestHeaders ?? {}).map(([key, value]) => ({ key, value })));
    setBody(initial?.requestMessages?.length
      ? JSON.stringify(initial.requestMessages, null, 2)
      : initial?.requestBody ? JSON.stringify(initial.requestBody, null, 2) : "");
    setRunReport(null);
  }, [open, initial]);

  // 打开时若用例没有请求参数，自动按真实样本补齐（已有值不覆盖）
  useEffect(() => {
    if (!open) return;
    if (initial?.requestQuery || initial?.requestBody) return;
    void fillSample();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initial?.id]);

  const save = async () => {
    if (!title.trim()) { setError("请填写用例标题"); return; }
    let requestBody: Record<string, unknown> | null = null;
    let requestMessages: Array<Record<string, unknown>> | null = null;
    if (body.trim()) {
      try {
        const parsed = JSON.parse(body) as unknown;
        if (Array.isArray(parsed)) requestMessages = parsed as Array<Record<string, unknown>>;
        else requestBody = parsed as Record<string, unknown>;
      } catch {
        setError("请求体不是合法 JSON");
        return;
      }
    }
    setBusy(true);
    setError("");
    const payload = {
      title: title.trim(), priority, type, precondition, expected,
      assertions, extractions, requestQuery: query,
      requestHeaders: Object.fromEntries(headers.filter((h) => h.key).map((h) => [h.key, h.value])),
      requestBody, requestMessages, dbCheck, middlewareChecks,
    };
    try {
      if (mode === "create") {
        await testcasesApi.create({
          ...payload, steps: [], module: initial?.module || "接口用例",
          source: "手工", owner: "", caseType: "api", relatedApi,
        });
        toast("用例已创建");
      } else if (initial) {
        // 不提交 script：测试脚本由后端保存，页面不暴露
        await testcasesApi.update(initial.id, payload);
        toast("用例已保存");
      }
      onSaved();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  const run = async () => {
    if (!initial) return;
    setRunning(true);
    try {
      const report = await testcasesApi.run(initial.id, {
        force: initial.relatedApi?.startsWith("DELETE"),
      });
      setRunReport(report);
      onSaved();
      toast(`执行完成：${report.verdict ?? "—"}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setRunning(false);
    }
  };

  const generateDescription = () => {
    setExpected(buildCaseDescription({
      assertions, dbMode: verifyDbMode, middlewareChecks,
    }));
  };

  const refreshDbCheck = async () => {
    if (!initial) return;
    try {
      const result = await testcasesApi.refreshDbCheck(initial.id);
      setDbCheck(result.dbCheck);
      const mode = String(result.verifyDb.mode ?? "");
      setVerifyDbMode(mode);
      setExpected(buildCaseDescription({ assertions, dbMode: mode, middlewareChecks }));
      toast(result.message);
    } catch (e) {
      toast(e instanceof Error ? e.message : "刷新数据库校验失败");
    }
  };

  const fillAssertions = async () => {
    const related = (relatedApi || initial?.relatedApi || "").trim();
    const [method, ...rest] = related.split(" ");
    const path = rest.join(" ");
    const next: Assertion[] = [{ type: "状态码", expression: "-", expected: "200" }];
    try {
      const contract = await traceApi.apiContract(method, path) as unknown as {
        responseSchema?: { shape?: string; fields?: Array<{ name?: string }> };
      };
      next.push({ type: "JSONPath", expression: "$.code", expected: "0" });
      const response = contract?.responseSchema ?? {};
      next.push({
        type: "响应字段存在",
        expression: response.shape === "page" ? "$.data.records" : "$.data",
        expected: "非空",
      });
      for (const field of (response.fields ?? []).slice(0, 2)) {
        if (field.name) next.push({ type: "响应字段存在", expression: `$.data.${field.name}`, expected: "存在" });
      }
      toast("已按接口契约补齐校验点，请保存");
    } catch {
      next.push(
        { type: "JSONPath", expression: "$.code", expected: "0" },
        { type: "响应字段存在", expression: "$.data", expected: "非空" },
      );
      toast("未取到接口契约，已填入通用校验点，请按需调整");
    }
    setAssertions(next);
    setExpected(buildCaseDescription({ assertions: next, dbMode: verifyDbMode, middlewareChecks }));
  };

  const last = toLastResult(runReport, initial?.lastRun);

  return (
    <Modal open={open} title="API 测试用例编辑" onClose={onClose} width="max-w-5xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        {mode === "edit" && <Btn v="secondary" loading={running} onClick={() => void run()}>运行</Btn>}
        <Btn loading={busy} onClick={() => void save()}>{mode === "create" ? "创建" : "保存"}</Btn>
      </>}>
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-500">
          <code className="font-mono">{relatedApi || initial?.relatedApi || "未关联接口"}</code>
          {initial && <span className="text-ink-400">{initial.id}</span>}
          <span className="flex-1" />
          <Btn v="ghost" size="sm" onClick={() => void fillAssertions()}>按接口契约补齐校验点</Btn>
        </div>
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}

        <CaseBasicInfoSection
          title={title} onTitle={setTitle}
          priority={priority} onPriority={setPriority}
          type={type} onType={setType}
          expected={expected} onExpected={setExpected}
          precondition={precondition} onPrecondition={setPrecondition}
          onGenerateDescription={generateDescription}
        />

        <div className="border-t border-ink-100" />
        <CaseStepsSection
          relatedApi={relatedApi || initial?.relatedApi || ""}
          filledPath={filledPath}
          query={query} onQuery={setQuery}
          headers={headers} onHeaders={setHeaders}
          body={body} onBody={setBody}
          extractions={extractions} onExtractions={setExtractions}
          onFillSample={() => void fillSample()} filling={sampleBusy}
        />

        <div className="border-t border-ink-100" />
        <CaseChecksSection
          assertions={assertions} onAssertions={setAssertions}
          dbCheck={dbCheck} onDbCheck={setDbCheck}
          verifyDbMode={initial?.verifyDb?.mode}
          middlewareChecks={middlewareChecks} onMiddlewareChecks={setMiddlewareChecks}
          last={last} onFillAssertions={() => void fillAssertions()}
          onRefreshDbCheck={mode === "edit" ? () => void refreshDbCheck() : undefined}
        />
      </div>
    </Modal>
  );
}
