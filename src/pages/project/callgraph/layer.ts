import type { ChainNode } from "@/api/types";

/** 代码分层角色（controller → service → 数据访问/中间件）。 */
export type LayerRole =
  | "controller"
  | "service"
  | "repository"
  | "entity"
  | "db"
  | "redis"
  | "mq"
  | "util"
  | "other";

export interface LayerTag {
  role: LayerRole;
  label: string;
  tone: "blue" | "green" | "gray" | "amber" | "red";
}

const LAYER_DEFS: { role: LayerRole; label: string; tone: LayerTag["tone"]; kw: RegExp }[] = [
  { role: "controller", label: "Controller", tone: "blue", kw: /controller|handler|resource|endpoint|facade|api(?:impl)?$/i },
  { role: "service", label: "Service", tone: "green", kw: /service|biz|business|use ?case|manager|logic|process/i },
  { role: "repository", label: "Repository", tone: "amber", kw: /repository|mapper|dao|data ?source|gateway|client|connector|reader|writer|repositoryimpl|mapperimpl/i },
  { role: "entity", label: "Entity", tone: "gray", kw: /(?:^| )(?:entity|model|dto|vo|do|po|bo|domain)\b|^entity|^model|^dto|^vo|^po|^do|^bo\b/i },
  { role: "db", label: "DB", tone: "red", kw: /jdbc|jpa|hibernate|mybatis|sql|db|database|datasource/i },
  { role: "redis", label: "Redis", tone: "red", kw: /redis|cache|jedis|lettuce/i },
  { role: "mq", label: "MQ", tone: "red", kw: /mq|kafka|rabbit|rocket|pulsar|amqp|producer|consumer|listener|topic|queue/i },
  { role: "util", label: "Util", tone: "gray", kw: /util|helper|common|tool|config|builder|factory|adapter|converter/i },
];

/**
 * 按类名启发式判断节点分层角色。
 * 规则：优先取类名 klass（不含包名），再看方法名 name 兜底；无命中归 other。
 */
export function layerOf(node: ChainNode): LayerTag {
  const klass = node.klass ?? "";
  const name = node.name ?? "";
  // 优先用类名（含包名时取最后一段），再拼接方法名增强匹配
  const subject = `${klass} ${name}`;
  for (const def of LAYER_DEFS) {
    if (def.kw.test(subject)) return { role: def.role, label: def.label, tone: def.tone };
  }
  return { role: "other", label: "Other", tone: "gray" };
}

/** 分层角色的展示顺序（用于在说明区给出图例）。 */
export const LAYER_LEGEND: LayerTag[] = [
  { role: "controller", label: "Controller", tone: "blue" },
  { role: "service", label: "Service", tone: "green" },
  { role: "repository", label: "Repo/Dao", tone: "amber" },
  { role: "db", label: "DB", tone: "red" },
  { role: "redis", label: "Redis", tone: "red" },
  { role: "mq", label: "MQ", tone: "red" },
];
