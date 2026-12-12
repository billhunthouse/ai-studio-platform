// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 24 项 · row39 消息模板：真实 CRUD + 变量渲染 + 预览。
 * 断言页面消费真实接口返回（模板 id / 事件 / 渠道 / 变量），
 * 不写死任何模板文案，预览走服务端渲染。
 */

const templatesMock = vi.fn();
const createMock = vi.fn();
const updateMock = vi.fn();
const deleteMock = vi.fn();
const previewMock = vi.fn();
const previewDraftMock = vi.fn();
const resetMock = vi.fn();
const toastMock = vi.fn();

vi.mock("@/api", () => ({
  adminApi: {
    templates: (...a: unknown[]) => templatesMock(...a),
    createTemplate: (...a: unknown[]) => createMock(...a),
    updateTemplate: (...a: unknown[]) => updateMock(...a),
    deleteTemplate: (...a: unknown[]) => deleteMock(...a),
    previewTemplate: (...a: unknown[]) => previewMock(...a),
    previewDraft: (...a: unknown[]) => previewDraftMock(...a),
    resetTemplates: (...a: unknown[]) => resetMock(...a),
  },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

vi.mock("@/lib/confirm", () => ({
  confirmDelete: () => true,
}));

vi.mock("@/hooks/useAsync", () => ({
  useAsync: <T,>(loader: () => Promise<T>, _deps: unknown[], initial: T) => {
    const [data, setData] = useState<T>(initial);
    const [tick, setTick] = useState(0);
    useEffect(() => {
      let alive = true;
      loader()
        .then((value) => { if (alive) setData(value); })
        .catch(() => undefined);
      return () => { alive = false; };
    }, [tick]);
    return { data, setData, reload: () => setTick((n) => n + 1), loading: false };
  },
}));

import { MessageTemplates } from "./MessageTemplates";

const META = {
  templates: [
    {
      id: "TPL-TASK-FAILED", event: "任务失败", channelType: "*",
      titleTpl: "$event · $title", bodyTpl: "项目：$project", enabled: true, builtin: true,
    },
    {
      id: "TPL-WECOM-MARKDOWN", event: "任务失败", channelType: "企业微信",
      titleTpl: "**$event** · $title", bodyTpl: "> 项目：$project", enabled: true, builtin: true,
    },
    {
      id: "TPL-CUSTOM-01", event: "日报", channelType: "邮件",
      titleTpl: "日报 · $title", bodyTpl: "正文 $detail", enabled: false, builtin: false,
    },
  ],
  meta: {
    events: ["任务完成", "任务失败", "缺陷新增", "日报", "Token 告警", "评审邀请"],
    channelTypes: ["飞书 Webhook", "企业微信", "邮件", "自定义 Webhook"],
    vars: ["event", "title", "project", "detail", "time", "taskId", "status", "url"],
  },
};

beforeEach(() => {
  cleanup();
  vi.clearAllMocks();
  templatesMock.mockResolvedValue(META);
  createMock.mockResolvedValue({ id: "TPL-NEW" });
  updateMock.mockResolvedValue({ id: "TPL-CUSTOM-01" });
  deleteMock.mockResolvedValue({});
  resetMock.mockResolvedValue({ restored: [] });
});

describe("row39 消息模板", () => {
  it("渲染真实模板列表（id / 事件 / 渠道 / 标题）", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    expect(screen.getByText("TPL-WECOM-MARKDOWN")).toBeTruthy();
    expect(screen.getByText("TPL-CUSTOM-01")).toBeTruthy();
    // 「任务失败」同时出现在两条模板行里，用 getAllByText
    expect(screen.getAllByText("任务失败").length).toBe(2);
    expect(screen.getByText("企业微信")).toBeTruthy();
  });

  it("通配渠道显示为「全部渠道」而不是裸星号", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    expect(screen.getAllByText("全部渠道").length).toBeGreaterThan(0);
  });

  it("展示后端下发的可用变量清单", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText(/可用变量/)).toBeTruthy());
    const hint = screen.getByText(/可用变量/).textContent ?? "";
    for (const v of ["$event", "$title", "$project", "$detail", "$time"]) {
      expect(hint).toContain(v);
    }
  });

  it("内置模板标记为内置，自定义模板标记为自定义", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    expect(screen.getAllByText("内置").length).toBe(2);
    expect(screen.getByText("自定义")).toBeTruthy();
  });

  it("停用状态的模板显示「停用」标签", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-CUSTOM-01")).toBeTruthy());
    expect(screen.getAllByText("停用").length).toBeGreaterThan(0);
  });

  it("搜索按模板 id 过滤", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    const input = screen.getByPlaceholderText(/搜索模板/);
    fireEvent.change(input, { target: { value: "WECOM" } });
    await waitFor(() => expect(screen.queryByText("TPL-TASK-FAILED")).toBeNull());
    expect(screen.getByText("TPL-WECOM-MARKDOWN")).toBeTruthy();
  });

  it("新建模板提交到真实接口并带上事件与渠道", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getByText("+ 新建模板"));
    await waitFor(() => expect(screen.getByText("新建消息模板")).toBeTruthy());

    fireEvent.change(screen.getByLabelText("标题模板"), { target: { value: "自定义标题 $title" } });
    fireEvent.change(screen.getByLabelText("正文模板"), { target: { value: "自定义正文 $project" } });
    fireEvent.click(screen.getByText("保存"));

    await waitFor(() => expect(createMock).toHaveBeenCalledTimes(1));
    const payload = createMock.mock.calls[0][0];
    expect(payload.titleTpl).toBe("自定义标题 $title");
    expect(payload.bodyTpl).toBe("自定义正文 $project");
    expect(payload).toHaveProperty("event");
    expect(payload).toHaveProperty("channelType");
  });

  it("标题与正文都为空时拦截，不调接口", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getByText("+ 新建模板"));
    await waitFor(() => expect(screen.getByText("新建消息模板")).toBeTruthy());
    fireEvent.click(screen.getByText("保存"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("不能同时为空");
    expect(createMock).not.toHaveBeenCalled();
  });

  it("编辑已保存模板走 PUT 并带上模板 id", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-CUSTOM-01")).toBeTruthy());
    const editBtns = screen.getAllByText("编辑");
    fireEvent.click(editBtns[editBtns.length - 1]);
    await waitFor(() => expect(screen.getByText(/编辑模板 · TPL-CUSTOM-01/)).toBeTruthy());
    fireEvent.click(screen.getByText("保存"));
    await waitFor(() => expect(updateMock).toHaveBeenCalledTimes(1));
    expect(updateMock.mock.calls[0][0]).toBe("TPL-CUSTOM-01");
  });

  it("内置模板的删除按钮被禁用", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    const delBtns = screen.getAllByText("删除") as HTMLButtonElement[];
    const disabled = delBtns.filter((b) => b.disabled);
    expect(disabled.length).toBe(2);
    expect(deleteMock).not.toHaveBeenCalled();
  });

  it("预览已保存模板调用服务端渲染接口", async () => {
    previewMock.mockResolvedValue({ title: "渲染后标题", body: "渲染后正文" });
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getAllByText("编辑")[0]);
    await waitFor(() => expect(screen.getByText(/编辑模板/)).toBeTruthy());
    fireEvent.click(screen.getByText("预览渲染"));
    await waitFor(() => expect(previewMock).toHaveBeenCalledTimes(1));
    expect(previewMock.mock.calls[0][0]).toBe("TPL-TASK-FAILED");
    await waitFor(() => expect(screen.getByText("渲染后标题")).toBeTruthy());
    expect(screen.getByText("渲染后正文")).toBeTruthy();
  });

  it("预览编辑中的模板走即时渲染接口，不落库", async () => {
    previewDraftMock.mockResolvedValue({ title: "即时标题", body: "即时正文" });
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getByText("+ 新建模板"));
    await waitFor(() => expect(screen.getByText("新建消息模板")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("标题模板"), { target: { value: "草稿 $title" } });
    fireEvent.click(screen.getByText("预览渲染"));
    await waitFor(() => expect(previewDraftMock).toHaveBeenCalledTimes(1));
    expect(createMock).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText("即时标题")).toBeTruthy());
  });

  it("停用/启用切换走更新接口且翻转 enabled", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-CUSTOM-01")).toBeTruthy());
    const enableBtns = screen.getAllByText("启用");
    fireEvent.click(enableBtns[enableBtns.length - 1]);
    await waitFor(() => expect(updateMock).toHaveBeenCalledTimes(1));
    expect(updateMock.mock.calls[0][1].enabled).toBe(true);
  });

  it("恢复内置模板调用 reset 接口", async () => {
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getByText("恢复内置"));
    await waitFor(() => expect(resetMock).toHaveBeenCalledTimes(1));
  });

  it("接口失败时 toast 报错且不崩", async () => {
    createMock.mockRejectedValue(new Error("400 未知事件"));
    render(<MessageTemplates />);
    await waitFor(() => expect(screen.getByText("TPL-TASK-FAILED")).toBeTruthy());
    fireEvent.click(screen.getByText("+ 新建模板"));
    await waitFor(() => expect(screen.getByText("新建消息模板")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("标题模板"), { target: { value: "t" } });
    fireEvent.click(screen.getByText("保存"));
    await waitFor(() => expect(toastMock).toHaveBeenCalled());
    expect(String(toastMock.mock.calls[0][0])).toContain("保存失败");
  });
});
