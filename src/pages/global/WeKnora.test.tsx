// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 17 项 · row06 AI 智能浏览器模式（WeKnora 结合）：页面真实交互。
 * 断言连接状态/知识库/延迟真实渲染，检索与同步把用户输入交给 API，错误如实回显。
 */

const statusMock = vi.fn();
const searchMock = vi.fn();
const syncMock = vi.fn();
const toastMock = vi.fn();
const reloadMock = vi.fn();

vi.mock("@/api", () => ({
  knowledgeApi: {
    weknoraStatus: (...a: unknown[]) => statusMock(...a),
    weknoraSearch: (...a: unknown[]) => searchMock(...a),
    weknoraSync: (...a: unknown[]) => syncMock(...a),
  },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, _deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    useEffect(() => {
      let alive = true;
      loader()
        .then((value) => { if (alive) setData(value); })
        .catch(() => undefined);
      return () => { alive = false; };
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    return { data, setData, loading: false, error: null, reload: reloadMock };
  },
}));

const { WeKnora } = await import("@/pages/global/WeKnora");

const connected = {
  connected: true,
  baseUrl: "http://weknora.test.internal",
  latencyMs: 375,
  knowledgeBases: [{ id: "c0393446-e25a-46c8-b744-bfd509c2a746", name: "TestHub 知识库", type: "document" }],
  error: "",
};

beforeEach(() => {
  statusMock.mockReset();
  searchMock.mockReset();
  syncMock.mockReset();
  toastMock.mockReset();
  reloadMock.mockReset();
  cleanup();
});

describe("WeKnora 页面 · 连接状态", () => {
  it("渲染服务地址、延迟、知识库名", async () => {
    statusMock.mockResolvedValue(connected);
    const { container } = render(<WeKnora />);
    await waitFor(() => expect(container.textContent).toContain("TestHub 知识库"));
    expect(container.textContent).toContain("http://weknora.test.internal");
    expect(container.textContent).toContain("375ms");
    expect(container.textContent).toContain("正常");
  });

  it("连接失败时显示错误原文，状态标签为异常", async () => {
    statusMock.mockResolvedValue({
      connected: false,
      baseUrl: "http://weknora.test.internal",
      latencyMs: 0,
      knowledgeBases: [],
      error: "HTTP 401: unauthorized",
    });
    const { container } = render(<WeKnora />);
    await waitFor(() => expect(container.textContent).toContain("HTTP 401: unauthorized"));
    expect(container.textContent).toContain("异常");
  });

  it("未连接时同步按钮禁用", async () => {
    statusMock.mockResolvedValue({
      connected: false, baseUrl: "", latencyMs: 0, knowledgeBases: [], error: "连不上",
    });
    render(<WeKnora />);
    const btn = await screen.findByText("同步知识库到本平台");
    expect((btn as HTMLButtonElement).disabled).toBe(true);
  });

  it("已连接时同步按钮可用", async () => {
    statusMock.mockResolvedValue(connected);
    render(<WeKnora />);
    const btn = await screen.findByText("同步知识库到本平台");
    expect((btn as HTMLButtonElement).disabled).toBe(false);
  });

  it("连接成功但无知识库时显示空态", async () => {
    statusMock.mockResolvedValue({ ...connected, knowledgeBases: [] });
    const { container } = render(<WeKnora />);
    await waitFor(() => expect(container.textContent).toContain("暂无知识库"));
  });
});

describe("WeKnora 页面 · 检索", () => {
  it("空输入时只提示，不发请求", async () => {
    statusMock.mockResolvedValue(connected);
    render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    fireEvent.click(screen.getByText("检索"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("请输入检索问题"));
    expect(searchMock).not.toHaveBeenCalled();
  });

  it("有输入时按 topK=5 发起检索并渲染命中", async () => {
    statusMock.mockResolvedValue(connected);
    searchMock.mockResolvedValue([
      { title: "缺陷规范.md", content: "致命、严重、一般、轻微四级", score: 0.87, source: "weknora" },
    ]);
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    const input = container.querySelector(
      'input[placeholder="输入问题，例如：缺陷严重级别有哪些？"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "缺陷严重级别" } });
    fireEvent.click(screen.getByText("检索"));

    await waitFor(() => expect(searchMock).toHaveBeenCalledWith("缺陷严重级别", 5));
    await waitFor(() => expect(container.textContent).toContain("缺陷规范.md"));
    expect(container.textContent).toContain("致命、严重、一般、轻微四级");
    expect(container.textContent).toContain("score: 0.87");
  });

  it("回车也能触发检索", async () => {
    statusMock.mockResolvedValue(connected);
    searchMock.mockResolvedValue([]);
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    const input = container.querySelector(
      'input[placeholder="输入问题，例如：缺陷严重级别有哪些？"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "压测节点" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(searchMock).toHaveBeenCalledWith("压测节点", 5));
  });

  it("改 topK 后检索带上新值", async () => {
    statusMock.mockResolvedValue(connected);
    searchMock.mockResolvedValue([]);
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    const select = container.querySelector("select") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "10" } });

    const input = container.querySelector(
      'input[placeholder="输入问题，例如：缺陷严重级别有哪些？"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "性能" } });
    fireEvent.click(screen.getByText("检索"));

    await waitFor(() => expect(searchMock).toHaveBeenCalledWith("性能", 10));
  });

  it("检索失败时 toast 出错误", async () => {
    statusMock.mockResolvedValue(connected);
    searchMock.mockRejectedValue(new Error("HTTP 500"));
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    const input = container.querySelector(
      'input[placeholder="输入问题，例如：缺陷严重级别有哪些？"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "x" } });
    fireEvent.click(screen.getByText("检索"));

    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("检索失败：HTTP 500"));
  });

  it("无命中时显示引导空态", async () => {
    statusMock.mockResolvedValue(connected);
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");
    expect(container.textContent).toContain("输入问题开始检索 WeKnora 知识库");
  });

  it("本地回退命中的 source 也如实渲染", async () => {
    statusMock.mockResolvedValue(connected);
    searchMock.mockResolvedValue([
      { title: "[KB] 性能规范.md", content: "压测节点至少 2 台", score: 12, source: "weknora-cached" },
    ]);
    const { container } = render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    const input = container.querySelector(
      'input[placeholder="输入问题，例如：缺陷严重级别有哪些？"]',
    ) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "压测节点" } });
    fireEvent.click(screen.getByText("检索"));

    await waitFor(() => expect(container.textContent).toContain("weknora-cached"));
  });
});

describe("WeKnora 页面 · 同步", () => {
  it("同步把当前项目传下去并提示文档/切片数", async () => {
    statusMock.mockResolvedValue(connected);
    syncMock.mockResolvedValue({ docs: 2, chunks: 5, knowledgeBases: 1 });
    render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    fireEvent.click(screen.getByText("同步知识库到本平台"));
    await waitFor(() => expect(syncMock).toHaveBeenCalledWith("", "ecommerce"));
    expect(toastMock).toHaveBeenCalledWith("同步完成：2 篇文档 / 5 个切片");
  });

  it("同步失败时 toast 出错误", async () => {
    statusMock.mockResolvedValue(connected);
    syncMock.mockRejectedValue(new Error("知识库为空"));
    render(<WeKnora />);
    await screen.findByText("TestHub 知识库");

    fireEvent.click(screen.getByText("同步知识库到本平台"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("同步失败：知识库为空"));
  });
});
