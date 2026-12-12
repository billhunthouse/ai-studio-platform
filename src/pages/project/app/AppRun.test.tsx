// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import type { AppRun } from "@/api/app-types";
import { AppRunDetailDrawer } from "./AppRunDetailDrawer";
import { AppRunHistory } from "./AppRunHistory";
import { runStats, runsOfCase, parseSeconds, formatSeconds, displayDuration } from "./runUtils";

/**
 * App 自动化执行记录：真机 Maestro 结果的展示契约。
 *
 * 关键回归点（2026-12-12 真机联调暴露）：
 * 1. 平台只认 evidence.screenshots: string[]，单值字段会让「证据」列永远是「—」
 * 2. 「通过率」列读 run.passRate 字符串，不是 steps 现算
 * 3. 截图与步骤的对应必须优先用 step.screenshotUrl 精确匹配；
 *    逐步截图（6 张截图对 15 个步骤）时旧的「第 N 张 = 第 N 步」会全部错位
 * 4. duration 可能缺失，统计要跳过而不是崩
 */

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: vi.fn(), projectId: "ecommerce" }),
}));

const realRun: AppRun = {
  id: "AR-LEARNVOCAB-004",
  flow: "LearnVocab 冒烟（逐步留证 · 6 步截图）",
  device: "一加 PJA110 · 3a227748",
  deviceId: "D-NODE-0A430E11",
  result: "成功",
  status: "已完成",
  time: "2026-12-12 14:10:43",
  duration: "10.7s",
  kind: "单条",
  caseCount: 1,
  operator: "张伟",
  passRate: "100%",
  steps: [
    { index: 1, name: "注入执行变量（文件名/设备/分片）", type: "defineVariables", status: "通过", duration: "0.00s" },
    { index: 2, name: "应用配置 appId=com.dejavocab.app", type: "applyConfiguration", status: "通过", duration: "0.00s" },
    { index: 3, name: "启动 App com.dejavocab.app", type: "launchApp", status: "通过", duration: "5.59s" },
    { index: 4, name: "断言可见：Podcast", type: "assertVisible", status: "通过", duration: "0.98s" },
    {
      index: 5, name: "截图留痕 step-01-home", type: "takeScreenshot", status: "通过", duration: "0.22s",
      screenshotUrl: "/api/v1/app/media/AR-LEARNVOCAB-004/step-01-home.png?k=aaa",
    },
    { index: 6, name: "断言可见：Podcast", type: "assertVisible", status: "通过", duration: "0.43s" },
    {
      index: 7, name: "截图留痕 step-02-podcast", type: "takeScreenshot", status: "通过", duration: "0.21s",
      screenshotUrl: "/api/v1/app/media/AR-LEARNVOCAB-004/step-02-podcast.png?k=bbb",
    },
  ],
  evidence: {
    adapter: "Maestro",
    screenshots: [
      "/api/v1/app/media/AR-LEARNVOCAB-004/step-01-home.png?k=aaa",
      "/api/v1/app/media/AR-LEARNVOCAB-004/step-02-podcast.png?k=bbb",
    ],
    hierarchy: ["/api/v1/app/media/AR-LEARNVOCAB-004/_lv_hier.txt?k=ccc"],
    deviceLog: "/api/v1/app/media/AR-LEARNVOCAB-004/device-logcat.txt?k=ddd",
    note: "Maestro 本地节点真实执行；截图与层级由 adb / maestro hierarchy 采集",
  },
};

beforeEach(() => {
  cleanup();
});

afterEach(() => {
  cleanup();
});

describe("runUtils · 真机执行统计", () => {
  it("通过率按成功条数现算，忽略缺失耗时的记录", () => {
    const stats = runStats([realRun, { ...realRun, id: "AR-2", result: "失败", duration: null }]);
    expect(stats.total).toBe(2);
    expect(stats.passed).toBe(1);
    expect(stats.failed).toBe(1);
    expect(stats.passRate).toBe("50%");
    // 只有 1 条有耗时，平均值等于它本身
    expect(stats.avg).toBe("11s");
    expect(stats.timedCount).toBe(1);
  });

  it("parseSeconds 支持 m s 混排与小数耗时，非法值返回 null", () => {
    expect(parseSeconds("1m12s")).toBe(72);
    expect(parseSeconds("8s")).toBe(8);
    // 真机 Maestro 常见小数耗时，必须按 10.7 秒解析而不是 7 秒
    expect(parseSeconds("10.7s")).toBe(11);
    expect(parseSeconds("8.5s")).toBe(9);
    expect(parseSeconds("1m0.4s")).toBe(60);
    expect(parseSeconds("")).toBeNull();
    expect(parseSeconds(null)).toBeNull();
    expect(parseSeconds(undefined)).toBeNull();
  });

  it("formatSeconds 60 秒以上转 m s", () => {
    expect(formatSeconds(59)).toBe("59s");
    expect(formatSeconds(60)).toBe("1m0s");
    expect(formatSeconds(125)).toBe("2m5s");
  });

  it("displayDuration 空值展示 —", () => {
    expect(displayDuration("10.7s")).toBe("10.7s");
    expect(displayDuration(null)).toBe("—");
    expect(displayDuration("  ")).toBe("—");
  });

  it("runsOfCase 无 caseId 时按流程名回退匹配", () => {
    const cases = [{ id: "CASE-1", title: realRun.flow }] as never;
    expect(runsOfCase([realRun], cases[0])).toHaveLength(1);
    expect(runsOfCase([realRun], { id: "CASE-2", title: "别的流程" } as never)).toHaveLength(0);
  });
});

describe("AppRunDetailDrawer · 步骤与截图对齐", () => {
  it("逐步截图时按 screenshotUrl 精确匹配步骤号，不按第 N 张 = 第 N 步", () => {
    render(<AppRunDetailDrawer run={realRun} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    // 第一张截图属于第 5 步（截图留痕 step-01-home），而不是第 1 步
    expect(screen.getByAltText("步骤 5")).toBeTruthy();
    expect(screen.getByText(/步骤 5 · 截图留痕 step-01-home/)).toBeTruthy();
    // 第二张属于第 7 步
    expect(screen.getByAltText("步骤 7")).toBeTruthy();
    expect(screen.getByText(/步骤 7 · 截图留痕 step-02-podcast/)).toBeTruthy();
    // 步骤 1 是变量注入，不该被任何截图认领
    expect(screen.queryByAltText("步骤 1")).toBeNull();
  });

  it("展示真机关键字段：设备 / 通过率 / 执行人 / 适配器 / 耗时 / 步骤数", () => {
    render(<AppRunDetailDrawer run={realRun} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("一加 PJA110 · 3a227748");
    expect(text).toContain("100%");
    expect(text).toContain("张伟");
    expect(text).toContain("Maestro");
    expect(text).toContain("10.7s");
    // 步骤数取自真实 steps 长度
    expect(text).toContain(`${realRun.steps!.length} 步`);
  });

  it("截图数量与 evidence.screenshots 长度一致", () => {
    render(<AppRunDetailDrawer run={realRun} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    expect(screen.getByText(/步骤截图（2 张）/)).toBeTruthy();
    expect(document.querySelectorAll("img")).toHaveLength(2);
  });

  it("无截图的执行展示空态文案而不是破图", () => {
    const bare: AppRun = { ...realRun, evidence: { adapter: "Maestro" } };
    render(<AppRunDetailDrawer run={bare} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    expect(screen.getByText("本次执行没有留存步骤截图")).toBeTruthy();
    expect(document.querySelectorAll("img")).toHaveLength(0);
  });
});

describe("AppRunHistory · 列表列取值", () => {
  const baseProps = {
    loading: false,
    error: null,
    reload: () => {},
    focusCase: null,
    onClearFocus: () => {},
    onOpenRun: () => {},
    onRerun: () => {},
    onLive: () => {},
  };

  it("证据列按 screenshots 长度展示张数", () => {
    render(<AppRunHistory runs={[realRun]} {...baseProps} />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("2 张");
  });

  it("通过率列直接读 run.passRate", () => {
    render(<AppRunHistory runs={[realRun]} {...baseProps} />);
    expect(document.body.textContent ?? "").toContain("100%");
  });

  it("统计卡按记录集合现算", () => {
    const failed: AppRun = { ...realRun, id: "AR-9", result: "失败", passRate: "80%", duration: "2m4s" };
    render(<AppRunHistory runs={[realRun, failed]} {...baseProps} />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("单条 2");
    expect(text).toContain("成功 1 次");
  });

  it("无证据时证据列展示 —，不显示截图张数", () => {
    const noEv: AppRun = { ...realRun, evidence: undefined, passRate: undefined, operator: undefined };
    render(<AppRunHistory runs={[noEv]} {...baseProps} />);
    const text = document.body.textContent ?? "";
    // 表头「证据」仍在，但行内不该出现「N 张」
    expect(text).toContain("证据");
    expect(/\d+\s*张/.test(text)).toBe(false);
  });
});

describe("AppRunHistory · 触发回归按钮", () => {
  const baseProps = {
    loading: false,
    error: null,
    reload: () => {},
    focusCase: null,
    onClearFocus: () => {},
    onOpenRun: () => {},
    onRerun: () => {},
    onLive: () => {},
  };

  it("未选设备时按钮禁用，并给出原因", () => {
    render(<AppRunHistory runs={[realRun]} {...baseProps} regressionHint="请先在上方选择在线空闲设备" />);
    const btn = screen.getByRole("button", { name: "触发回归" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    expect(btn.title).toContain("请先在上方选择在线空闲设备");
  });

  it("选中设备后按钮可用，点击调用真实回归回调", () => {
    const onRegression = vi.fn();
    render(<AppRunHistory runs={[realRun]} {...baseProps} onRegression={onRegression} regressionHint="把记录重新提交到 D-NODE-0A430E11 执行" />);
    const btn = screen.getByRole("button", { name: "触发回归" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(false);
    expect(btn.title).toContain("D-NODE-0A430E11");
    btn.click();
    expect(onRegression).toHaveBeenCalledTimes(1);
  });

  it("回调缺省时点击只提示，不发请求", () => {
    render(<AppRunHistory runs={[realRun]} {...baseProps} />);
    const btn = screen.getByRole("button", { name: "触发回归" }) as HTMLButtonElement;
    btn.click();
    // 未接回归时按钮禁用，onClick 不会触发业务请求
    expect(btn.disabled).toBe(true);
  });
});
