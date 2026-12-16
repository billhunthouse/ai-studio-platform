import type { AppEngineChoice, Device } from "@/api/app-types";
import { Select } from "@/components/ui";

const ENGINE_KEYS: AppEngineChoice[] = ["auto", "Maestro", "Appium"];
const LABELS: Record<AppEngineChoice, string> = { auto: "自动", Maestro: "Maestro", Appium: "Appium" };

/**
 * 执行引擎选择：auto 跟随设备偏好/自动判定，Maestro / Appium 为本次显式指定。
 *
 * 设备没有该引擎能力时选项置灰并带上不可用标记；原因从后端 devices.engineReasons 取，
 * 鼠标悬停可见，避免用户选了却不知道为什么跑不起来。
 */
export function EngineSelect({ value, onChange, device, className }: {
  value: AppEngineChoice;
  onChange: (value: AppEngineChoice) => void;
  device?: Device;
  className?: string;
}) {
  const opts = ENGINE_KEYS.map((key) => {
    const available = key === "auto" ? true : device?.engines?.[key] !== false;
    const suffix = key === "auto"
      ? (device?.resolvedEngine ? `（${device.resolvedEngine}）` : "")
      : (available ? "" : "（不可用）");
    return { label: `${LABELS[key]}${suffix}`, value: key, disabled: key !== "auto" && !available };
  });
  const reason = device && value !== "auto" ? device.engineReasons?.[value] ?? "" : "";
  return (
    <Select
      opts={opts}
      value={value}
      onChange={(e) => onChange(e.target.value as AppEngineChoice)}
      aria-label="执行引擎"
      title={reason}
      className={className}
    />
  );
}
