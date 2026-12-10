import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { aiApi, profileApi } from "@/api";
import type { Asset } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { extractArtifact } from "@/components/business/MdView";
import { Btn, Card, Empty, Select, Table, Toolbar, Tag } from "@/components/ui";

/** 产物类型分组顺序（产物中心）：对话下载的表格/脚本 + 设计/报告类资产 */
const GROUPS = ["表格", "脚本", "文档", "报告", "原型", "接口设计", "测试报告"];
const TYPES = ["全部类型", ...GROUPS];

const TYPE_COLOR: Record<string, "blue" | "green" | "amber" | "gray" | "red"> = {
  表格: "green", 脚本: "blue", 文档: "gray", 报告: "amber", 原型: "blue", 接口设计: "blue", 测试报告: "amber",
};

export function ProfileAssets() {
  const { data } = useAsync(() => profileApi.assets(), [], [] as Asset[]);
  const [type, setType] = useState("全部类型");
  const [query, setQuery] = useState("");
  const { toast, projectId } = useApp();
  const navigate = useNavigate();

  const list = data.filter((a) => (type === "全部类型" || a.type === type) && (!query || a.name.includes(query)));

  /** 下载：有来源坐标的对话产物从会话重新提取（内容不重复存储）；无坐标的导出元数据 */
  const download = async (asset: Asset) => {
    const src = asset.source;
    if (src?.conversationId && src.messageId && src.block) {
      try {
        const conversations = await aiApi.conversations();
        const message = conversations.find((c) => c.id === src.conversationId)?.messages.find((m) => m.id === src.messageId);
        const extracted = message ? extractArtifact(message.content, src.block) : null;
        if (extracted) {
          downloadText(`${asset.name}.${extracted.mime.includes("csv") ? "csv" : "txt"}`, extracted.content, extracted.mime);
          toast(`已下载 ${asset.name}`);
          return;
        }
        toast("来源会话已删除或内容已变化，导出元信息");
      } catch {
        toast("读取来源会话失败，导出元信息");
      }
    }
    downloadText(`${asset.name}.txt`, `产物：${asset.name}\n类型：${asset.type}\n项目：${asset.project}`);
  };

  const exportList = () => {
    const escape = (v: string) => `"${v.replace(/"/g, '""')}"`;
    const rows = list.map((a) => [a.name, a.type, a.project, a.size, a.createdAt].map(escape).join(","));
    downloadText("assets.csv", "﻿" + ["名称,类型,项目,大小,创建时间", ...rows].join("\n"), "text/csv;charset=utf-8");
    toast("已导出产物清单");
  };

  const groups = GROUPS.map((g) => ({ name: g, items: list.filter((a) => a.type === g) })).filter((g) => g.items.length > 0);
  const ungrouped = list.filter((a) => !GROUPS.includes(a.type));

  const renderTable = (items: Asset[]) => (
    <Table
      cols={["产物名称", "类型", "来源/项目", "大小", "创建时间"]}
      rows={items.map((a) => [
        a.name,
        <Tag key="t" t={a.type} c={TYPE_COLOR[a.type] ?? "gray"} dot={false} />,
        a.project || "—",
        a.size,
        a.createdAt,
      ])}
      actions={(i) => <Btn v="ghost" onClick={() => void download(items[i])}>下载</Btn>}
    />
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        {[
          ["产物总数", String(data.length)],
          ["表格", String(data.filter((a) => a.type === "表格").length)],
          ["脚本", String(data.filter((a) => a.type === "脚本").length)],
          ["报告", String(data.filter((a) => a.type === "报告" || a.type === "测试报告").length)],
        ].map(([l, v]) => (
          <Card key={l}><div className="text-xs text-ink-500">{l}</div><div className="text-2xl font-semibold mt-1">{v}</div></Card>
        ))}
      </div>
      <Card>
        <Toolbar placeholder="搜索产物名称" onSearch={setQuery} filters={<Select opts={TYPES} onChange={(e) => setType(e.target.value)} />}>
          <Btn v="ghost" onClick={exportList}>导出清单</Btn>
        </Toolbar>
        {list.length === 0 ? (
          <Empty
            title="暂无产物"
            description="这里是你的产物中心：AI 对话中下载的表格/脚本、生成的报告都会归档在这里。第一步：到「AI 助手」对话生成并下载一份产物。"
            actionText="去 AI 助手"
            onAction={() => navigate(`/project/${projectId}/ai/chat`)}
          />
        ) : type === "全部类型" ? (
          <div className="space-y-5">
            {groups.map((g) => (
              <div key={g.name}>
                <div className="mb-2 text-[12px] font-medium text-ink-500">{g.name}（{g.items.length}）</div>
                {renderTable(g.items)}
              </div>
            ))}
            {ungrouped.length > 0 && (
              <div>
                <div className="mb-2 text-[12px] font-medium text-ink-500">其他（{ungrouped.length}）</div>
                {renderTable(ungrouped)}
              </div>
            )}
          </div>
        ) : renderTable(list)}
      </Card>
    </div>
  );
}
