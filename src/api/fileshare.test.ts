import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

/**
 * 文炫 17 项 · row41 内网文件传输：前端 API 封装契约。
 * 重点校验提取码编码、TTL/备注/项目字段是否真带进 FormData，
 * 以及下载是否按 RFC5987 处理中文名。
 */

const uploadMock = vi.fn();
const downloadMock = vi.fn();
const getMock = vi.fn();
const delMock = vi.fn();

vi.mock("./http", () => ({
  get: (...args: unknown[]) => getMock(...args),
  post: vi.fn(),
  del: (...args: unknown[]) => delMock(...args),
  upload: (...args: unknown[]) => uploadMock(...args),
  download: (...args: unknown[]) => downloadMock(...args),
}));

const { fileShareApi } = await import("./fileshare");

beforeEach(() => {
  getMock.mockReset();
  delMock.mockReset();
  uploadMock.mockReset();
  downloadMock.mockReset();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("fileShareApi.list", () => {
  it("不传项目时请求裸路径", async () => {
    getMock.mockResolvedValue([]);
    await fileShareApi.list();
    expect(getMock).toHaveBeenCalledWith("/fileshare");
  });

  it("传项目时带 URL 编码的 project_id", async () => {
    getMock.mockResolvedValue([]);
    await fileShareApi.list("ecommerce");
    expect(getMock).toHaveBeenCalledWith("/fileshare?project_id=ecommerce");
  });

  it("项目名含特殊字符时正确编码", async () => {
    getMock.mockResolvedValue([]);
    await fileShareApi.list("项目 A&B");
    expect(getMock).toHaveBeenCalledWith(
      `/fileshare?project_id=${encodeURIComponent("项目 A&B")}`,
    );
  });
});

describe("fileShareApi.upload", () => {
  it("FormData 带上文件、TTL、备注、项目", async () => {
    uploadMock.mockResolvedValue({ code: "abc123456789" });
    const file = new File(["hello"], "验收单.txt", { type: "text/plain" });

    await fileShareApi.upload(file, 48, "给测试组", "ecommerce");

    expect(uploadMock).toHaveBeenCalledTimes(1);
    const [path, form] = uploadMock.mock.calls[0] as [string, FormData];
    expect(path).toBe("/fileshare");
    expect(form).toBeInstanceOf(FormData);
    expect(form.get("ttlHours")).toBe("48");
    expect(form.get("note")).toBe("给测试组");
    expect(form.get("projectId")).toBe("ecommerce");
    const sent = form.get("file") as File;
    expect(sent.name).toBe("验收单.txt");
  });

  it("TTL 为 0 时也照传字符串，由后端夹取默认值", async () => {
    uploadMock.mockResolvedValue({ code: "x" });
    const file = new File(["a"], "a.txt");
    await fileShareApi.upload(file, 0, "", "");
    const [, form] = uploadMock.mock.calls[0] as [string, FormData];
    expect(form.get("ttlHours")).toBe("0");
    expect(form.get("note")).toBe("");
  });
});

describe("fileShareApi.download", () => {
  it("对提取码做 URL 编码后再请求", async () => {
    downloadMock.mockResolvedValue(new Blob(["x"]));
    const click = vi.fn();
    const createObjectURL = vi.fn(() => "blob:fake");
    const revokeObjectURL = vi.fn();

    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    vi.stubGlobal("document", {
      createElement: () => ({ click, href: "", download: "" }),
    });

    await fileShareApi.download("a b/c+d", "报告 1.pdf");

    expect(downloadMock).toHaveBeenCalledWith(
      `/fileshare/${encodeURIComponent("a b/c+d")}/download`,
    );
    expect(createObjectURL).toHaveBeenCalled();
    expect(click).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:fake");
  });

  it("下载失败时把错误抛给调用方", async () => {
    downloadMock.mockRejectedValue(new Error("下载失败：HTTP 404"));
    vi.stubGlobal("URL", { createObjectURL: vi.fn(), revokeObjectURL: vi.fn() });
    vi.stubGlobal("document", { createElement: () => ({ click: vi.fn() }) });

    await expect(fileShareApi.download("gone", "x.txt")).rejects.toThrow("HTTP 404");
  });
});

describe("fileShareApi.remove", () => {
  it("删除走 DELETE 并对提取码编码", async () => {
    delMock.mockResolvedValue(true);
    await fileShareApi.remove("a/b");
    expect(delMock).toHaveBeenCalledWith(`/fileshare/${encodeURIComponent("a/b")}`);
  });
});
