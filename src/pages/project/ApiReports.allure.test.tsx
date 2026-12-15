// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 24 项 · row33 Allure 报告：真实产物生成、CLI 缺失降级、打开站点、下载。
 * 断言页面按后端真实返回决定按钮形态，不假装成功。
 */

const reportsMock = vi.fn();
const buildMock = vi.fn();
const toastMock = vi.fn();
const htmlMock = vi.fn();
const downloadMock = vi.fn();

vi.mock("@/api", () => ({
  apiTestApi: {
    reports: (...a: unknown[]) => reportsMock(...a),
    buildAllure: (...a: unknown[]) => buildMock(...a),
    capabilities: async () => null,
    report: async (id: string) => (await reportsMock()).find((item: { id: string }) => item.id === id),
    allureHtml: (...args: unknown[]) => htmlMock(...args),
    downloadAllure: (...args: unknown[]) => downloadMock(...args),
    retriage: vi.fn(),
    aiAnalysis: vi.fn(),
  },
  defectsApi: { createDraft: vi.fn() },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

vi.mock("@/lib/download", () => ({ downloadText: vi.fn() }));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, _deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    useEffect(() => {
      let alive = true;
      loader().then((v) => { if (alive) setData(v); }).catch(() => undefined);
      return () => { alive = false; };
    }, []);
    return { data, setData, reload: () => undefined, loading: false };
  },
}));

import { ApiReports } from "./ApiReports";

const REPORT_NO_ALLURE = {
  id: "R-1", name: "夜间全量 #128", passed: 320, total: 320,
  duration: "4m12s", time: "02:00", result: "成功", failures: [],
};

const REPORT_WITH_ALLURE = {
  id: "R-2", name: "支付回调 #56", passed: 21, total: 24,
  duration: "58s", time: "08:00", result: "失败",
  failures: [{ case: "回调重复通知幂等", error: "期望 200，实际 500" }],
  allure: { ok: true, zipPath: "D:/x.zip", generatedAt: "2026-12-12 09:00" },
};

beforeEach(() => {
  cleanup();
  vi.clearAllMocks();
  htmlMock.mockResolvedValue({ text: async () => "<html>Allure</html>" });
  downloadMock.mockResolvedValue(undefined);
});

describe("row33 Allure 报告", () => {
  it("未生成 Allure 时显示「生成 Allure」按钮", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE]);
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    expect(screen.queryByText("Allure")).toBeNull();
  });

  it("已生成 Allure 时显示「Allure」按钮", async () => {
    reportsMock.mockResolvedValue([REPORT_WITH_ALLURE]);
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("Allure")).toBeTruthy());
    expect(screen.queryByText("生成 Allure")).toBeNull();
  });

  it("生成成功后提示用例数与大小，并打开站点", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE]);
    buildMock.mockResolvedValue({
      reportId: "R-1", written: 320, resultsDir: "/r", ok: true,
      cliMissing: false, reportDir: "/out", sizeBytes: 3_300_000, zipBytes: 1_200_000,
    });
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    fireEvent.click(screen.getByText("生成 Allure"));
    await waitFor(() => expect(buildMock).toHaveBeenCalledWith("R-1"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    const msg = String(toastMock.mock.calls[0][0]);
    expect(msg).toContain("320");
    expect(msg).toContain("MB");
    expect(htmlMock).toHaveBeenCalledWith("R-1");
    expect((await screen.findByTitle("Allure 报告内容")).getAttribute("srcdoc")).toContain("<html>Allure");
  });

  it("CLI 缺失时如实提示，不打开站点", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE]);
    buildMock.mockResolvedValue({
      reportId: "R-1", written: 320, resultsDir: "/r", ok: false,
      cliMissing: true, message: "未找到 allure 命令行。装法：下载 allure-commandline…",
    });
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    fireEvent.click(screen.getByText("生成 Allure"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("allure");
    expect(htmlMock).not.toHaveBeenCalled();
  });

  it("生成失败（非 CLI 缺失）时提示失败原因", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE]);
    buildMock.mockResolvedValue({
      reportId: "R-1", written: 0, resultsDir: "/r", ok: false,
      cliMissing: false, message: "allure generate 退出码 1",
    });
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    fireEvent.click(screen.getByText("生成 Allure"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("失败");
  });

  it("接口抛错时不崩，toast 报错", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE]);
    buildMock.mockRejectedValue(new Error("404 报告不存在"));
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    fireEvent.click(screen.getByText("生成 Allure"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("404");
  });

  it("点「Allure」按钮直接打开静态站点", async () => {
    reportsMock.mockResolvedValue([REPORT_WITH_ALLURE]);
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("Allure")).toBeTruthy());
    fireEvent.click(screen.getByText("Allure"));
    expect(htmlMock).toHaveBeenCalledWith("R-2");
    expect((await screen.findByTitle("Allure 报告内容")).getAttribute("sandbox")).toBe("allow-scripts allow-downloads");
  });

  it("多报告时按各自 allure 状态分别渲染按钮", async () => {
    reportsMock.mockResolvedValue([REPORT_NO_ALLURE, REPORT_WITH_ALLURE]);
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("生成 Allure")).toBeTruthy());
    expect(screen.getByText("Allure")).toBeTruthy();
  });

  it("详情抽屉已生成时提供打开与下载两个入口", async () => {
    reportsMock.mockResolvedValue([REPORT_WITH_ALLURE]);
    render(<ApiReports />);
    await waitFor(() => expect(screen.getByText("查看")).toBeTruthy());
    fireEvent.click(screen.getByText("查看"));
    await waitFor(() => expect(screen.getByText("打开 Allure")).toBeTruthy());
    expect(screen.getByText("下载 Allure")).toBeTruthy();
    fireEvent.click(screen.getByText("下载 Allure"));
    expect(downloadMock).toHaveBeenCalledWith("R-2");
  });
});
