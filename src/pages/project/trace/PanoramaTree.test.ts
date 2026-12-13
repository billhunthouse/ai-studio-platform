import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { PanoramaNode } from "@/api/trace";
import { PanoramaTreeNode } from "./PanoramaTree";

const leaf: PanoramaNode = { type: "api", id: "api-1", name: "订单查询", subtitle: "", relType: "", missing: false, ref: false, children: [] };
const render = (node: PanoramaNode, highlight = new Set<string>()) => renderToStaticMarkup(createElement(PanoramaTreeNode, { node, depth: 3, highlight, onOpen: () => {} }));

describe("全景字段与功能点展开", () => {
  it("无下游实体的接口契约和数据表仍有可展开入口", () => {
    const api = render({ ...leaf, contract: { auth: "", service: "orders", params: [], bodyFields: [] } });
    expect(api).toContain('aria-expanded="false"');
    const table = render({ ...leaf, type: "table", columns: [{ name: "id", type: "int", nullable: false, primaryKey: true, comment: "主键" }] });
    expect(table).toContain('aria-expanded="false"');
    expect(render({ ...leaf, ref: true })).not.toContain("aria-expanded");
  });
  it("功能点打开深层祖先和接口契约，字段不在第八项截断", () => {
    const api = { ...leaf, contract: { auth: "", service: "orders", params: Array.from({ length: 9 }, (_, index) => ({ name: `field_${index + 1}`, type: "string" })), bodyFields: [] } };
    const parent: PanoramaNode = { ...leaf, type: "page", id: "page-1", name: "订单页面", children: [api] };
    const html = render(parent, new Set([api.id]));
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain("field_9");
    expect(html).toContain("请求参数");
  });
});
