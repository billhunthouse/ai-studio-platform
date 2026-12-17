// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import type { AppRun, Device } from "@/api/app-types";
import { EngineSelect } from "./EngineSelect";
import { RootToggle } from "./RootToggle";
import { AppRunDetailDrawer } from "./AppRunDetailDrawer";
import { afterEach } from "vitest";

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: vi.fn(), projectId: "P-c7b7460a25" }),
}));

afterEach(cleanup);

const device: Device = {
  id: "D-NODE-0A430E11", name: "一加真机-3a227748", os: "Android 16", resolution: "1240×2772",
  status: "在线", occupancy: "空闲", engine: "auto", resolvedEngine: "Appium",
  engines: { Maestro: true, Appium: true }, engineReasons: {},
  rootAvailable: false, rootState: "no-root", rootReason: "su 不可用",
};

describe("执行参数控件", () => {
  it("EngineSelect：引擎不可用时选项置灰，自动项带上当前落点", () => {
    render(<EngineSelect value="auto" onChange={() => {}} device={{ ...device, engines: { Maestro: false, Appium: true } }} />);
    const select = screen.getByLabelText("执行引擎") as HTMLSelectElement;
    expect(select.value).toBe("auto");
    const opts = Array.from(select.options).map((o) => ({ value: o.value, label: o.text, disabled: o.disabled }));
    expect(opts.find((o) => o.value === "Maestro")?.disabled).toBe(true);
    expect(opts.find((o) => o.value === "Appium")?.disabled).toBe(false);
    expect(opts.find((o) => o.value === "auto")?.label).toContain("Appium");
  });

  it("RootToggle：设备无 root 时置灰并带原因", () => {
    const onChange = vi.fn();
    render(<RootToggle checked={false} onChange={onChange} available={false} reason="su 不可用" />);
    const box = screen.getByLabelText("Root 模式") as HTMLInputElement;
    expect(box.disabled).toBe(true);
    // 置灰原因挂在 label 的 title 上，悬停可见
    expect(box.closest("label")?.getAttribute("title")).toContain("su 不可用");
  });

  it("RootToggle：可用时可勾选", () => {
    const onChange = vi.fn();
    render(<RootToggle checked={false} onChange={onChange} available />);
    fireEvent.click(screen.getByLabelText("Root 模式"));
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("执行详情抽屉：Root 证据与视觉基线", () => {
  const run: AppRun = {
    id: "AR-TEST", flow: "首页冒烟", device: "一加", result: "成功", status: "已完成", time: "2026/12/17 10:00:00",
    duration: "12s", rootMode: true, operator: "张伟",
    evidence: {
      adapter: "Appium", videoUrl: "", videoNote: "设备未生成录屏文件",
      root: {
        requested: true, effective: true, uid: "uid=0(root)", context: "u:r:ksu:s0", tcpdump: true,
        preflight: [{ action: "关窗口动画", ok: true, rc: 0 }, { action: "禁用系统更新", ok: false, rc: 1 }],
        appData: "/api/v1/app/media/AR-TEST/root_app_data.txt",
      },
      network: { pcapUrl: "/api/v1/app/media/AR-TEST/network.pcap", note: "" },
    },
    steps: [
      { index: 1, name: "启动 App", type: "launch", status: "通过", duration: "2.0s", attempts: 2 },
      { index: 2, name: "断言标题", type: "assert", status: "通过", duration: "0.3s", attempts: 1,
        baseline: { baselineId: "BL-1", matched: true, diffPercent: 0.5, allowedPercent: 2, diffUrl: "/api/v1/app/media/AR-TEST/step_02_diff.png" } },
    ],
  };

  it("展示 Root 证据、预检逐项、抓包链接与录屏说明", () => {
    render(<AppRunDetailDrawer run={run} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    expect(screen.getByText("Root 模式证据")).toBeTruthy();
    expect(screen.getByText("预检 1/2 项成功")).toBeTruthy();
    expect(screen.getByText("网络抓包 pcap")).toBeTruthy();
    expect(screen.getByText("应用数据清单")).toBeTruthy();
    expect(screen.getByText("设备未生成录屏文件")).toBeTruthy();
    expect(screen.getByText("重试 2 次")).toBeTruthy();
    expect(screen.getByText(/视觉基线：差异 0.5%/)).toBeTruthy();
  });

  it("Root 未生效时如实展示原因", () => {
    const noRoot: AppRun = { ...run, rootMode: true, evidence: { ...run.evidence, root: { requested: true, effective: false, reason: "su 不可用" } } };
    render(<AppRunDetailDrawer run={noRoot} onClose={() => {}} onRerun={() => {}} onLive={() => {}} />);
    expect(screen.getByText(/已请求 Root 模式但未生效：su 不可用/)).toBeTruthy();
  });
});
