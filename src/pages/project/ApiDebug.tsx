import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiTestApi, dataFactoryApi, testcasesApi, traceApi } from "@/api";
import type { ApiResponse, Assertion, DataSet } from "@/api/types";
import { DatasetRunner } from "@/components/business/DatasetRunner";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { VariableHint } from "@/components/business";
import { useAuth } from "@/store/auth";
import { Btn, Input, Select, Table, Tag, Textarea } from "@/components/ui";
import { DebugApiSidebar } from "./api/debug/DebugApiSidebar";
import { DebugResponsePanel } from "./api/debug/DebugResponsePanel";
import { cx } from "@/lib/cx";

const BASE = "http://127.0.0.1:8086";

type Sample = { filledPath: string; query: string; body: Record<string, unknown> | null; auth: string; notes: string[] };

function parseQuery(query: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const pair of (query || "").replace(/^\?/, "").split("&")) {
    if (!pair) continue;
    const [key, ...rest] = pair.split("=");
    if (!key) continue;
    try {
      out[decodeURIComponent(key)] = decodeURIComponent(rest.join("="));
    } catch {
      out[key] = rest.join("=");
    }
  }
  return out;
}

function sampleText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function pathParamValue(template: string, filled: string, name: string): string {
  const parts = (template || "").split("/");
  const values = (filled || "").split("/");
  if (parts.length !== values.length) return "";
  const index = parts.findIndex((part) => part === `{${name}}` || part.includes(`{${name}}`));
  return index >= 0 ? (values[index] ?? "") : "";
}

const TABS = ["Params", "Body", "Headers", "断言"] as const;
type Tab = (typeof TABS)[number];
type AuthChoice = "auto" | "admin" | "customer" | "none";

const AUTH_LABELS: Record<AuthChoice, string> = {
  auto: "身份: 自动", admin: "身份: 管理端", customer: "身份: C 端会员", none: "身份: 不注入",
};
const AUTH_FROM_LABEL: Record<string, AuthChoice> = Object.fromEntries(
  Object.entries(AUTH_LABELS).map(([k, v]) => [v, k as AuthChoice]),
);

interface ApiRow { id: string; method: string; path: string; summary: string; service: string }

interface Contract {
  method: string; path: string; summary: string; service: string; authRequirement: string;
  requestSchema: {
    params?: Array<{ in: string; name: string; type?: string; required?: boolean; description?: string; example?: string }>;
    bodyFields?: Array<{ name: string; type?: string; required?: boolean; description?: string; example?: string }>;
    bodyType?: string;
  };
}

/** 从契约描述里解析枚举取值，如 "售后类型：REFUND仅退款 / REFUND_RETURN退货退款"。 */
function parseEnums(desc: string | undefined): string[] {
  if (!desc) return [];
  const m = desc.match(/[:：]\s*(.+)$/);
  if (!m) return [];
  return m[1].split(/[;；/、]/).map((s) => s.trim()).filter((s) => /^[A-Z][A-Z_0-9]*$/.test(s));
}

function ParamCell({ desc, value, onChange }: {
  desc: string; value: string; onChange: (v: string) => void;
}) {
  const enums = parseEnums(desc);
  if (enums.length > 0) {
    return (
      <Select opts={["", ...enums]} className="w-full min-w-32" value={value} onChange={(e) => onChange(e.target.value)} />
    );
  }
  return <Input className="w-full min-w-32 font-mono text-[11px]" value={value} onChange={(e) => onChange(e.target.value)} />;
}

export function ApiDebug() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { toast, projectId } = useApp();
  const { user } = useAuth();

  // 接口选择（真实追溯清单）
  const { data: apis, loading: apisLoading } = useAsync<ApiRow[]>(
    () => traceApi.apis() as unknown as Promise<ApiRow[]>, [projectId], []);
  const [contract, setContract] = useState<Contract | null>(null);
  const [loadingContract, setLoadingContract] = useState(false);

  // 请求状态
  const initialPath = params.get("path") ?? "";
  const [protocol, setProtocol] = useState<"http" | "websocket" | "grpc" | "thrift" | "dubbo">("http");
  const [operation, setOperation] = useState("");
  const [protoSource, setProtoSource] = useState("");
  const [protoName, setProtoName] = useState("");
  const [thriftTransport, setThriftTransport] = useState("framed");
  const [thriftProtocol, setThriftProtocol] = useState("binary");
  const [dubboInterface, setDubboInterface] = useState("");
  const [dubboMethod, setDubboMethod] = useState("");
  const [dubboParameterTypes, setDubboParameterTypes] = useState("");
  const [dubboRegistry, setDubboRegistry] = useState("");
  const [dubboGroup, setDubboGroup] = useState("");
  const [dubboVersion, setDubboVersion] = useState("");
  const [dubboToken, setDubboToken] = useState("");
  const [method, setMethod] = useState(params.get("method") ?? "GET");
  const [url, setUrl] = useState(initialPath ? `${BASE}${initialPath}` : "");
  const [auth, setAuth] = useState<"auto" | "admin" | "customer" | "none">("auto");
  const [paramValues, setParamValues] = useState<Record<string, string>>({});
  const [bodyValues, setBodyValues] = useState<Record<string, string>>({});
  const [bodyMode, setBodyMode] = useState<"表格" | "JSON">("表格");
  const [bodyJson, setBodyJson] = useState("");
  const [extraHeaders, setExtraHeaders] = useState<Array<{ key: string; value: string }>>([]);
  const [assertions, setAssertions] = useState<Assertion[]>([
    { type: "状态码", expression: "-", expected: "200" },
    { type: "JSONPath", expression: "$.code", expected: "0" },
  ]);
  const [tab, setTab] = useState<Tab>("Params");
  const [res, setRes] = useState<ApiResponse | null>(null);
  const [prettyJson, setPrettyJson] = useState(true);
  const [sending, setSending] = useState(false);

  /** 把真实样本回填到 URL / 参数表 / Body 表。 */
  const applySample = (c: Contract | null, s: Sample) => {
    const queryValues = parseQuery(s.query);
    const pv: Record<string, string> = {};
    if (c) {
      for (const p of c.requestSchema.params ?? []) {
        if (p.in === "path") pv[p.name] = pathParamValue(c.path, s.filledPath, p.name) || p.example || "";
        else if (p.in === "query") {
          pv[p.name] = queryValues[p.name] ?? (p.required ? (p.example ?? "") : "");
        }
      }
    }
    setParamValues(pv);
    const bv: Record<string, string> = {};
    if (c) {
      for (const f of c.requestSchema.bodyFields ?? []) {
        const value = s.body?.[f.name];
        bv[f.name] = value !== undefined && value !== null
          ? sampleText(value)
          : (f.required ? (f.example ?? "") : "");
      }
    }
    for (const [key, value] of Object.entries(s.body ?? {})) {
      if (!(key in bv)) bv[key] = sampleText(value);
    }
    setBodyValues(bv);
    setBodyJson(s.body ? JSON.stringify(s.body, null, 2) : "");
    let path = s.filledPath;
    if (c) path = c.path.replace(/\{([^}]+)\}/g, (_, key: string) => pv[key] || `{${key}}`);
    let query = s.query;
    if (c) {
      const params = new URLSearchParams();
      for (const p of c.requestSchema.params ?? []) {
        if (p.in === "query" && pv[p.name]) params.set(p.name, pv[p.name]);
      }
      const built = params.toString();
      if (built) query = `?${built}`;
    }
    setUrl(`${BASE}${path}${query}`);
    setAuth(s.auth === "customer" ? "customer" : "admin");
    // 自动定位到有值的参数页签：有请求体优先 Body，其次 Params，最后 Headers
    const hasBody = Object.values(bv).some((value) => value.trim() !== "")
      || Boolean(s.body && Object.keys(s.body).length > 0);
    const hasParams = Object.values(pv).some((value) => value.trim() !== "");
    const hasHeaders = extraHeaders.some((header) => header.key.trim() !== "");
    setTab(hasBody ? "Body" : hasParams ? "Params" : hasHeaders ? "Headers" : "Params");
  };

  /** 选中真实接口：拉契约 → 探测真实样本 → 自动回填参数与请求体 */
  const pickApi = async (a: ApiRow) => {
    setProtocol("http");
    setLoadingContract(true);
    try {
      let c: Contract | null = null;
      try {
        c = await traceApi.apiContract(a.method, a.path) as unknown as Contract;
        setContract(c);
        setMethod(c.method);
      } catch {
        // 接口不在追溯清单（如手输路径），降级为仅样本探测
        setContract(null);
        setMethod(a.method);
      }
      const s = await apiTestApi.sample(a.method, a.path) as unknown as Sample;
      applySample(c, s);
      toast(`已按真实样本回填：${(c?.summary || a.path)}${s.notes.length ? `（${s.notes[0]}）` : ""}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "样本探测失败");
    } finally {
      setLoadingContract(false);
    }
  };

  /** 手工修改参数后，按契约模板重建 URL（路径参数 + 查询串）。 */
  const updateParam = (name: string, value: string) => {
    const next = { ...paramValues, [name]: value };
    setParamValues(next);
    if (!contract) return;
    const path = contract.path.replace(/\{([^}]+)\}/g, (_, key: string) => next[key] || `{${key}}`);
    const params = new URLSearchParams();
    for (const p of contract.requestSchema.params ?? []) {
      if (p.in === "query" && next[p.name]) params.set(p.name, next[p.name]);
    }
    const query = params.toString();
    setUrl(`${BASE}${path}${query ? `?${query}` : ""}`);
  };

  /** 重新探测真实样本并回填（不重新选择接口）。 */
  const refillSample = async () => {
    const path = contract?.path || url.replace(BASE, "").split("?")[0];
    if (!path) { toast("请先选择接口或填写 URL"); return; }
    setLoadingContract(true);
    try {
      const s = await apiTestApi.sample(method, path) as unknown as Sample;
      applySample(contract, s);
      toast(`已重新回填真实样本${s.notes.length ? `（${s.notes[0]}）` : ""}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "样本探测失败");
    } finally {
      setLoadingContract(false);
    }
  };

  /** 协议切换：按协议设置默认方法与断言。 */
  const changeProtocol = (next: "http" | "websocket" | "grpc" | "thrift" | "dubbo") => {
    setProtocol(next);
    setRes(null);
    setContract(null);
    if (next === "http") {
      setMethod("GET");
      setTab("Params");
      setAssertions((current) => current.length === 1 && current[0].type === "响应时间"
        ? [
          { type: "状态码", expression: "-", expected: "200" },
          { type: "JSONPath", expression: "$.code", expected: "0" },
        ]
        : current);
      return;
    }
    setMethod(next === "grpc" ? "GRPC" : next === "thrift" ? "THRIFT" : next === "dubbo" ? "DUBBO" : "WS");
    setBodyMode("JSON");
    setTab("Body");
    setAssertions((current) => {
      const httpDefault = current.length === 2
        && current[0].type === "状态码"
        && current[1].type === "JSONPath"
        && current[1].expression === "$.code";
      const plainTime = current.length === 1 && current[0].type === "响应时间";
      if (!httpDefault && !plainTime) return current;
      if (next === "grpc") return [{ type: "gRPC状态", expression: "-", expected: "OK" }];
      if (next === "thrift") return [{ type: "Thrift状态", expression: "-", expected: "OK" }];
      if (next === "dubbo") return [{ type: "Dubbo状态", expression: "-", expected: "OK" }];
      return [{ type: "响应时间", expression: "-", expected: "< 500ms" }];
    });
  };

  const loadProto = async (file: File | null) => {
    if (!file) return;
    try {
      setProtoSource(await file.text());
      setProtoName(file.name);
      toast(`已加载 proto：${file.name}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "proto 读取失败");
    }
  };

  // 从接口管理/追溯实体页带 path/method 跳转进来时，自动探测真实样本并回填参数
  const bootstrapped = useRef(false);
  useEffect(() => {
    const p = params.get("path");
    const m = params.get("method");
    if (!p || !m || bootstrapped.current) return;
    bootstrapped.current = true;
    void pickApi({ id: "", method: m, path: p, summary: "", service: "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const effectiveAuth = useMemo<"admin" | "customer" | "none">(() => {
    if (auth !== "auto") return auth;
    return url.replace(BASE, "").startsWith("/api/") ? "customer" : "admin";
  }, [auth, url]);

  const buildRequestBody = (): string => {
    if (bodyMode === "JSON") return bodyJson;
    if (!contract) return "";
    const obj: Record<string, unknown> = {};
    for (const f of contract.requestSchema.bodyFields ?? []) {
      const v = bodyValues[f.name];
      if (v === undefined || v === "") continue;
      if (v.trim().startsWith("[") || v.trim().startsWith("{")) {
        try { obj[f.name] = JSON.parse(v); continue; } catch { /* 非法 JSON 按字符串发送 */ }
      }
      const t = (f.type ?? "").toLowerCase();
      if (t.includes("long") || t.includes("int")) obj[f.name] = Number(v) || v;
      else if (t.includes("bool")) obj[f.name] = v === "true";
      else obj[f.name] = v;
    }
    return Object.keys(obj).length ? JSON.stringify(obj) : "";
  };

  // 参数化数据集（地基三）：选中数据集后按行替换 ${字段} 执行
  const { data: datasets } = useAsync(() => dataFactoryApi.datasets("dataset"), [], [] as DataSet[]);

  const send = async () => {
    if (!url.trim()) { toast("请先选择接口或填写 URL"); return; }
    const websocket = protocol === "websocket";
    const grpc = protocol === "grpc";
    const thrift = protocol === "thrift";
    const dubbo = protocol === "dubbo";
    if (websocket && !/^wss?:\/\//i.test(url.trim())) {
      toast("WebSocket 地址需以 ws:// 或 wss:// 开头");
      return;
    }
    if (grpc || thrift) {
      if (!/^(grpcs?:\/\/|thrifts?:\/\/)?[^/\s]+:\d+$/i.test(url.trim())) {
        toast(`${thrift ? "Thrift" : "gRPC"} 目标需为 host:port`);
        return;
      }
      if (!operation.trim()) {
        toast(thrift ? "请填写 Service.Method" : "请填写 gRPC 方法：package.Service/Method");
        return;
      }
    }
    if (thrift && !protoSource.trim()) {
      toast("Thrift 调用需要上传 .thrift IDL");
      return;
    }
    if (dubbo) {
      if (!/^https?:\/\//i.test(url.trim())) {
        toast("Dubbo sidecar 地址需以 http:// 或 https:// 开头");
        return;
      }
      if (!dubboInterface.trim() || !dubboMethod.trim()) {
        toast("Dubbo 调用需要接口名与方法名");
        return;
      }
    }
    setSending(true);
    setRes(null);
    const sendMethod = (dubbo ? "DUBBO" : thrift ? "THRIFT" : grpc ? "GRPC" : websocket ? "WS" : method) as "GET" | "POST" | "PUT" | "DELETE" | "PATCH" | "WS" | "GRPC" | "THRIFT" | "DUBBO";
    try {
      const response = await apiTestApi.send({
        protocol,
        method: sendMethod,
        url,
        body: protocol !== "http" ? bodyJson : method === "GET" ? "" : buildRequestBody(),
        operation: grpc || thrift ? operation.trim() : dubbo ? `${dubboInterface.trim()}#${dubboMethod.trim()}` : undefined,
        proto: grpc || thrift ? protoSource : undefined,
        transport: thrift ? thriftTransport : undefined,
        serialization: thrift ? thriftProtocol : undefined,
        dubboInterface: dubbo ? dubboInterface.trim() : undefined,
        dubboMethod: dubbo ? dubboMethod.trim() : undefined,
        dubboParameterTypes: dubbo
          ? dubboParameterTypes.split(",").map((item) => item.trim()).filter(Boolean) : undefined,
        dubboRegistry: dubbo ? dubboRegistry.trim() : undefined,
        dubboGroup: dubbo ? dubboGroup.trim() : undefined,
        dubboVersion: dubbo ? dubboVersion.trim() : undefined,
        dubboToken: dubbo ? dubboToken.trim() : undefined,
        auth: effectiveAuth,
        headers: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
        assertions,
      });
      setRes(response);
    } catch (e) {
      toast(e instanceof Error ? e.message : "发送失败");
    } finally {
      setSending(false);
    }
  };

  /** 保存为测试用例（关联真实被测接口，可在用例页直接运行） */
  const saveCase = async () => {
    if (protocol === "dubbo") {
      if (!/^https?:\/\//i.test(url.trim())) {
        toast("Dubbo sidecar 地址需以 http:// 或 https:// 开头");
        return;
      }
      if (!dubboInterface.trim() || !dubboMethod.trim()) {
        toast("Dubbo 用例需要接口名与方法名");
        return;
      }
      let payload: Record<string, unknown> | null = null;
      if (bodyJson.trim()) {
        try {
          const parsed = JSON.parse(bodyJson) as unknown;
          payload = Array.isArray(parsed) ? { args: parsed } : parsed as Record<string, unknown>;
        } catch {
          toast("参数不是合法 JSON");
          return;
        }
      }
      const parameterTypes = dubboParameterTypes.split(",").map((item) => item.trim()).filter(Boolean);
      await testcasesApi.create({
        title: `Dubbo · ${dubboInterface.trim()}#${dubboMethod.trim()}`,
        module: "Dubbo",
        type: "正向",
        priority: "P1",
        precondition: `Dubbo sidecar 可访问：${url}`,
        steps: [`连接 sidecar ${url}`, `泛化调用 ${dubboInterface}#${dubboMethod}`, "核对响应"],
        expected: "Dubbo 状态 OK 且响应字段符合预期",
        source: "API 调试",
        owner: user?.name ?? "",
        caseType: "api",
        protocol: "dubbo",
        target: url,
        operation: `${dubboInterface.trim()}#${dubboMethod.trim()}`,
        dubboInterface: dubboInterface.trim(),
        dubboMethod: dubboMethod.trim(),
        dubboParameterTypes: parameterTypes,
        dubboRegistry: dubboRegistry.trim(),
        dubboGroup: dubboGroup.trim(),
        dubboVersion: dubboVersion.trim(),
        dubboToken: dubboToken.trim(),
        relatedApi: `DUBBO ${url}`,
        requestBody: payload,
        assertions,
        requestHeaders: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
      });
      toast("已保存为 Dubbo 测试用例");
      navigate("/project/ecommerce/testcases");
      return;
    }
    if (protocol === "thrift") {
      if (!/^(thrifts?:\/\/)?[^/\s]+:\d+$/i.test(url.trim()) || !operation.trim()) {
        toast("Thrift 用例需要 host:port 与 Service.Method");
        return;
      }
      if (!protoSource.trim()) {
        toast("Thrift 用例需要上传 .thrift IDL");
        return;
      }
      let payload: Record<string, unknown> | null = null;
      if (bodyJson.trim()) {
        try {
          payload = JSON.parse(bodyJson) as Record<string, unknown>;
        } catch {
          toast("请求参数不是合法 JSON");
          return;
        }
      }
      const operationName = operation.trim().replace(/^\/+/, "");
      await testcasesApi.create({
        title: `Thrift · ${operationName}`,
        module: "Thrift",
        type: "正向",
        priority: "P1",
        precondition: `可访问 ${url}，并具备对应 IDL`,
        steps: [`连接 ${url}`, `调用 ${operationName}`, "核对响应"],
        expected: "Thrift 状态 OK 且响应字段符合预期",
        source: "API 调试",
        owner: user?.name ?? "",
        caseType: "api",
        protocol: "thrift",
        target: url,
        operation: operationName,
        thriftIdl: protoSource,
        thriftTransport,
        thriftProtocol,
        relatedApi: `THRIFT ${url}/${operationName}`,
        requestBody: payload,
        assertions,
        requestHeaders: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
      });
      toast("已保存为 Thrift 测试用例");
      navigate("/project/ecommerce/testcases");
      return;
    }
    if (protocol === "grpc") {
      if (!/^(grpcs?:\/\/)?[^/\s]+:\d+$/i.test(url.trim()) || !operation.trim()) {
        toast("gRPC 用例需要 host:port 与 package.Service/Method");
        return;
      }
      let payload: Record<string, unknown> | null = null;
      let requestMessages: Array<Record<string, unknown>> | null = null;
      if (bodyJson.trim()) {
        try {
          const parsed = JSON.parse(bodyJson) as unknown;
          if (Array.isArray(parsed)) {
            requestMessages = parsed as Array<Record<string, unknown>>;
          } else {
            payload = parsed as Record<string, unknown>;
          }
        } catch {
          toast("请求消息不是合法 JSON");
          return;
        }
      }
      const operationName = operation.trim().replace(/^\/+/, "");
      await testcasesApi.create({
        title: `gRPC · ${operationName}`,
        module: "gRPC",
        type: "正向",
        priority: "P1",
        precondition: `可访问 ${url} 且已开启 reflection 或提供 proto`,
        steps: [`连接 ${url}`, `调用 ${operationName}`, "核对响应消息"],
        expected: "gRPC 状态 OK 且响应字段符合预期",
        source: "API 调试",
        owner: user?.name ?? "",
        caseType: "api",
        protocol: "grpc",
        target: url,
        operation: operationName,
        grpcProto: protoSource || undefined,
        relatedApi: `GRPC ${url}/${operationName}`,
        requestBody: payload,
        requestMessages,
        assertions,
        requestHeaders: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
      });
      toast("已保存为 gRPC 测试用例");
      navigate("/project/ecommerce/testcases");
      return;
    }
    if (protocol === "websocket") {
      if (!/^wss?:\/\//i.test(url.trim())) {
        toast("WebSocket 地址需以 ws:// 或 wss:// 开头");
        return;
      }
      let payload: Record<string, unknown> | null = null;
      if (bodyJson.trim()) {
        try {
          payload = JSON.parse(bodyJson) as Record<string, unknown>;
        } catch {
          toast("消息不是合法 JSON");
          return;
        }
      }
      await testcasesApi.create({
        title: `WebSocket · ${url}`,
        module: "WebSocket",
        type: "正向",
        priority: "P1",
        precondition: `可连接 ${url}`,
        steps: [`连接 ${url}`, "发送消息", "核对响应消息"],
        expected: "收到响应消息且断言通过",
        source: "API 调试",
        owner: user?.name ?? "",
        caseType: "api",
        protocol: "websocket",
        relatedApi: `WS ${url}`,
        requestBody: payload,
        assertions,
        requestHeaders: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
      });
      toast("已保存为 WebSocket 测试用例");
      navigate("/project/ecommerce/testcases");
      return;
    }
    const templatePath = contract?.path ?? url.replace(BASE, "");
    await testcasesApi.create({
      title: contract?.summary || `${method} ${templatePath}`,
      module: contract?.service || "调试",
      type: "正向",
      priority: "P1",
      precondition: `可访问 ${method} ${templatePath}${effectiveAuth === "admin" ? "（管理端身份）" : effectiveAuth === "customer" ? "（C 端会员身份）" : ""}`,
      steps: [`发送 ${method} ${templatePath}`, method === "GET" ? "核对返回数据" : "核对业务码与数据写入"],
      expected: "HTTP 200 且业务码为 0；返回数据与操作一致",
      source: "API 调试",
      owner: user?.name ?? "",
      caseType: "api",
      relatedApi: `${method} ${templatePath}`,
      assertions,
      requestHeaders: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
    });
    toast("已保存为 API 测试用例，可在用例页直接运行");
    navigate(`/project/ecommerce/testcases`);
  };

  const pathParams = (contract?.requestSchema.params ?? []).filter((p) => p.in === "path" || p.in === "query");
  const bodyFields = contract?.requestSchema.bodyFields ?? [];
  const protocolLabel = protocol === "http" ? "HTTP" : protocol === "websocket" ? "WebSocket"
    : protocol === "grpc" ? "gRPC" : protocol === "thrift" ? "Thrift" : "Dubbo";

  return (
    <div className="flex items-stretch gap-3">
      <DebugApiSidebar
        apis={apis ?? []}
        selectedPath={contract?.path ?? ""}
        loading={apisLoading || loadingContract}
        onPick={(api) => void pickApi(api)}
      />
      <div className="min-w-0 flex-1 space-y-3">
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-white px-4 py-2.5 shadow-card">
          <Select className="w-28" opts={["HTTP", "WebSocket", "gRPC", "Thrift", "Dubbo"]}
            value={protocolLabel}
            onChange={(e) => changeProtocol(e.target.value === "WebSocket" ? "websocket"
              : e.target.value === "gRPC" ? "grpc" : e.target.value === "Thrift" ? "thrift"
                : e.target.value === "Dubbo" ? "dubbo" : "http")} />
          {protocol === "http" ? (
            <Select opts={["GET", "POST", "PUT", "DELETE", "PATCH"]} className="w-24" value={method} onChange={(e) => setMethod(e.target.value)} />
          ) : <Tag t={protocolLabel} c="blue" dot={false} />}
          <Input className="min-w-[240px] flex-1 font-mono text-[12px]" value={url} onChange={(e) => setUrl(e.target.value)}
            placeholder={protocol === "websocket" ? "ws://127.0.0.1:8086/ws/orders"
              : protocol === "grpc" ? "127.0.0.1:50051"
                : protocol === "thrift" ? "127.0.0.1:9090"
                  : protocol === "dubbo" ? "http://127.0.0.1:8090（sidecar）" : "选择左侧接口，或输入完整 URL"} />
          <Btn onClick={send} disabled={sending}>{sending ? "发送中…" : "发送"}</Btn>
          <Btn v="secondary" onClick={saveCase}>保存为用例</Btn>
        </div>

        <section className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-line bg-white shadow-card">
            <div className="flex flex-wrap items-center gap-2 border-b border-ink-100 bg-ink-50/40 px-4 py-2.5">
              <span className="text-[12px] font-semibold text-ink-800">请求</span>
              {contract ? (
                <div className="flex min-w-0 items-center gap-1.5 text-[11px] text-ink-500">
                  <Tag t={contract.method} c={contract.method === "GET" ? "blue" : "green"} dot={false} />
                  <code className="max-w-[280px] truncate font-mono text-[11px] text-ink-700" title={contract.path}>{contract.path}</code>
                  {contract.summary && <span className="max-w-[180px] truncate">{contract.summary}</span>}
                </div>
              ) : <span className="text-[10px] text-ink-400">从左侧选择接口，或直接输入 URL</span>}
              <span className="flex-1" />
              {loadingContract && <span className="text-[10px] text-ink-400">样本加载中…</span>}
              {protocol === "http" && (
                <Btn v="ghost" size="sm" onClick={() => void refillSample()} disabled={loadingContract}>样本回填</Btn>
              )}
              <Select
                className="h-8 w-36 text-[11px]"
                opts={["身份: 自动", "身份: 管理端", "身份: C 端会员", "身份: 不注入"]}
                value={AUTH_LABELS[auth]}
                onChange={(e) => setAuth(AUTH_FROM_LABEL[e.target.value])}
              />
            </div>
            <div className="min-h-[300px] space-y-3 p-4">
              {(protocol === "grpc" || protocol === "thrift") && (
                <div className="flex flex-wrap items-center gap-2">
                  <Input className="w-full font-mono text-[12px]" value={operation}
                    onChange={(e) => setOperation(e.target.value)}
                    placeholder={protocol === "grpc"
                      ? "package.Service/Method，例如 demo.UserService/GetUser"
                      : "Service.Method，例如 EchoService.echo"} />
                  <label className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-line bg-white px-3 text-[11px] text-ink-600 hover:border-brand-300">
                    {protocol === "grpc" ? "上传 proto（可选）" : "上传 .thrift IDL"}
                    <input type="file" accept=".proto,.thrift" className="hidden" onChange={(e) => void loadProto(e.target.files?.[0] ?? null)} />
                  </label>
                  {protoName && <Tag t={protoName} c="gray" dot={false} />}
                  {protocol === "thrift" && (
                    <>
                      <Select className="w-28" opts={["framed", "buffered"]} value={thriftTransport}
                        onChange={(e) => setThriftTransport(e.target.value)} />
                      <Select className="w-28" opts={["binary", "compact"]} value={thriftProtocol}
                        onChange={(e) => setThriftProtocol(e.target.value)} />
                    </>
                  )}
                </div>
              )}
              {protocol === "dubbo" && (
                <div className="grid grid-cols-2 gap-2">
                  <Input className="font-mono text-[11px]" value={dubboInterface}
                    onChange={(e) => setDubboInterface(e.target.value)} placeholder="com.demo.UserService" />
                  <Input className="font-mono text-[11px]" value={dubboMethod}
                    onChange={(e) => setDubboMethod(e.target.value)} placeholder="getUser" />
                  <Input className="font-mono text-[11px]" value={dubboParameterTypes}
                    onChange={(e) => setDubboParameterTypes(e.target.value)}
                    placeholder="参数类型，逗号分隔：java.lang.Long" />
                  <Input className="font-mono text-[11px]" value={dubboRegistry}
                    onChange={(e) => setDubboRegistry(e.target.value)}
                    placeholder="registry 或直连：zookeeper://... / dubbo://127.0.0.1:20880" />
                  <Input className="font-mono text-[11px]" value={dubboGroup}
                    onChange={(e) => setDubboGroup(e.target.value)} placeholder="group" />
                  <Input className="font-mono text-[11px]" value={dubboVersion}
                    onChange={(e) => setDubboVersion(e.target.value)} placeholder="version" />
                  <Input type="password" className="font-mono text-[11px]" value={dubboToken}
                    onChange={(e) => setDubboToken(e.target.value)} placeholder="sidecar token" />
                </div>
              )}

              <DatasetRunner
                datasets={datasets}
                buildRequest={(row) => ({
                  method: method as "GET" | "POST" | "PUT" | "DELETE" | "PATCH",
                  url,
                  body: buildRequestBody(),
                  auth: effectiveAuth,
                  headers: Object.fromEntries(extraHeaders.filter((h) => h.key).map((h) => [h.key, h.value])),
                  assertions,
                })}
              />

              <div className="flex gap-5 border-b border-ink-100">
                {TABS.map((t) => (
                  <button key={t} onClick={() => setTab(t)}
                    className={cx("relative pb-2 text-[11px] font-medium", tab === t ? "text-brand-600" : "text-ink-500 hover:text-ink-700")}>
                    {t}
                    {tab === t && <span className="absolute inset-x-0 -bottom-px h-0.5 rounded bg-brand-500" />}
                  </button>
                ))}
              </div>

              {tab === "Params" && (
                pathParams.length === 0 ? (
                  <div className="py-4 text-[11px] text-ink-400">
                    {protocol === "websocket" ? "WebSocket 无路径/查询参数"
                      : protocol === "grpc" ? "gRPC 无路径/查询参数，方法在请求行填写"
                        : protocol === "thrift" ? "Thrift 无路径/查询参数，方法在请求行填写"
                          : protocol === "dubbo" ? "Dubbo 无路径/查询参数，接口与方法在请求行填写"
                            : contract ? "该接口无路径/查询参数" : "尚未选择接口"}
                  </div>
                ) : (
                  <Table
                    cols={["参数", "位置", "必填", "值", "说明"]}
                    rows={pathParams.map((p) => [
                      <code className="font-mono text-[11px] font-semibold text-ink-800">{p.name}</code>,
                      <Tag t={p.in} c={p.in === "path" ? "amber" : "gray"} dot={false} />,
                      p.required ? <Tag t="必填" c="red" dot={false} /> : <span className="text-[11px] text-ink-400">可选</span>,
                      <ParamCell desc={p.description ?? ""} value={paramValues[p.name] ?? ""} onChange={(v) => updateParam(p.name, v)} />,
                      <span className="text-[11px] text-ink-500">{p.description || p.type || "—"}</span>,
                    ])}
                  />
                )
              )}

              {tab === "Body" && (
                protocol !== "http" ? (
                  <div className="space-y-2">
                    <div className="text-[10px] text-ink-400">
                      {protocol === "grpc"
                        ? "请求消息 JSON；数组表示多条发送消息（client / bidi streaming），字段名与 proto 一致"
                        : protocol === "thrift"
                          ? "方法参数 JSON；单参数可直接写结构体字段，多参数需按参数名包裹"
                          : protocol === "dubbo"
                            ? "参数数组，按 parameterTypes 顺序提供；单参数也可直接写对象"
                            : "发送一条 JSON 文本消息；留空则只等待服务端推送"}
                    </div>
                    <Textarea className="h-48 w-full font-mono text-xs" spellCheck={false} value={bodyJson}
                      onChange={(e) => setBodyJson(e.target.value)}
                      placeholder={protocol === "grpc" ? '{"id":"1"}'
                        : protocol === "thrift" ? '{"request":{"message":"hi","id":1}}'
                          : protocol === "dubbo" ? '[1] 或 {"id":1}'
                            : '{"type":"subscribe","channels":["orders"]}'} />
                  </div>
                ) : method === "GET" ? (
                  <div className="py-4 text-[11px] text-ink-400">GET 请求无请求体</div>
                ) : bodyFields.length === 0 && bodyMode === "表格" ? (
                  <div className="space-y-2 py-2">
                    <div className="text-[11px] text-ink-400">{contract ? "契约中未解析出请求体字段，请切换 JSON 模式手动填写" : "尚未选择接口"}</div>
                    <Btn v="secondary" size="sm" onClick={() => setBodyMode("JSON")}>切换 JSON 模式</Btn>
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] text-ink-500">编辑模式</span>
                      <Select opts={["表格", "JSON"]} className="w-24" value={bodyMode} onChange={(e) => {
                        const m = e.target.value as "表格" | "JSON";
                        if (m === "JSON" && !bodyJson) {
                          const obj: Record<string, unknown> = {};
                          for (const f of bodyFields) if (bodyValues[f.name]) obj[f.name] = bodyValues[f.name];
                          setBodyJson(JSON.stringify(obj, null, 2));
                        }
                        setBodyMode(m);
                      }} />
                      {contract?.requestSchema.bodyType && <span className="text-[10px] text-ink-400">DTO：{contract.requestSchema.bodyType}</span>}
                    </div>
                    {bodyMode === "表格" ? (
                      <Table
                        cols={["字段", "类型", "必填", "值", "说明"]}
                        rows={bodyFields.map((f) => [
                          <code className="font-mono text-[11px] font-semibold text-ink-800">{f.name}</code>,
                          <span className="font-mono text-[11px] text-ink-500">{f.type}</span>,
                          f.required ? <Tag t="必填" c="red" dot={false} /> : <span className="text-[11px] text-ink-400">可选</span>,
                          <ParamCell desc={f.description ?? ""} value={bodyValues[f.name] ?? ""} onChange={(v) => setBodyValues({ ...bodyValues, [f.name]: v })} />,
                          <span className="text-[11px] text-ink-500">{f.description || "—"}</span>,
                        ])}
                      />
                    ) : (
                      <Textarea className="h-48 w-full font-mono text-xs" spellCheck={false} value={bodyJson} onChange={(e) => setBodyJson(e.target.value)} />
                    )}
                  </div>
                )
              )}

              {tab === "Headers" && (
                <div className="space-y-2">
                  <VariableHint />
                  <div className="rounded-lg bg-ink-50/60 px-3 py-2 text-[11px] leading-5 text-ink-600">
                    Authorization 请求头由平台按所选身份自动注入（当前：<b>{effectiveAuth === "admin" ? "管理端 admin" : effectiveAuth === "customer" ? "C 端会员 张三" : "不注入"}</b>），无需手动填写 token。
                  </div>
                  <Table
                    cols={["Header", "Value", ""]}
                    rows={[
                      ...extraHeaders.map((h, i) => [
                        <Input className="w-full font-mono text-[11px]" value={h.key} onChange={(e) => setExtraHeaders(extraHeaders.map((x, j) => (j === i ? { ...x, key: e.target.value } : x)))} />,
                        <Input className="w-full font-mono text-[11px]" value={h.value} onChange={(e) => setExtraHeaders(extraHeaders.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />,
                        <Btn v="ghost" size="sm" onClick={() => setExtraHeaders(extraHeaders.filter((_, j) => j !== i))}>删除</Btn>,
                      ]),
                      [<Btn v="secondary" size="sm" onClick={() => setExtraHeaders([...extraHeaders, { key: "", value: "" }])}>+ 添加 Header</Btn>, "", ""],
                    ]}
                  />
                </div>
              )}

              {tab === "断言" && (
                <div className="space-y-2">
                  <Table
                    cols={["类型", "表达式", "期望值"]}
                    rows={assertions.map((a, i) => [
                      <Select opts={["状态码", "gRPC状态", "Thrift状态", "Dubbo状态", "消息数量", "JSONPath", "响应包含", "响应字段存在", "响应时间"]} className="w-full" value={a.type}
                        onChange={(e) => setAssertions(assertions.map((x, j) => (j === i ? { ...x, type: e.target.value } : x)))} />,
                      <Input className="w-full font-mono text-[11px]" value={a.expression}
                        onChange={(e) => setAssertions(assertions.map((x, j) => (j === i ? { ...x, expression: e.target.value } : x)))} />,
                      <Input className="w-full font-mono text-[11px]" value={a.expected}
                        onChange={(e) => setAssertions(assertions.map((x, j) => (j === i ? { ...x, expected: e.target.value } : x)))} />,
                    ])}
                  />
                  <Btn v="secondary" size="sm" onClick={() => setAssertions([...assertions, { type: "JSONPath", expression: "$.data", expected: "" }])}>+ 添加断言</Btn>
                </div>
              )}
            </div>
        </section>

        <DebugResponsePanel res={res} prettyJson={prettyJson} onTogglePretty={() => setPrettyJson((current) => !current)} />
      </div>
    </div>
  );
}
