// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * row46 缺陷看板 · 禅道关联
 * 核心断言：概览统计真实渲染、点击跳转禅道、连不上时如实报错不伪造。
 */

const overviewMock = vi.fn();
const syncMock = vi.fn();
const toastMock = vi.fn();
const reloadMock = vi.fn();
const openMock = vi.fn();

vi.mock("@/api", () => ({
  defectsApi: {
    zentaoOverview: (...a: unknown[]) => overviewMock(...a),
    zentaoSync: (...a: unknown[]) => syncMock(...a),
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
        .then((v) => { if (alive) setData(v); })
        .catch(() => undefined);
      return () => { alive = false; };
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    return { data, setData, loading: false, error: null, reload: reloadMock };
  },
}));

const { ZentaoDefectBoard } = await import("@/pages/project/ZentaoDefects");

const connected = {
  connected: true,
  baseUrl: "http://zentao.test.internal",
  latencyMs: 42,
  product: "1",
  total: 4,
  openCount: 2,
  byStatus: [
    { name: "激活", count: 2 },
    { name: "已解决", count: 1 },
    { name: "已关闭", count: 1 },
  ],
  bySeverity: [
    { name: "P0", count: 2 },
    { name: "P1", count: 1 },
    { name: "P2", count: 1 },
  ],
  byAssignee: [
    { name: "李娜", count: 2 },
    { name: "陈晨", count: 2 },
  ],
  bugs: [
    {
      id: "101", title: "登录超时未提示", status: "active", statusLabel: "激活",
      severity: "P0", pri: 1, openedBy: "张伟", assignedTo: "李娜",
      openedDate: "2026-12-01 10:00:00",
      zentaoUrl: "http://zentao.test.internal/index.php?m=bug&f=view&bugID=101",
    },
    {
      id: "102", title: "订单金额四舍五入错误", status: "resolved", statusLabel: "已解决",
      severity: "P1", pri: 2, openedBy: "王磊", assignedTo: "陈晨",
      openedDate: "2026-12-02 11:00:00",
      zentaoUrl: "http://zentao.test.internal/index.php?m=bug&f=view&bugID=102",
    },
  ],
  error: "",
  browseUrl: "http://zentao.test.internal/index.php?m=bug&f=browse",
  instanceHealthy: true,
};

beforeEach(() => {
  overviewMock.mockReset();
  syncMock.mockReset();
  toastMock.mockReset();
  reloadMock.mockReset();
  openMock.mockReset();
  vi.stubGlobal("open", openMock);
  cleanup();
});

describe("禅道缺陷看板", () => {
  it("渲染连接状态、地址、延迟", async () => {
    overviewMock.mockResolvedValue(connected);
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("http://zentao.test.internal"));
    expect(container.textContent).toContain("42ms");
    expect(container.textContent).toContain("正常");
  });

  it("渲染总数与未关闭数", async () => {
    overviewMock.mockResolvedValue(connected);
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("缺陷总数"));
    expect(container.textContent).toContain("未关闭");
    expect(container.textContent).toContain("4");
    expect(container.textContent).toContain("2");
  });

  it("三维度分布都渲染", async () => {
    overviewMock.mockResolvedValue(connected);
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("按状态分布"));
    expect(container.textContent).toContain("按严重级别分布");
    expect(container.textContent).toContain("按指派人分布");
    expect(container.textContent).toContain("激活");
    expect(container.textContent).toContain("P0");
    expect(container.textContent).toContain("李娜");
  });

  it("缺陷列表渲染标题与状态", async () => {
    overviewMock.mockResolvedValue(connected);
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("登录超时未提示"));
    expect(container.textContent).toContain("订单金额四舍五入错误");
    expect(container.textContent).toContain("激活");
    expect(container.textContent).toContain("已解决");
  });

  it("点「在禅道查看」跳转到对应 bug 详情", async () => {
    overviewMock.mockResolvedValue(connected);
    render(<ZentaoDefectBoard />);
    await waitFor(() => expect(screen.getAllByText("在禅道查看").length).toBe(2));

    fireEvent.click(screen.getAllByText("在禅道查看")[0]);
    expect(openMock).toHaveBeenCalledWith(
      "http://zentao.test.internal/index.php?m=bug&f=view&bugID=101",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("点第二行跳转到第二条 bug", async () => {
    overviewMock.mockResolvedValue(connected);
    render(<ZentaoDefectBoard />);
    await waitFor(() => expect(screen.getAllByText("在禅道查看").length).toBe(2));

    fireEvent.click(screen.getAllByText("在禅道查看")[1]);
    expect(openMock).toHaveBeenCalledWith(
      "http://zentao.test.internal/index.php?m=bug&f=view&bugID=102",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("未连接时显示异常与错误原文", async () => {
    overviewMock.mockResolvedValue({
      ...connected, connected: false, total: 0, openCount: 0,
      byStatus: [], bySeverity: [], byAssignee: [], bugs: [],
      error: "HTTP 401: Unauthorized",
    });
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("HTTP 401: Unauthorized"));
    expect(container.textContent).toContain("异常");
  });

  it("未配置地址时提示 ZENTAO_BASE_URL", async () => {
    overviewMock.mockResolvedValue({
      ...connected, connected: false, baseUrl: "", total: 0, openCount: 0,
      byStatus: [], bySeverity: [], byAssignee: [], bugs: [],
      error: "未配置 ZENTAO_BASE_URL",
    });
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("未配置 ZENTAO_BASE_URL"));
  });

  it("未连接时同步按钮禁用", async () => {
    overviewMock.mockResolvedValue({ ...connected, connected: false, bugs: [] });
    render(<ZentaoDefectBoard />);
    const btn = await screen.findByText("同步缺陷概览到本平台");
    expect((btn as HTMLButtonElement).disabled).toBe(true);
  });

  it("同步成功提示条数并刷新", async () => {
    overviewMock.mockResolvedValue(connected);
    syncMock.mockResolvedValue({ synced: 4, product: "1", byStatus: [], bySeverity: [], error: "" });
    render(<ZentaoDefectBoard />);
    await waitFor(() => expect(screen.getByText("同步缺陷概览到本平台")).toBeTruthy());

    fireEvent.click(screen.getByText("同步缺陷概览到本平台"));
    await waitFor(() => expect(syncMock).toHaveBeenCalled());
    expect(toastMock).toHaveBeenCalledWith("同步完成：4 条缺陷概览");
    expect(reloadMock).toHaveBeenCalled();
  });

  it("同步失败时 toast 出真实错误", async () => {
    overviewMock.mockResolvedValue(connected);
    syncMock.mockResolvedValue({ synced: 0, product: "", byStatus: [], bySeverity: [], error: "HTTP 500" });
    render(<ZentaoDefectBoard />);
    await waitFor(() => expect(screen.getByText("同步缺陷概览到本平台")).toBeTruthy());

    fireEvent.click(screen.getByText("同步缺陷概览到本平台"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("同步失败：HTTP 500"));
  });

  it("页面明示只同步概览、不复制正文", async () => {
    overviewMock.mockResolvedValue(connected);
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("只同步概览统计"));
    expect(container.textContent).toContain("详情请在禅道中查看");
  });

  it("连不上时仍能一键打开禅道缺陷列表（兜底入口）", async () => {
    overviewMock.mockResolvedValue({
      ...connected, connected: false, instanceHealthy: false,
      total: 0, openCount: 0, byStatus: [], bySeverity: [], byAssignee: [], bugs: [],
      error: "禅道实例卡在升级流程",
    });
    render(<ZentaoDefectBoard />);
    await waitFor(() => expect(screen.getByText("在禅道中打开缺陷列表")).toBeTruthy());

    fireEvent.click(screen.getByText("在禅道中打开缺陷列表"));
    expect(openMock).toHaveBeenCalledWith(
      "http://zentao.test.internal/index.php?m=bug&f=browse",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("无缺陷时显示空态", async () => {
    overviewMock.mockResolvedValue({
      ...connected, total: 0, openCount: 0,
      byStatus: [], bySeverity: [], byAssignee: [], bugs: [],
    });
    const { container } = render(<ZentaoDefectBoard />);
    await waitFor(() => expect(container.textContent).toContain("禅道暂无缺陷"));
  });
});
