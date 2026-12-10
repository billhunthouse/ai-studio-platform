/** 变量语法提示：告诉用户这里可以用 ${函数名(参数)}，并给出常用示例。 */
export function VariableHint({
  className = "",
  examples = ["${td_phone()}", "${random_uuid()}", "${timestamp()}"],
}: {
  className?: string;
  examples?: string[];
}) {
  return (
    <div className={`rounded-lg bg-ink-50/70 px-3 py-2 text-[11px] leading-5 text-ink-600 ${className}`}>
      支持变量：<code className="font-mono text-brand-600">{"${函数名(参数)}"}</code>，执行时求值（每次执行都会重新生成）。
      常用：{examples.map((item, index) => (
        <span key={item}>
          {index > 0 && "、"}
          <code className="font-mono text-ink-700">{item}</code>
        </span>
      ))}
      ；完整清单见「数据工厂 → 工具箱」与「变量函数」。
    </div>
  );
}
