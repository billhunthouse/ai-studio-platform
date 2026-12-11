// @vitest-environment jsdom
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { useEffect, useState } from "react";

/**
 * 文炫 17 项 · row41 内网文件传输：页面真实交互。
 * 断言页面把用户输入原样交给 API，并把提取码/错误回显到 toast。
 */

const listMock = vi.fn();
const uploadMock = vi.fn();
const removeMock = vi.fn();
const downloadMock = vi.fn();
const toastMock = vi.fn();
const reloadMock = vi.fn();

vi.mock("@/api", () => ({
  fileShareApi: {
    list: (...a: unknown[]) => listMock(...a),
    upload: (...a: unknown[]) => uploadMock(...a),
    remove: (...a: unknown[]) => removeMock(...a),
    download: (...a: unknown[]) => downloadMock(...a),
  },
}));

vi.mock("@/store/app", () => ({
  useApp: () => ({ toast: toastMock, projectId: "ecommerce" }),
}));

// 用真实 React hooks 复刻 useAsync，避免绕过组件渲染规则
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

const { FileSharePage } = await import("@/pages/global/FileShare");

beforeEach(() => {
  listMock.mockReset();
  uploadMock.mockReset();
  removeMock.mockReset();
  downloadMock.mockReset();
  toastMock.mockReset();
  reloadMock.mockReset();
  cleanup();
});

const sample = {
  id: "abc123456789",
  code: "abc123456789",
  fileName: "验收单.txt",
  size: 2048,
  note: "给测试组",
  uploadedBy: "张伟",
  projectId: "ecommerce",
  createdAtTs: 1796979513,
  expiresAtTs: 1797065913,
};

describe("FileSharePage", () => {
  it("渲染页面骨架：上传区 + 共享列表 + 刷新按钮", async () => {
    listMock.mockResolvedValue([]);
    render(<FileSharePage />);
    expect(screen.getByText("上传文件")).toBeTruthy();
    expect(screen.getByText("共享中的文件")).toBeTruthy();
    expect(screen.getByText("刷新")).toBeTruthy();
    await waitFor(() => expect(listMock).toHaveBeenCalledWith("ecommerce"));
  });

  it("无文件时点上传只提示，不调接口", async () => {
    listMock.mockResolvedValue([]);
    render(<FileSharePage />);
    await waitFor(() => expect(listMock).toHaveBeenCalled());

    fireEvent.click(screen.getByText("上传"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("请先选择文件"));
    expect(uploadMock).not.toHaveBeenCalled();
  });

  it("上传成功后 toast 出提取码", async () => {
    listMock.mockResolvedValue([]);
    uploadMock.mockResolvedValue(sample);
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(listMock).toHaveBeenCalled());

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(["hello"], "验收单.txt", { type: "text/plain" });
    Object.defineProperty(input, "files", { value: [file], configurable: true });

    fireEvent.click(screen.getByText("上传"));
    await waitFor(() => expect(uploadMock).toHaveBeenCalled());
    expect(uploadMock.mock.calls[0][0]).toBe(file);
    expect(toastMock).toHaveBeenCalledWith("上传成功，提取码 abc123456789");
  });

  it("上传失败时 toast 出真实错误", async () => {
    listMock.mockResolvedValue([]);
    uploadMock.mockRejectedValue(new Error("文件超过 50MB"));
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(listMock).toHaveBeenCalled());

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    Object.defineProperty(input, "files", {
      value: [new File(["x"], "big.bin")], configurable: true,
    });
    fireEvent.click(screen.getByText("上传"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("上传失败：文件超过 50MB"));
  });

  it("列表展示文件名、大小、提取码、上传者、备注", async () => {
    listMock.mockResolvedValue([sample]);
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(container.textContent).toContain("验收单.txt"));
    expect(container.textContent).toContain("2.0 KB");
    expect(container.textContent).toContain("abc123456789");
    expect(container.textContent).toContain("张伟");
    expect(container.textContent).toContain("给测试组");
  });

  it("大小格式化覆盖 B / KB / MB 三档", async () => {
    listMock.mockResolvedValue([
      { ...sample, id: "a", code: "a", fileName: "小.bin", size: 512 },
      { ...sample, id: "b", code: "b", fileName: "中.bin", size: 2048 },
      { ...sample, id: "c", code: "c", fileName: "大.bin", size: 3 * 1024 * 1024 },
    ]);
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(container.textContent).toContain("小.bin"));
    expect(container.textContent).toContain("512 B");
    expect(container.textContent).toContain("2.0 KB");
    expect(container.textContent).toContain("3.0 MB");
  });

  it("点下载调 API 并提示", async () => {
    listMock.mockResolvedValue([sample]);
    downloadMock.mockResolvedValue(undefined);
    render(<FileSharePage />);
    await waitFor(() => expect(screen.getByText("下载")).toBeTruthy());

    fireEvent.click(screen.getByText("下载"));
    await waitFor(() => expect(downloadMock).toHaveBeenCalledWith("abc123456789", "验收单.txt"));
    expect(toastMock).toHaveBeenCalledWith("已开始下载");
  });

  it("下载失败时提示错误", async () => {
    listMock.mockResolvedValue([sample]);
    downloadMock.mockRejectedValue(new Error("HTTP 404"));
    render(<FileSharePage />);
    await waitFor(() => expect(screen.getByText("下载")).toBeTruthy());

    fireEvent.click(screen.getByText("下载"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("下载失败：HTTP 404"));
  });

  it("点删除调 API 并提示", async () => {
    listMock.mockResolvedValue([sample]);
    removeMock.mockResolvedValue(true);
    render(<FileSharePage />);
    await waitFor(() => expect(screen.getByText("删除")).toBeTruthy());

    fireEvent.click(screen.getByText("删除"));
    await waitFor(() => expect(removeMock).toHaveBeenCalledWith("abc123456789"));
    expect(toastMock).toHaveBeenCalledWith("已删除");
  });

  it("删除失败时提示错误", async () => {
    listMock.mockResolvedValue([sample]);
    removeMock.mockRejectedValue(new Error("没有权限"));
    render(<FileSharePage />);
    await waitFor(() => expect(screen.getByText("删除")).toBeTruthy());

    fireEvent.click(screen.getByText("删除"));
    await waitFor(() => expect(toastMock).toHaveBeenCalledWith("删除失败：没有权限"));
  });

  it("TTL 输入范围是 1-72，默认 24", async () => {
    listMock.mockResolvedValue([]);
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(listMock).toHaveBeenCalled());

    const ttlInput = container.querySelector('input[type="number"]') as HTMLInputElement;
    expect(ttlInput.value).toBe("24");
    expect(ttlInput.min).toBe("1");
    expect(ttlInput.max).toBe("72");
  });

  it("改 TTL 与备注后上传带新值", async () => {
    listMock.mockResolvedValue([]);
    uploadMock.mockResolvedValue(sample);
    const { container } = render(<FileSharePage />);
    await waitFor(() => expect(listMock).toHaveBeenCalled());

    const ttlInput = container.querySelector('input[type="number"]') as HTMLInputElement;
    fireEvent.change(ttlInput, { target: { value: "48" } });

    const noteInput = container.querySelector('input[placeholder="给同事的说明（可选）"]') as HTMLInputElement;
    fireEvent.change(noteInput, { target: { value: "夜间构建产物" } });

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    Object.defineProperty(fileInput, "files", {
      value: [new File(["x"], "x.txt")], configurable: true,
    });

    fireEvent.click(screen.getByText("上传"));
    await waitFor(() => expect(uploadMock).toHaveBeenCalled());
    expect(uploadMock.mock.calls[0][1]).toBe(48);
    expect(uploadMock.mock.calls[0][2]).toBe("夜间构建产物");
    expect(uploadMock.mock.calls[0][3]).toBe("ecommerce");
  });
});
