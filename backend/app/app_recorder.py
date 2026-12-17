"""设备面板录制：把用户在设备面板上的点击/输入/滑动转成 App IR 草稿（录制→回放闭环）。

录制发生在「设备面板」的实时画面里（前端 panelTouch/panelInput/panelSwipe → 这里 record）。
每次操作时抓一次当前层级，找包含该点的最内层带标识节点（text / content-desc / resource-id），
所以录出来的步骤优先是语义定位，坐标只作兜底；停止后走 `case_from_adb_trace` 编译成
Appium 草稿（默认草稿状态，需人工确认）。
"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Any

from . import app_nodes
from .store import store

COLLECTION = "appRecordings"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def start(pid: str, device_id: str, name: str = "设备面板录制") -> dict[str, Any]:
    rec = {
        "id": f"REC-{int(time.time() * 1000)}", "projectId": pid, "deviceId": device_id,
        "name": name, "status": "录制中", "steps": [], "startedAt": _now_iso(),
    }
    store.put(COLLECTION, rec["id"], rec)
    return rec


def get(pid: str, rec_id: str) -> dict[str, Any] | None:
    return store.get(COLLECTION, rec_id, pid)


def active(pid: str, device_id: str) -> dict[str, Any] | None:
    for rec in store.all(COLLECTION, pid):
        if rec.get("deviceId") == device_id and rec.get("status") == "录制中":
            return rec
    return None


def stop(pid: str, rec_id: str) -> dict[str, Any]:
    rec = get(pid, rec_id)
    if not rec:
        raise ValueError("录制不存在")
    rec["status"] = "已停止"
    rec["stoppedAt"] = _now_iso()
    rec["stepCount"] = len(rec.get("steps") or [])
    store.put(COLLECTION, rec_id, rec)
    return rec


def _parse_bounds(bounds: str) -> tuple[int, int, int, int] | None:
    try:
        a, rest = bounds.split("][")
        x1, y1 = a.strip("[").split(",")
        x2, y2 = rest.strip("]").split(",")
        return int(x1), int(y1), int(x2), int(y2)
    except Exception:  # noqa: BLE001
        return None


def resolve_target(device: dict[str, Any], x: int, y: int) -> dict[str, str]:
    """抓当前层级，找包含点 (x,y) 的最内层带标识节点。失败返回空 dict（录制步骤退化为坐标）。"""
    node_id = str(device.get("nodeId") or "")
    if not node_id:
        return {}
    try:
        cmd = app_nodes.execute(node_id, "hierarchy", {"udid": device.get("udid") or ""}, timeout=20, poll=0.2)
    except Exception:  # noqa: BLE001
        return {}
    xml = (((cmd or {}).get("result") or {}).get("artifacts") or {}).get("hierarchy", {}).get("text") or ""
    if "<hierarchy" not in xml:
        return {}
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return {}
    best: dict[str, str] | None = None
    best_area = 0
    for node in root.iter("node"):
        box = _parse_bounds(node.get("bounds") or "")
        if not box:
            continue
        x1, y1, x2, y2 = box
        if not (x1 <= x <= x2 and y1 <= y <= y2):
            continue
        text = node.get("text") or ""
        desc = node.get("content-desc") or ""
        rid = node.get("resource-id") or ""
        if not (text or desc or rid):
            continue
        area = (x2 - x1) * (y2 - y1)
        if best is None or area <= best_area:
            best = {"text": text, "contentDesc": desc, "resourceId": rid}
            best_area = area
    return best or {}


def record(pid: str, device: dict[str, Any], action: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """面板操作落录制：没有进行中的录制时返回 None（不报错，不影响面板操作本身）。"""
    rec = active(pid, str(device.get("id") or ""))
    if not rec:
        return None
    step: dict[str, Any] = {"action": action, "ts": time.time()}
    if action == "tap":
        x, y = int(payload.get("x") or 0), int(payload.get("y") or 0)
        step.update({"x": x, "y": y})
        step.update(resolve_target(device, x, y))
    elif action == "input":
        x, y = int(payload.get("x") or 0), int(payload.get("y") or 0)
        step.update({"x": x, "y": y, "inputText": str(payload.get("text") or "")})
        step.update(resolve_target(device, x, y))
    elif action == "swipe":
        step.update({
            "x": int(payload.get("fromX") or 0), "y": int(payload.get("fromY") or 0),
            "toX": int(payload.get("toX") or 0), "toY": int(payload.get("toY") or 0),
        })
    else:
        return None
    rec["steps"] = [*(rec.get("steps") or []), step]
    store.put(COLLECTION, rec["id"], rec)
    return rec


def to_case(pid: str, rec_id: str, title: str = "", package: str = "") -> dict[str, Any]:
    """把录制步骤转成 Appium 草稿用例（复用 case_from_adb_trace 的确定性转换）。"""
    from .routers import app_runner

    rec = get(pid, rec_id)
    if not rec:
        raise ValueError("录制不存在")
    raw = rec.get("steps") or []
    if not raw:
        raise ValueError("录制里还没有步骤")
    fields = set(app_runner.AdbTraceStep.model_fields.keys())
    steps = [app_runner.AdbTraceStep(**{k: v for k, v in s.items() if k in fields}) for s in raw]
    pkg = package or str(rec.get("package") or "")
    if not pkg:
        for node in store.all("flowNodes", pid):
            params = node.get("params") or {}
            if params.get("package"):
                pkg = str(params["package"])
                break
    body = app_runner.AdbTraceBody(
        steps=steps, title=title or str(rec.get("name") or "设备面板录制"),
        packageName=pkg, save=True, confirm=False,
    )
    result = app_runner.case_from_adb_trace(body, pid)
    data = result.get("data") or {}
    if data.get("case"):
        rec["caseId"] = data["case"]["id"]
        store.put(COLLECTION, rec_id, rec)
    return data
