// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Task } from "@/api/types";

const listMock = vi.fn();
vi.mock("@/api", () => ({
  tasksApi: { list: (...args: unknown[]) => listMock(...args) },
}));

import { ACTIVE_TASK_POLL_MS, useTaskPolling } from "./useTaskPolling";

function task(status: Task["status"]): Task {
  return {
    id: "T-1", name: "测试任务", type: "测试", progress: status === "进行中" ? 10 : 100,
    status, trigger: "测试", startedAt: "", logs: [],
  };
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe("useTaskPolling", () => {
  beforeEach(() => {
    listMock.mockReset();
    vi.useFakeTimers();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("没有进行中任务时只加载一次，不持续请求 tasks 接口", async () => {
    listMock.mockResolvedValue([task("已完成")]);
    renderHook(() => useTaskPolling("ecommerce"));
    await flush();
    expect(listMock).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVE_TASK_POLL_MS * 4);
    });
    expect(listMock).toHaveBeenCalledTimes(1);
  });

  it("存在进行中任务时按间隔轮询，任务结束后停止", async () => {
    listMock.mockResolvedValueOnce([task("进行中")]).mockResolvedValue([task("已完成")]);
    renderHook(() => useTaskPolling("ecommerce"));
    await flush();
    expect(listMock).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVE_TASK_POLL_MS);
    });
    expect(listMock).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ACTIVE_TASK_POLL_MS * 3);
    });
    expect(listMock).toHaveBeenCalledTimes(2);
  });

  it("任务变更事件会立即刷新一次快照", async () => {
    listMock.mockResolvedValue([task("已完成")]);
    renderHook(() => useTaskPolling("ecommerce"));
    await flush();
    expect(listMock).toHaveBeenCalledTimes(1);
    await act(async () => {
      window.dispatchEvent(new Event("ast:tasks-changed"));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(listMock).toHaveBeenCalledTimes(2);
  });
});
