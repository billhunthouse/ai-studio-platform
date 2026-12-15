import { describe, expect, it, vi, beforeEach } from "vitest";

/**
 * 文炫 17 项 · row06 AI 智能浏览器模式（WeKnora 结合）：前端 API 契约。
 * 重点：status 字段形状与页面消费一致；search 必须把 topK 带成数字；
 * sync 必须带 projectId 才能把文档归到当前项目。
 */

const getMock = vi.fn();
const postMock = vi.fn();

vi.mock("./http", () => ({
  get: (...args: unknown[]) => getMock(...args),
  post: (...args: unknown[]) => postMock(...args),
  del: vi.fn(),
  upload: vi.fn(),
  download: vi.fn(),
}));

const { knowledgeApi } = await import("./knowledge");

beforeEach(() => {
  getMock.mockReset();
  postMock.mockReset();
});

describe("knowledgeApi.weknoraStatus", () => {
  it("请求 /weknora/status", async () => {
    getMock.mockResolvedValue({
      connected: true,
      baseUrl: "http://weknora.test.internal",
      latencyMs: 375,
      knowledgeBases: [],
      error: "",
    });
    const st = await knowledgeApi.weknoraStatus();
    expect(getMock).toHaveBeenCalledWith("/weknora/status");
    expect(st.connected).toBe(true);
    expect(st.latencyMs).toBe(375);
  });
});

describe("knowledgeApi.weknoraSearch", () => {
  it("默认 topK=5，kbId 为 undefined 时照样发出", async () => {
    postMock.mockResolvedValue([]);
    await knowledgeApi.weknoraSearch("缺陷严重级别");
    expect(postMock).toHaveBeenCalledWith("/weknora/search", {
      query: "缺陷严重级别",
      topK: 5,
      kbId: undefined,
    });
  });

  it("指定 topK 与 kbId 时原样传递", async () => {
    postMock.mockResolvedValue([]);
    await knowledgeApi.weknoraSearch("性能规范", 10, "kb-0001");
    expect(postMock).toHaveBeenCalledWith("/weknora/search", {
      query: "性能规范",
      topK: 10,
      kbId: "kb-0001",
    });
  });

  it("返回命中带 title/content/score/source", async () => {
    postMock.mockResolvedValue([
      { title: "缺陷规范.md", content: "致命、严重、一般、轻微", score: 0.87, source: "weknora" },
    ]);
    const hits = await knowledgeApi.weknoraSearch("缺陷");
    expect(hits[0].source).toBe("weknora");
    expect(hits[0].score).toBeGreaterThan(0);
  });
});

describe("knowledgeApi.weknoraSync", () => {
  it("空参数时按默认空串提交，不带项目", async () => {
    postMock.mockResolvedValue({ docs: 0, chunks: 0, knowledgeBases: 0 });
    await knowledgeApi.weknoraSync();
    expect(postMock).toHaveBeenCalledWith("/weknora/sync", { kbId: "", projectId: "" });
  });

  it("带项目时把文档归到该项目", async () => {
    postMock.mockResolvedValue({ docs: 2, chunks: 5, knowledgeBases: 1 });
    const result = await knowledgeApi.weknoraSync("", "ecommerce");
    expect(postMock).toHaveBeenCalledWith("/weknora/sync", { kbId: "", projectId: "ecommerce" });
    expect(result.docs).toBe(2);
    expect(result.chunks).toBe(5);
  });

  it("指定知识库时只同步那一个", async () => {
    postMock.mockResolvedValue({ docs: 1, chunks: 1, knowledgeBases: 1 });
    await knowledgeApi.weknoraSync("kb-0002-uuid", "payment");
    expect(postMock).toHaveBeenCalledWith("/weknora/sync", {
      kbId: "kb-0002-uuid",
      projectId: "payment",
    });
  });
});
