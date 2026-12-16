import type { AppEngineChoice, Device } from "@/api/app-types";
import { Btn, Input, Select } from "@/components/ui";
import { EngineSelect } from "./EngineSelect";
import { RootToggle } from "./RootToggle";

/**
 * UI Flow 画布工具栏：两行布局。
 * 单行放不下（流程名 + 引擎 + Root 开关 + 设备 + 4 个操作按钮）时蓝色「试运行」会被裁掉，
 * 所以上行放参数、下行放操作按钮，并允许 flex-wrap 在窄屏折行。
 */
export function FlowToolbar({
  flowName, onFlowName, engine, onEngine, rootMode, onRootMode, device, onDevice,
  devices, deviceNames, onGenerate, onRecord, onSave, onRun,
}: {
  flowName: string;
  onFlowName: (v: string) => void;
  engine: AppEngineChoice;
  onEngine: (v: AppEngineChoice) => void;
  rootMode: boolean;
  onRootMode: (v: boolean) => void;
  device: string;
  onDevice: (v: string) => void;
  devices: Device[];
  deviceNames: string[];
  onGenerate: () => void;
  onRecord: () => void;
  onSave: () => void;
  onRun: () => void;
}) {
  const current = devices.find((d) => d.name === device);
  return (
    <div className="flex shrink-0 flex-col gap-2 border-b border-ink-100 px-4 py-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <Input className="w-44" value={flowName} onChange={(e) => onFlowName(e.target.value)} aria-label="流程名称" />
        <div className="min-w-2 flex-1" />
        <EngineSelect value={engine} onChange={onEngine} device={current} />
        <RootToggle checked={rootMode} onChange={onRootMode} available={current?.rootAvailable} reason={current?.rootReason} />
        <Select
          opts={deviceNames.length ? deviceNames : ["暂无空闲设备"]}
          value={device}
          onChange={(e) => onDevice(e.target.value)}
          aria-label="试运行设备"
          className="max-w-[220px]"
        />
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Btn v="secondary" size="sm" onClick={onGenerate}>从功能用例生成</Btn>
        <Btn v="ghost" size="sm" onClick={onRecord}>录制</Btn>
        <Btn v="ghost" size="sm" onClick={onSave}>保存</Btn>
        <Btn size="sm" onClick={onRun}>试运行</Btn>
      </div>
    </div>
  );
}
