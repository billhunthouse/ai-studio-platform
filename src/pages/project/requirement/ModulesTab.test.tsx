import { describe, expect, it } from "vitest";
import { moduleState, type MergedChild, type MergedModule } from "./ModulesTab";

const child = (state: MergedChild["state"], title = "子需求"): MergedChild => ({ title, state });
const module = (over: Partial<MergedModule>): MergedModule => ({
  title: "模块",
  children: [],
  domain: "未分组",
  system: "未分组",
  ...over,
});

describe("moduleState 模块级实现状态", () => {
  it("全部子需求已实现（state=both）→ 已实现", () => {
    expect(moduleState(module({ children: [child("both"), child("both")] }))).toBe("已实现");
  });
  it("全部为纯文档（state=doc）→ 未实现", () => {
    expect(moduleState(module({ children: [child("doc"), child("doc")] }))).toBe("未实现");
  });
  it("全部为纯代码（state=code）→ 文档未覆盖", () => {
    expect(moduleState(module({ children: [child("code")] }))).toBe("文档未覆盖");
  });
  it("有已实现也有未实现 → 部分实现", () => {
    expect(moduleState(module({ children: [child("both"), child("doc")] }))).toBe("部分实现");
  });
  it("有未实现也有文档未覆盖 → 部分实现", () => {
    expect(moduleState(module({ children: [child("doc"), child("code")] }))).toBe("部分实现");
  });
  it("无子需求：文档+代码双来源 → 部分实现（不臆断已实现）", () => {
    expect(moduleState(module({ doc: {} as never, code: {} as never }))).toBe("部分实现");
  });
  it("无子需求：仅文档 → 未实现", () => {
    expect(moduleState(module({ doc: {} as never }))).toBe("未实现");
  });
  it("无子需求：仅代码 → 文档未覆盖", () => {
    expect(moduleState(module({ code: {} as never }))).toBe("文档未覆盖");
  });
});
