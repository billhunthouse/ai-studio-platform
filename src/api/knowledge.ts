import { del, get, post, upload } from "./http";
import type { KbDocument, KnowledgeBase, RecallHit, Task } from "./types";

export const knowledgeApi = {
  list: () => get<KnowledgeBase[]>("/knowledge"),
  create: (input: { name: string; description: string; embedding: string }) => post<KnowledgeBase>("/knowledge", input),
  remove: (id: string) => del<null>(`/knowledge/${encodeURIComponent(id)}`),
  docs: (kbId?: string) => get<KbDocument[]>(`/knowledge/docs${kbId ? `?kbId=${encodeURIComponent(kbId)}` : ""}`),
  upload: (kbId: string, file: File) => {
    const form = new FormData();
    form.append("kbId", kbId);
    form.append("file", file);
    return upload<KbDocument>("/knowledge/docs", form);
  },
  reparse: (docId: string) => post<KbDocument>(`/knowledge/docs/${encodeURIComponent(docId)}/reparse`),
  removeDoc: (id: string) => del<null>(`/knowledge/docs/${encodeURIComponent(id)}`),
  chunks: (docId: string) => get<{ index: number; content: string }[]>(`/knowledge/docs/${encodeURIComponent(docId)}/chunks`),
  index: (id: string) => post<Task>(`/knowledge/${encodeURIComponent(id)}/index`),
  recall: (query: string, topK = 5, mode: "keyword" | "hybrid" = "keyword", rerank = false, kbId?: string) => post<RecallHit[]>("/knowledge/recall", { query, topK, mode, rerank, kbId }),

  /** 评测集（批次 6） */
  evalsets: () => get<import("./types").EvalSet[]>("/knowledge/evalsets"),
  createEvalset: (name: string, kbId?: string) => post<import("./types").EvalSet>("/knowledge/evalsets", { name, kbId }),
  removeEvalset: (id: string) => del<boolean>(`/knowledge/evalsets/${encodeURIComponent(id)}`),
  evalQuestions: (id: string) => get<import("./types").EvalQuestion[]>(`/knowledge/evalsets/${encodeURIComponent(id)}/questions`),
  addEvalQuestion: (id: string, body: { question: string; expectDoc?: string; points?: string }) =>
    post<import("./types").EvalQuestion>(`/knowledge/evalsets/${encodeURIComponent(id)}/questions`, body),
  removeEvalQuestion: (questionId: string) => del<boolean>(`/knowledge/eval-questions/${encodeURIComponent(questionId)}`),
  importEvalQuestions: (id: string, text: string) =>
    post<{ added: number; skipped: number }>(`/knowledge/evalsets/${encodeURIComponent(id)}/import`, { text }),
  runEval: (id: string, topK = 5) =>
    post<import("./types").EvalRun>(`/knowledge/evalsets/${encodeURIComponent(id)}/run?topK=${topK}`),
  evalRuns: (id: string) => get<import("./types").EvalRun[]>(`/knowledge/evalsets/${encodeURIComponent(id)}/runs`),

  /** 矛盾检测（批次 6） */
  runContradiction: (kbId: string) => post<{ id: string }>("/knowledge/contradictions/run", { kbId }),
  contradictions: (params: { kbId?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params.kbId) qs.set("kbId", params.kbId);
    if (params.status) qs.set("status", params.status);
    return get<import("./types").KbConflict[]>(`/knowledge/contradictions${qs.toString() ? `?${qs}` : ""}`);
  },
  handleConflict: (id: string, action: "confirm" | "ignore") =>
    post<import("./types").KbConflict>(`/knowledge/contradictions/${encodeURIComponent(id)}/handle`, { action }),

  /** WeKnora 外部知识源（AI 智能浏览器 / 外部 RAG） */
  weknoraStatus: () => get<{
    connected: boolean;
    baseUrl: string;
    latencyMs: number;
    knowledgeBases: { id: string; name: string; type: string }[];
    error: string;
  }>("/weknora/status"),
  weknoraSearch: (query: string, topK = 5, kbId?: string) =>
    post<{ title: string; content: string; score: number; source: string }[]>(
      "/weknora/search", { query, topK, kbId }
    ),
  weknoraSync: (kbId = "", projectId = "") =>
    post<{ docs: number; chunks: number; knowledgeBases: number }>("/weknora/sync", { kbId, projectId }),
};
