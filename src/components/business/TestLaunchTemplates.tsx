import { useState } from "react";
import { Btn, Icon } from "@/components/ui";
import { cx } from "@/lib/cx";

/** 发起测试任务模板：只承诺现有能力，确认门显式标注（批次 2）；批次 3 起声明阶段链 */
export interface LaunchTemplate {
  key: string;
  name: string;
  desc: string;
  /** 确认门：哪一步会停下来等人 */
  gate: string;
  /** 阶段序列；【确认】标记确认门所在阶段 */
  stages: string[];
  /** 点击后填入输入框的结构化任务描述 */
  prompt: string;
}

export const LAUNCH_TEMPLATES: LaunchTemplate[] = [
  {
    key: "cases",
    name: "功能用例生成",
    desc: "从需求出发设计功能测试用例",
    gate: "用例设计后停下确认",
    stages: ["找依据", "用例设计", "【确认】", "生成入库"],
    prompt: "请基于当前项目的需求设计一批功能测试用例。流程：先列出需求点与用例设计清单（含优先级），停下来等我确认；我确认后再生成入库为草稿。",
  },
  {
    key: "api",
    name: "API 用例生成",
    desc: "基于已导入的接口定义批量生成",
    gate: "生成清单后停下确认",
    stages: ["找依据", "生成计划", "【确认】", "生成草稿"],
    prompt: "请基于「API 测试 → 接口管理」中已导入的接口定义，批量生成接口校验点用例。先把生成计划与覆盖清单给我确认，确认后再生成草稿。",
  },
  {
    key: "webui",
    name: "UI 自动化",
    desc: "先探索页面再写脚本",
    gate: "脚本生成后停下确认",
    stages: ["页面与绑定梳理", "脚本清单", "【确认】", "生成脚本"],
    prompt: "请为当前项目的关键流程准备 WebUI 自动化：先梳理涉及的页面与元素绑定情况，再把要生成的脚本清单给我确认，确认后再生成。",
  },
  {
    key: "regression",
    name: "回归分析",
    desc: "对比最近执行结果的变化",
    gate: "只读分析，无需确认",
    stages: ["读取执行记录", "对比分析", "归因清单"],
    prompt: "请分析当前项目最近的执行情况：与上一次相比，哪些用例新增失败、失败原因如何归类（缺陷/数据/环境），给出需要优先处理的清单。",
  },
];

/** 「发起测试」模式面板：节奏切换（慢路默认/快路一次做完）+ 模板卡组 + 退出 */
export function TestLaunchTemplates({ onPick, onClose }: { onPick: (prompt: string) => void; onClose: () => void }) {
  const [fastLane, setFastLane] = useState(false);
  return (
    <div className="border-b border-ink-100 bg-brand-50/40 px-4 py-3">
      <div className="mb-2 flex items-center justify-between">
        <div className="text-[12px] font-semibold text-ink-800">发起测试 · 选择一个任务模板</div>
        <div className="flex items-center gap-3">
          <div className="flex items-center rounded-full border border-line bg-white p-0.5 text-[11px]">
            <button type="button" onClick={() => setFastLane(false)}
              className={cx("rounded-full px-2.5 py-0.5", !fastLane ? "bg-brand-500 text-white" : "text-ink-500")}>先确认再继续</button>
            <button type="button" onClick={() => setFastLane(true)}
              className={cx("rounded-full px-2.5 py-0.5", fastLane ? "bg-brand-500 text-white" : "text-ink-500")}>一次做完</button>
          </div>
          <Btn v="ghost" size="sm" onClick={onClose}>返回普通对话</Btn>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {LAUNCH_TEMPLATES.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => onPick(fastLane && !t.gate.includes("无需确认") ? `${t.prompt}（一次做完，不用等我确认）` : t.prompt)}
            className="group rounded-xl border border-line bg-white p-3 text-left transition-colors hover:border-brand-300 hover:bg-brand-50"
          >
            <div className="flex items-center justify-between">
              <span className="text-[12.5px] font-medium text-ink-800">{t.name}</span>
              <Icon name="chevron-right" size={13} className="text-ink-300 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-500" />
            </div>
            <div className="mt-1 text-[11px] text-ink-500">{t.desc}</div>
            <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10px] text-ink-400">
              {t.stages.map((s, i) => (
                <span key={s} className="flex items-center gap-1">
                  {i > 0 && <span className="text-ink-300">→</span>}
                  <span className={s.includes("【确认】") ? "font-medium text-brand-600" : ""}>{s}</span>
                </span>
              ))}
            </div>
            <div className="mt-1 text-[10px] text-brand-600">确认门：{t.gate}</div>
          </button>
        ))}
      </div>
    </div>
  );
}
