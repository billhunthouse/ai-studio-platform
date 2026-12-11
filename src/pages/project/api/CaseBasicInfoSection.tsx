import type { CasePriority } from "@/api/types";
import { Btn, Field, Input, Select, Textarea } from "@/components/ui";

const PRIORITIES = ["P0", "P1", "P2"];
const TYPES = ["正向", "反向", "边界", "安全"];

/** 用例编辑 · 基本信息。 */
export function CaseBasicInfoSection({ title, onTitle, priority, onPriority, type, onType, expected, onExpected, precondition, onPrecondition, onGenerateDescription }: {
  title: string;
  onTitle: (value: string) => void;
  priority: CasePriority;
  onPriority: (value: CasePriority) => void;
  type: string;
  onType: (value: string) => void;
  expected: string;
  onExpected: (value: string) => void;
  precondition: string;
  onPrecondition: (value: string) => void;
  onGenerateDescription: () => void;
}) {
  return (
    <section className="space-y-3">
      <div className="text-[12px] font-semibold text-ink-800">基本信息</div>
      <Field label="用例标题" hint="必填">
        <Input className="w-full" value={title} onChange={(e) => onTitle(e.target.value)} autoFocus
          placeholder="例如：商品分页查询返回分页结构" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="优先级">
          <Select className="w-full" opts={PRIORITIES} value={priority}
            onChange={(e) => onPriority(e.target.value as CasePriority)} />
        </Field>
        <Field label="测试类型">
          <Select className="w-full" opts={TYPES} value={type} onChange={(e) => onType(e.target.value)} />
        </Field>
      </div>
      <div>
        <div className="mb-1 flex items-center justify-between">
          <span className="text-[12px] font-medium text-ink-700">测试描述</span>
          <Btn v="ghost" size="sm" onClick={onGenerateDescription}>根据校验点生成</Btn>
        </div>
        <Textarea className="h-20 w-full" value={expected} onChange={(e) => onExpected(e.target.value)}
          placeholder="HTTP 200；业务码 code=0；字段 $.data 非空；数据库当前页记录一致" />
        <div className="mt-1 text-[10px] text-ink-400">说明这条用例验证什么、预期什么；可一键按当前断言/DB/中间件检查点生成。</div>
      </div>
      <Field label="前置条件">
        <Input className="w-full" value={precondition} onChange={(e) => onPrecondition(e.target.value)}
          placeholder="目标环境可用；合法身份令牌已就绪" />
      </Field>
    </section>
  );
}
