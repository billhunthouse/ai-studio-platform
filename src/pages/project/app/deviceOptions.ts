import type { Device } from "@/api/app-types";

export interface DeviceOption {
  label: string;
  value: string;
  disabled?: boolean;
}

/**
 * 执行设备下拉：演示设备（isDemo，没有 nodeId/UDID）置灰并标明，真实接入的设备排前面。
 * 演示设备点执行必然 409，留在可选项里只会让用户白点一次。
 */
export function buildDeviceOptions(devices: Device[], placeholder = "选择执行设备"): DeviceOption[] {
  return [
    { label: placeholder, value: "" },
    ...devices
      .slice()
      .sort((a, b) => Number(Boolean(a.isDemo)) - Number(Boolean(b.isDemo)))
      .map((d) => {
        const unavailable = d.isDemo || d.status !== "在线" || d.occupancy === "执行中";
        const why = d.isDemo ? "演示设备" : d.status !== "在线" ? "离线" : "执行中";
        return {
          label: `${d.id} · ${d.name}${unavailable ? `（${why}）` : ""}`,
          value: d.id,
          disabled: unavailable,
        };
      }),
  ];
}
