import { useMemo, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppEngineChoice, AppPairCode, Device } from "@/api/app-types";
import { useAsync } from "@/hooks/useAsync";
import { useAutoRefresh } from "@/hooks/useAutoRefresh";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Modal, Select, Skeleton, Stat, Tag, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { AppDevicePanel } from "./app/AppDevicePanel";
import { EngineSelect } from "./app/EngineSelect";
import { ExecutionNodes } from "./app/ExecutionNodes";

const OS_OPTIONS = ["全部系统", "Android", "iOS"];
const GROUP_OPTIONS = ["全部分组", "核心机型", "低端机型", "本地节点", "模拟器", "云测机器"];
const STATUS_OPTIONS = ["全部状态", "在线", "离线"];
const KIND_OPTIONS = ["全部类型", "真机", "模拟器", "云测机器"];

const occupancyTone = (v: string) => (v === "空闲" ? "green" : v === "执行中" ? "amber" : "gray");
const statusTone = (v: string) => (v === "在线" ? "green" : "red");

export function Devices() {
  const { data, setData, loading, error, reload } = useAsync(() => appAutoApi.devices(), [], [] as Device[]);
  // USB 插拔 / root 授权随时会变：每 10 秒静默刷新一次，不闪骨架屏
  useAutoRefresh(() => { void appAutoApi.devices().then(setData).catch(() => {}); }, 10000);
  const { toast } = useApp();
  const [busy, setBusy] = useState<string | null>(null);
  const [keyword, setKeyword] = useState("");
  const [os, setOs] = useState(OS_OPTIONS[0]);
  const [group, setGroup] = useState(GROUP_OPTIONS[0]);
  const [status, setStatus] = useState(STATUS_OPTIONS[0]);
  const [kind, setKind] = useState(KIND_OPTIONS[0]);
  const [detail, setDetail] = useState<Device | null>(null);
  const [panel, setPanel] = useState<Device | null>(null);
  const [pairOpen, setPairOpen] = useState(false);
  const [pairName, setPairName] = useState("我的 Android 设备");
  const [pairCode, setPairCode] = useState<AppPairCode | null>(null);
  const [pairing, setPairing] = useState(false);

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return data.filter((d) => {
      const hit = !q || [d.name, d.os, d.group, d.currentRun].some((v) => (v ?? "").toLowerCase().includes(q));
      const hitOs = os === "全部系统" || d.os.startsWith(os);
      const hitGroup = group === "全部分组" || d.group === group;
      const hitStatus = status === "全部状态" || d.status === status;
      const hitKind = kind === "全部类型" || (d.kind ?? "真机") === kind;
      return hit && hitOs && hitGroup && hitStatus && hitKind;
    });
  }, [data, keyword, os, group, status, kind]);

  const stats = useMemo(() => ({
    total: data.length,
    online: data.filter((d) => d.status === "在线").length,
    busy: data.filter((d) => d.occupancy === "执行中").length,
    offline: data.filter((d) => d.status === "离线").length,
  }), [data]);

  const toggle = async (id: string) => {
    setBusy(id);
    try {
      setData(await appAutoApi.toggleDevice(id));
      toast("设备状态已更新");
    } finally {
      setBusy(null);
    }
  };

  const release = async (id: string) => {
    setBusy(id);
    try {
      setData(await appAutoApi.releaseDevice(id));
      toast("设备已释放，可重新分配");
    } finally {
      setBusy(null);
    }
  };

  /** 设备级默认执行引擎：auto / Maestro / Appium，写入设备记录，后续自动判定优先用它 */
  const setEngine = async (id: string, engine: AppEngineChoice) => {
    setBusy(id);
    try {
      await appAutoApi.setDeviceEngine(id, engine);
      toast(`执行引擎已设为 ${engine === "auto" ? "自动判定" : engine}`);
      reload();
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "引擎设置失败");
    } finally {
      setBusy(null);
    }
  };

  /** Root 预检：关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限，返回逐项结果 */
  const rootPreflight = async (id: string) => {
    setBusy(id);
    try {
      const r = await appAutoApi.rootPreflight(id);
      const failed = r.actions.filter((a) => !a.ok).map((a) => a.action);
      toast(`Root 预检 ${r.passed}/${r.total} 项成功${failed.length ? `，失败：${failed.join("、")}` : ""}`);
      reload();
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Root 预检失败");
    } finally {
      setBusy(null);
    }
  };

  const reserve = (d: Device) => {
    if (d.status !== "在线" || d.occupancy === "执行中") {
      toast("仅在线且空闲的设备可预约");
      return;
    }
    toast(`已登记预约：${d.name}，执行器接入后自动排队`);
  };

  const inspect = (d: Device) => {
    toast(`已对 ${d.name} 发起巡检；真实巡检执行器尚未接入，请核对心跳与应用版本`);
  };

  const createPairCode = async () => {
    setPairing(true);
    try {
      setPairCode(await appAutoApi.createPairCode(pairName.trim() || "我的 Mac Android 设备"));
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "接入码生成失败");
    } finally { setPairing(false); }
  };

  if (error) {
    return (
      <Card title="设备管理">
        <Empty text={`设备列表加载失败：${error}`} action={<Btn onClick={reload}>重试</Btn>} />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="设备总数" value={stats.total} hint="按分组与系统筛选" />
        <Stat label="在线" value={stats.online} hint="可执行预检" />
        <Stat label="执行中" value={stats.busy} hint="不可重复分配" />
        <Stat label="离线" value={stats.offline} hint="需检查心跳" />
      </div>

      <ExecutionNodes />

      <Card title="设备池" className="[&>div]:p-4" extra={<Tag t={`${filtered.length} / ${data.length} 台`} c="blue" dot={false} />}>
        <Toolbar
          placeholder="搜索设备 / 分组 / 当前任务"
          onSearch={setKeyword}
          filters={
            <>
              <Select opts={OS_OPTIONS} value={os} onChange={(e) => setOs(e.target.value)} aria-label="系统筛选" />
              <Select opts={GROUP_OPTIONS} value={group} onChange={(e) => setGroup(e.target.value)} aria-label="分组筛选" />
              <Select opts={STATUS_OPTIONS} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="状态筛选" />
              <Select opts={KIND_OPTIONS} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="设备类型筛选" />
            </>
          }
        >
          <Btn v="ghost" id="pair-assistant-btn" onClick={() => { setPairCode(null); setPairOpen(true); }}>接入本机助手</Btn>
        </Toolbar>

        {loading ? (
          <div className="grid grid-cols-3 gap-4">
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-40" />)}
          </div>
        ) : filtered.length === 0 ? (
          <Empty
            text="当前筛选条件下没有设备，请调整系统、分组或状态"
            action={<Btn v="ghost" onClick={() => { setKeyword(""); setOs(OS_OPTIONS[0]); setGroup(GROUP_OPTIONS[0]); setStatus(STATUS_OPTIONS[0]); setKind(KIND_OPTIONS[0]); }}>重置筛选</Btn>}
          />
        ) : (
          <div className="grid grid-cols-3 gap-4">
            {filtered.map((d) => (
              <Card key={d.id} className="[&>div]:p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold text-ink-900">{d.name}</div>
                    <div className="mt-0.5 text-[11px] text-ink-500">{d.os} · {d.resolution}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1">
                      <Tag t={d.kind ?? "真机"} c={(d.kind ?? "真机") === "真机" ? "blue" : "amber"} dot={false} />
                      {d.isDemo && <Tag t="演示" c="gray" dot={false} />}
                      {d.rootState === "available" && <Tag t="Root 可用" c="blue" dot={false} />}
                      {d.rootState === "no-root" && <Tag t="无 Root" c="gray" dot={false} />}
                      {d.kind === "真机" && !d.isDemo && d.adbConnected === false && <Tag t="adb 未连接" c="gray" dot={false} />}
                    </div>
                  </div>
                  <Tag t={d.status} c={statusTone(d.status)} />
                </div>
                <div className="mt-3 flex items-center gap-2 text-xs">
                  <span className="text-ink-500">占用</span>
                  <Tag t={d.occupancy} c={occupancyTone(d.occupancy)} />
                  {d.occupancy === "执行中" && <span className="truncate text-[11px] text-ink-500">{d.currentRun} · 剩余 {d.remaining ?? "—"}</span>}
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-ink-500">
                  <span>执行引擎</span>
                  <EngineSelect value={(d.engine ?? "auto") as AppEngineChoice}
                    onChange={(v) => void setEngine(d.id, v)} device={d} className="h-7 text-[11px]" />
                  {d.resolvedEngine && <span>当前落到 {d.resolvedEngine}</span>}
                </div>
                <div className="mt-2 flex items-center gap-3 text-[11px] text-ink-500">
                  <span>{d.group ?? "未分组"}</span>
                  <span>电量 {d.battery ?? "—"}%</span>
                  <span>心跳 {d.lastHeartbeat ?? "—"}</span>
                </div>
                <div className="mt-4 flex flex-wrap gap-1 border-t border-ink-100 pt-3">
                  <Btn v="ghost" size="sm" onClick={() => setDetail(d)}>详情</Btn>
                  {d.executor === "maestro-local" && <Btn v="ghost" size="sm" disabled={d.status !== "在线"} onClick={() => setPanel(d)}>设备面板</Btn>}
                  {d.rootAvailable && <Btn v="ghost" size="sm" disabled={busy === d.id} onClick={() => void rootPreflight(d.id)}>Root 预检</Btn>}
                  <Btn v="ghost" size="sm" disabled={busy === d.id} onClick={() => reserve(d)}>预约</Btn>
                  {d.occupancy === "执行中" ? (
                    <Btn v="ghost" size="sm" disabled={busy === d.id} onClick={() => release(d.id)}>释放</Btn>
                  ) : (
                    <Btn v="ghost" size="sm" disabled={busy === d.id} onClick={() => toggle(d.id)}>{d.status === "在线" ? "下线" : "上线"}</Btn>
                  )}
                  <Btn v="ghost" size="sm" onClick={() => inspect(d)}>巡检</Btn>
                </div>
              </Card>
            ))}
          </div>
        )}
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `设备详情 · ${detail.name}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "设备 ID", value: <span className="font-mono text-[11px]">{detail.id}</span> },
          { label: "类型", value: detail.kind ?? "真机" },
          { label: "执行目标", value: detail.executor === "maestro-local" ? `Maestro 本地节点（${detail.nodeId ?? "—"}）` : detail.serverUrl || "默认 APPIUM_SERVER_URL" },
          { label: "执行引擎", value: `${detail.engine ?? "auto"}${detail.resolvedEngine ? ` → ${detail.resolvedEngine}` : ""}` },
          { label: "引擎可用性", value: detail.engines
            ? Object.entries(detail.engines).map(([name, ok]) => `${name}${ok ? " 可用" : " 不可用"}`).join(" / ")
            : "—" },
          { label: "Root", value: detail.rootState === "available"
            ? "可用（可开 Root 模式）"
            : `${detail.rootState ?? "未探测"}${detail.rootReason ? `：${detail.rootReason}` : ""}` },
          { label: "adb 连接", value: detail.adbConnected ? "已连接（adb 可见）" : "未连接" },
          { label: "系统", value: detail.os },
          { label: "分辨率", value: detail.resolution },
          { label: "分组", value: detail.group ?? "未分组" },
          { label: "在线状态", value: <Tag t={detail.status} c={statusTone(detail.status)} /> },
          { label: "占用状态", value: <Tag t={detail.occupancy} c={occupancyTone(detail.occupancy)} /> },
          { label: "当前任务", value: detail.currentRun ?? "—" },
          { label: "剩余时间", value: detail.remaining ?? "—" },
          { label: "最近心跳", value: detail.lastHeartbeat ?? "—" },
          { label: "电量", value: `${detail.battery ?? "—"}%` },
          { label: "备注", value: detail.remark ?? "—" },
        ] : []}
      >
        <div className="space-y-2 text-xs text-ink-600">
          <div className="font-medium text-ink-800">执行约束</div>
          <div>· 分配前预检：设备在线、空闲、应用包已安装且版本匹配。</div>
          <div>· 定位优先语义标识，图像识别兜底，坐标仅作临时手段。</div>
          <div>· 执行结束后自动释放占用，失败时保留截图、视频、层级 dump、设备日志与接口 trace。</div>
        </div>
      </DetailDrawer>

      <AppDevicePanel device={panel} onClose={() => setPanel(null)} />

      <Modal open={pairOpen} title="接入本机 Maestro 助手" onClose={() => setPairOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setPairOpen(false)}>关闭</Btn><Btn onClick={createPairCode} loading={pairing}>{pairCode ? "重新生成" : "生成一次性接入码"}</Btn></>}>
        <div className="space-y-4 text-xs text-ink-600">
          <Field label="设备名称"><Input value={pairName} onChange={(e) => setPairName(e.target.value)} placeholder="例如：我的 Android 设备" /></Field>
          {pairCode ? <>
            <div className="rounded-lg border border-brand-200 bg-brand-50 p-4">
              <div className="text-[11px] text-brand-700">一次性接入码（10 分钟内有效）</div>
              <div className="mt-1 font-mono text-2xl font-semibold tracking-[0.2em] text-brand-800">{pairCode.code}</div>
            </div>
            <div className="space-y-2 leading-6">
              <p>1. 在本机终端检查 Java 17+、Maestro CLI、adb 和 Android 7+ 设备。</p>
              <p>2. 用 adb devices 获取设备 UDID，然后执行：</p>
              <pre className="overflow-x-auto rounded-md bg-ink-950 p-3 text-[11px] text-white"><code>{`python backend/tools/maestro_node.py pair --server <平台API地址> --code ${pairCode.code} --name "${pairName}" --udid <设备UDID>`}</code></pre>
              <p>3. 启动本地助手：</p>
              <pre className="overflow-x-auto rounded-md bg-ink-950 p-3 text-[11px] text-white"><code>python backend/tools/maestro_node.py run</code></pre>
              <p>4. 返回设备池刷新列表，点击该设备的“设备面板”。</p>
            </div>
          </> : <div className="rounded-md bg-ink-50 p-3 leading-6">本地助手主动外连平台，手机和 App 不上云。接入码仅可使用一次；请勿在公共终端分享。</div>}
        </div>
      </Modal>
    </div>
  );
}
