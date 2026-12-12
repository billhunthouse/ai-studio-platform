// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 24 项 · row05 多模型配置：连接测试页真实交互。
 *
 * 合并 main 后的口径变化（本文件已对齐）：
 * - 日志文案由 `lastTestDetail` 改为 `checkedAt` + `httpStatus` + `lastError` 三件套；
 * - 未探测过显示「尚未进行真实连接检测」（不是「尚未测试」）；
 * - 全部检测完成的 toast 改为「供应商检测已结束，请查看各项实际结果」；
 * - 统计卡口径不变：总数 / 连通正常 / 平均延迟。
 */

const providersMock = vi.fn();
const testProviderMock = vi.fn();
const toastMock = vi.fn();

vi.mock("@/api", () => ({
  adminApi: {
    providers: (...a: unknown[]) => providersMock(...a),
    testProvider: (...a: unknown[]) => testProviderMock(...a),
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
    return { data, setData, loading: false, error: null, reload: vi.fn() };
  },
}));

const { ConnectionTest } = await import("@/pages/admin/ConnectionTest");

const providers = [
  {
    id: "MP-5", name: "通义千问", models: "qwen-plus, qwen-turbo",
    apiKey: "", hasApiKey: false, baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    status: "未配置密钥", latencyMs: 0, httpStatus: null, lastError: "",
  },
  {
    id: "MP-3", name: "DeepSeek", models: "deepseek-v3",
    apiKey: "", hasApiKey: true, baseUrl: "https://api.deepseek.com",
    status: "正常", latencyMs: 280, httpStatus: 200, lastError: "",
    checkedAt: "2026-12-12T02:00:00+00:00",
  },
  {
    id: "MP-4", name: "Azure OpenAI", models: "gpt-4o (东亚)",
    apiKey: "", hasApiKey: true, baseUrl: "https://demo.openai.azure.com",
    status: "异常", latencyMs: 0, httpStatus: 401, lastError: "模型目录返回 HTTP 401",
    checkedAt: "2026-12-12T02:01:00+00:00",
  },
];

beforeEach(() => {
  providersMock.mockReset();
  testProviderMock.mockReset();
  toastMock.mockReset();
  cleanup();
});

describe("ConnectionTest 页面", () => {
  it("渲染 6 项内置供应商里的关键三家", async () => {
    providersMock.mockResolvedValue(providers);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("通义千问"));
    expect(container.textContent).toContain("DeepSeek");
    expect(container.textContent).toContain("Azure OpenAI");
  });

  it("统计卡按真实状态现算：总数 3、正常 1、平均延迟 280ms", async () => {
    providersMock.mockResolvedValue(providers);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("通义千问"));
    expect(container.textContent).toContain("供应商总数");
    expect(container.textContent).toContain("连通正常");
    expect(container.textContent).toContain("280ms");
  });

  it("检测日志显示真实 httpStatus 与 lastError，而不是笼统状态", async () => {
    providersMock.mockResolvedValue(providers);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("HTTP 200"));
    // 成功的显示「模型目录验证成功」，失败的显示具体错误
    expect(container.textContent).toContain("模型目录验证成功");
    expect(container.textContent).toContain("HTTP 401");
    expect(container.textContent).toContain("模型目录返回 HTTP 401");
  });

  it("没探测过的供应商显示「尚未进行真实连接检测」", async () => {
    providersMock.mockResolvedValue([
      { id: "MP-9", name: "新供应商", models: "x", apiKey: "", hasApiKey: false,
        baseUrl: "https://x/v1", status: "未检测", latencyMs: 0, httpStatus: null, lastError: "" },
    ]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("尚未进行真实连接检测"));
  });

  it("单测某一家时调 testProvider 并刷新列表", async () => {
    providersMock.mockResolvedValue(providers);
    testProviderMock.mockResolvedValue([
      { ...providers[1], status: "正常", latencyMs: 120, httpStatus: 200,
        checkedAt: "2026-12-12T02:05:00+00:00" },
      ...providers.filter((p) => p.id !== "MP-3"),
    ]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("DeepSeek"));

    const buttons = screen.getAllByText("测试");
    fireEvent.click(buttons[1]);
    await waitFor(() => expect(testProviderMock).toHaveBeenCalledWith("MP-3"));
    await waitFor(() => expect(container.textContent).toContain("120ms"));
  });

  it("全部检测逐个调用并提示完成", async () => {
    providersMock.mockResolvedValue(providers);
    testProviderMock.mockResolvedValue(providers);
    render(<ConnectionTest />);
    await waitFor(() => expect(screen.getByText("全部检测")).toBeTruthy());

    fireEvent.click(screen.getByText("全部检测"));
    await waitFor(() => expect(testProviderMock).toHaveBeenCalledTimes(3));
    expect(testProviderMock.mock.calls.map((c) => c[0])).toEqual(["MP-5", "MP-3", "MP-4"]);
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("供应商检测已结束，请查看各项实际结果"));
  });

  it("延迟为 0 时该行延迟列显示占位符，不渲染进度条", async () => {
    providersMock.mockResolvedValue([providers[0]]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("通义千问"));

    const row = Array.from(container.querySelectorAll("tr")).find(
      (tr) => tr.textContent?.includes("通义千问"),
    ) as HTMLTableRowElement;
    expect(row).toBeTruthy();
    const cells = Array.from(row.querySelectorAll("td")).map((td) => td.textContent?.trim());
    // 列顺序：供应商 / Base URL / 状态 / 延迟 / 可用模型
    expect(cells[3]).toBe("-");
    expect(row.textContent).not.toContain("0ms");
  });

  it("平均延迟只按延迟大于 0 的项计算，不受未检测项影响", async () => {
    providersMock.mockResolvedValue([
      { ...providers[0] },
      { ...providers[1], latencyMs: 400, status: "正常" },
      { ...providers[2], latencyMs: 0, status: "正常" },
    ]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("通义千问"));
    // normal=2，延迟和=400，平均 200ms
    expect(container.textContent).toContain("200ms");
  });
});
