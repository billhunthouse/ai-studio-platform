import { cx } from "@/lib/cx";

/**
 * Root 模式开关：勾选后本次执行会先跑 root 预检（关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限），
 * 并允许 shell 步骤走 su -c、执行后抓应用私有数据清单。
 *
 * 设备没有 root 时置灰并说明原因，避免勾了却没生效。
 */
export function RootToggle({ checked, onChange, available, disabled, reason, className }: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  available?: boolean;
  disabled?: boolean;
  /** 不可用原因（未连接 / 无 root），鼠标悬停可见 */
  reason?: string;
  className?: string;
}) {
  const blocked = disabled || available === false;
  const title = available === false
    ? `该设备当前不可用 Root 模式${reason ? `：${reason}` : "（未探测到可用 root）"}`
    : "Root 模式：执行前预检 + shell 步骤走 su -c + 应用数据取证";
  return (
    <label
      className={cx(
        "inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-white px-2.5 text-[12px] shadow-sm",
        blocked ? "cursor-not-allowed opacity-60" : "hover:border-brand-300",
        className,
      )}
      title={title}
    >
      <input
        type="checkbox"
        className="h-3.5 w-3.5 accent-brand-500"
        checked={checked}
        disabled={blocked}
        onChange={(e) => onChange(e.target.checked)}
        aria-label="Root 模式"
      />
      <span className="text-ink-700">Root 模式</span>
    </label>
  );
}
