import type { Assertion, MiddlewareCheck } from "@/api/types";

const DB_MODE_LABEL: Record<string, string> = {
  list_page: "数据库：当前页记录数与查询结果一致，逐行字段比对",
  list_rows: "数据库：当前页记录数与查询结果一致，逐行字段比对",
  count: "数据库：接口返回数量与库中数量一致",
  consistency: "数据库：接口字段与库中记录一致",
  landing: "数据库：落库记录存在",
  no_side_effect: "数据库：请求前后无副作用",
};

/** 根据断言与中间件检查点生成可读的测试描述。 */
export function buildCaseDescription({
  assertions,
  dbMode,
  middlewareChecks,
}: {
  assertions: Assertion[];
  dbMode?: string;
  middlewareChecks: MiddlewareCheck[];
}): string {
  const parts: string[] = [];
  for (const assertion of assertions) {
    const expected = assertion.expected || "—";
    if (assertion.type === "状态码") {
      parts.push(`HTTP ${expected}`);
    } else if (assertion.type === "JSONPath" && assertion.expression === "$.code") {
      parts.push(`业务码 code=${expected}`);
    } else if (assertion.type === "JSONPath") {
      parts.push(`${assertion.expression}=${expected}`);
    } else if (assertion.type === "gRPC状态") {
      parts.push(`gRPC 状态 ${expected}`);
    } else if (assertion.type === "Thrift状态") {
      parts.push(`Thrift 状态 ${expected}`);
    } else if (assertion.type === "Dubbo状态") {
      parts.push(`Dubbo 状态 ${expected}`);
    } else if (assertion.type === "消息数量") {
      parts.push(`收到消息 ${expected} 条`);
    } else if (assertion.type === "响应包含") {
      parts.push(`${assertion.expression} 包含 ${expected}`);
    } else if (assertion.type === "响应字段存在") {
      parts.push(`字段 ${assertion.expression} ${expected}`);
    } else if (assertion.type === "响应头包含") {
      parts.push(`响应头 ${assertion.expression} 包含 ${expected}`);
    } else if (assertion.type === "响应时间") {
      parts.push(`响应时间 ${expected}`);
    }
  }
  if (dbMode && DB_MODE_LABEL[dbMode]) {
    parts.push(DB_MODE_LABEL[dbMode]);
  }
  for (const check of middlewareChecks.filter((item) => item.enabled)) {
    const label = check.type === "redis" ? "Redis" : "MQ";
    const target = check.target || "未指定目标";
    const expected = check.expectation || "—";
    const command = check.command ? `${check.command} ` : "";
    parts.push(`${label}：${command}${target} 期望 ${expected}`);
  }
  return parts.length > 0 ? parts.join("；") : "HTTP 200 且业务码为 0";
}
