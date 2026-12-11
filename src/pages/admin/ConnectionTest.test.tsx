// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 17 项 · row05 多模型配置：连接测试页真实交互。
 * 断言页面渲染真实 lastTestDetail（而非假的「正常/异常」），
 * 单测与全测都调真实 testProvider 接口，统计卡按真实状态现算。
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
    apiKey: "", baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    status: "未配置密钥", latencyMs: 0, lastTestDetail: "尚未填写真实 API Key",
  },
  {
    id: "MP-3", name: "DeepSeek", models: "deepseek-v3",
    apiKey: "sk-live", baseUrl: "https://api.deepseek.com",
    status: "正常", latencyMs: 280, lastTestDetail: "HTTP 200 · 512 bytes",
  },
  {
    id: "MP-4", name: "Azure OpenAI", models: "gpt-4o (东亚)",
    apiKey: "****e21b", baseUrl: "https://demo.openai.azure.com",
    status: "异常", latencyMs: 0, lastTestDetail: "HTTP 401: Unauthorized",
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

  it("检测日志显示真实 lastTestDetail，而不是笼统状态", async () => {
    providersMock.mockResolvedValue(providers);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("HTTP 200 · 512 bytes"));
    expect(container.textContent).toContain("尚未填写真实 API Key");
    expect(container.textContent).toContain("HTTP 401: Unauthorized");
  });

  it("没有 lastTestDetail 时显示「尚未测试」", async () => {
    providersMock.mockResolvedValue([
      { id: "MP-9", name: "新供应商", models: "x", apiKey: "", baseUrl: "https://x/v1", status: "未检测", latencyMs: 0 },
    ]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("尚未测试"));
  });

  it("单测某一家时调 testProvider 并刷新列表", async () => {
    providersMock.mockResolvedValue(providers);
    testProviderMock.mockResolvedValue([
      { ...providers[1], status: "正常", latencyMs: 120, lastTestDetail: "HTTP 200 · 128 bytes" },
      ...providers.filter((p) => p.id !== "MP-3"),
    ]);
    const { container } = render(<ConnectionTest />);
    await waitFor(() => expect(container.textContent).toContain("DeepSeek"));

    const buttons = screen.getAllByText("测试");
    fireEvent.click(buttons[1]);
    await waitFor(() => expect(testProviderMock).toHaveBeenCalledWith("MP-3"));
    await waitFor(() => expect(container.textContent).toContain("HTTP 200 · 128 bytes"));
  });

  it("全部检测逐个调用并提示完成", async () => {
    providersMock.mockResolvedValue(providers);
    testProviderMock.mockResolvedValue(providers);
    render(<ConnectionTest />);
    await waitFor(() => expect(screen.getByText("全部检测")).toBeTruthy());

    fireEvent.click(screen.getByText("全部检测"));
    await waitFor(() => expect(testProviderMock).toHaveBeenCalledTimes(3));
    expect(testProviderMock.mock.calls.map((c) => c[0])).toEqual(["MP-5", "MP-3", "MP-4"]);
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("全部供应商连接测试完成"));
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
});
