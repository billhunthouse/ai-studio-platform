import type { MutableRefObject } from "react";

export interface GraphNode {
  id: string;
  /** 接口节点覆盖率状态（covered/partial/uncovered），其余类型为 null */
  coverage?: { status: string; cases: number; passed: number } | null;
  /** 实体原始 id（去类型前缀），用于跳转实体详情 */
  rawId: string;
  type: string;
  name: string;
  subtitle: string;
  service: string;
  sources: string[];
  degree: number;
}

export interface GraphEdge {
  source: string;
  target: string;
  relType: string;
  /** 关系来源（CODE_SCAN/DOC_PARSE/AI_INFER/HUMAN/SPEC/OTEL_RUNTIME） */
  evidence: string;
  status?: string;
}

export const NODE_COLOR: Record<string, string> = {
  requirement: "#6366f1", page: "#f59e0b", api: "#10b981",
  code_artifact: "#64748b", table: "#0ea5e9",
  frontend_app: "#ec4899", microservice: "#8b5cf6", gateway: "#14b8a6", system: "#f97316",
};
export const TYPE_CN: Record<string, string> = {
  requirement: "需求", page: "页面", api: "接口", code_artifact: "代码", table: "数据表",
  frontend_app: "前端应用", microservice: "微服务", gateway: "网关", system: "系统",
};

/** 列顺序（从左到右阅读动线）：前端应用 → 需求 → 页面 → 接口 → 代码 → 数据表 → 微服务 */
export const COLUMN_ORDER = ["frontend_app", "requirement", "page", "api",
  "code_artifact", "table", "microservice", "gateway", "system"];

export const CARD_W = 212;
export const CARD_H = 44;
export const COL_GAP = 96;
export const ROW_GAP = 12;
export const TOP = 46;

export const REL_COLOR: Record<string, string> = {
  http_call: "#3b82f6", rpc: "#8b5cf6", mq_pub: "#f59e0b", mq_sub: "#f59e0b",
  event: "#eab308", gateway_route: "#14b8a6", config_key: "#94a3b8", cross_db_read: "#10b981",
  BELONGS_TO: "#c4b5fd",
};

export interface Placed extends GraphNode {
  x: number; y: number;
}

export interface CanvasProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  dimmed: Set<string>;
  onNodeClick?: (node: GraphNode) => void;
  onNodeDoubleClick?: (node: GraphNode) => void;
  canvasRefOut?: MutableRefObject<HTMLCanvasElement | null>;
  /** type=按实体类型着色；coverage=接口按覆盖率着色（绿已覆盖/黄部分/红未覆盖） */
  colorMode?: "type" | "coverage";
}
