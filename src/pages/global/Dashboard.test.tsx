// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, waitFor, cleanup, fireEvent } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 17 项 · row32 数据看板：工作台页面真实渲染。
 * 断言页面消费后端现算的 stats，不再出现 486 / 92.4% / 12.8M，
 * 且统计口径提示与真实实现同步（HANDOFF 坑 17）。
 */

const dashboardMock = vi.fn();
const usageMock = vi.fn();
const navigateMock = vi.fn();

vi.mock("@/api", () => ({
  dashboardApi: { get: (...a: unknown[]) => dashboardMock(...a) },
  usageApi: { summary: (...a: unknown[]) => usageMock(...a) },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ projectId: "ecommerce" }),
}));

vi.mock("react-router-dom", () => ({
  useNavigate: () => navigateMock,
}));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, _deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    const [loading, setLoading] = useState(true);
    useEffect(() => {
      let alive = true;
      loader()
        .then((value) => { if (alive) { setData(value); setLoading(false); } })
        .catch(() => { if (alive) setLoading(false); });
      return () => { alive = false; };
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);
    return { data, setData, loading, error: null, reload: vi.fn() };
  },
}));

vi.mock("@/components/business", () => ({
  ProjectCreateModal: () => null,
  OnboardingChecklist: () => null,
}));

const { Dashboard } = await import("@/pages/global/Dashboard");

const realData = {
  stats: [
    { label: "我的项目", value: 3 },
    { label: "本周生成用例", value: 6 },
    { label: "测试通过率", value: "100.0%" },
    { label: "本月 Token 消耗", value: "-" },
  ],
  tokenTrend: [1.2, 1.8, 1.5],
  alerts: [{ level: "警告", text: "设备池 2 台设备离线" }],
  todos: ["评审：登录模块 12 条用例"],
  activities: [{ user: "李娜", action: "生成了原型图 · 会员中心", time: "10 分钟前" }],
  projects: [{ id: "ecommerce", name: "电商中台", caseCount: 6 }],
  passRate: 100,
  caseCount: 6,
};

beforeEach(() => {
  dashboardMock.mockReset();
  usageMock.mockReset();
  navigateMock.mockReset();
  cleanup();
});

describe("Dashboard 工作台", () => {
  it("渲染后端现算的四个统计指标", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("本周生成用例"));
    expect(container.textContent).toContain("我的项目");
    expect(container.textContent).toContain("测试通过率");
    expect(container.textContent).toContain("100.0%");
  });

  it("不再出现种子假数 486 / 92.4% / 12.8M", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("测试通过率"));
    expect(container.textContent).not.toContain("486");
    expect(container.textContent).not.toContain("92.4%");
    expect(container.textContent).not.toContain("12.8M");
  });

  it("统计口径提示与真实实现同步，不写「种子基线」", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("测试通过率"));
    const html = container.innerHTML;
    expect(html).toContain("通过用例 ÷ 实际执行用例");
    expect(html).not.toContain("种子基线");
  });

  it("无 AI 调用时 Token 区显示空态而非假趋势", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("暂无调用记录"));
  });

  it("有真实调用时显示累计 Token 与调用次数", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({
      calls: 12,
      totalTokens: 3_500_000,
      trend: [{ date: "2026-12-10", tokens: 1_500_000 }],
    });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("3.50M"));
    expect(container.textContent).toContain("12 次调用");
  });

  it("项目列表用真实项目名与用例数", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("电商中台"));
    expect(container.textContent).toContain("6 条用例");
  });

  it("告警与待办来自后端真实数据", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("设备池 2 台设备离线"));
    expect(container.textContent).toContain("评审：登录模块 12 条用例");
    expect(container.textContent).toContain("1 条");
    expect(container.textContent).toContain("1 项");
  });

  it("无告警时显示空态", async () => {
    dashboardMock.mockResolvedValue({ ...realData, alerts: [], todos: [], projects: [] });
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("暂无告警"));
    expect(container.textContent).toContain("今天没有待办");
  });

  it("点新建需求跳转到当前项目的需求页", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("+ 新建需求"));

    const btn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent?.includes("+ 新建需求"),
    ) as HTMLButtonElement;
    fireEvent.click(btn);
    expect(navigateMock).toHaveBeenCalledWith("/project/ecommerce/requirements");
  });

  it("统计卡 hint 不含编造的环比数字", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("测试通过率"));

    // 假环比：较上周 +18% / 较上月 -24% 都是种子数据里的演示值，必须清掉
    const html = container.innerHTML;
    expect(html).not.toContain("较上周");
    expect(html).not.toContain("较上月");
    expect(html).not.toContain("+18%");
    expect(html).not.toContain("-24%");
  });

  it("Token 消耗指标无记录时显示占位符而不是编造数字", async () => {
    dashboardMock.mockResolvedValue(realData);
    usageMock.mockResolvedValue({ calls: 0, totalTokens: 0, trend: [] });
    const { container } = render(<Dashboard />);
    await waitFor(() => expect(container.textContent).toContain("本月 Token 消耗"));

    // Stat 组件根节点是 <section>，label 与口径提示同处一个 div
    const card = Array.from(container.querySelectorAll("section")).find(
      (el) => el.textContent?.includes("本月 Token 消耗"),
    );
    expect(card).toBeTruthy();
    const value = card?.querySelector("span.tabular-nums")?.textContent?.trim();
    expect(value).toBe("-");
  });
});
