"""工程类型探测：判定仓库属于 backend / web / h5 / mp(小程序) / app。

只做「有证据才判定」的启发式：探测不到的端不生成对应用例（不做硬凑）。
证据全部来自仓库文件（pom.xml、package.json、project.config.json 等）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .store import store


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:  # noqa: BLE001
        return {}


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""


def _backend_hint(root: Path) -> bool:
    """根目录是后端工程，或 monorepo 的 backend/ 子目录是后端工程。"""
    markers = ("pom.xml", "build.gradle", "requirements.txt", "pyproject.toml",
               "manage.py", "go.mod", "Cargo.toml")
    if any((root / m).exists() for m in markers):
        return True
    if (root / "src" / "main" / "java").is_dir():
        return True
    # monorepo：backend / server / api 子目录里带后端标记
    for sub in ("backend", "server", "api", "service"):
        d = root / sub
        if not d.is_dir():
            continue
        if any((d / m).exists() for m in markers):
            return True
        if (d / "app").is_dir() and any((d / "app").glob("*.py")):
            return True
    return False


def detect(repo_path: str) -> list[str]:
    """返回平台列表，如 ['backend'] / ['web'] / ['h5'] / ['mp'] / ['app']。

    支持 monorepo：前后端同仓时（如根有 package.json、backend/ 有 requirements.txt），
    同时返回 backend 与 web。
    """
    root = Path(repo_path)
    if not root.is_dir():
        return []
    platforms: list[str] = []

    # ---- backend：Maven / Gradle / Python / Go / Rust 工程（含 monorepo 子目录）
    if _backend_hint(root):
        platforms.append("backend")

    # ---- 前端工程
    pkg = _read_json(root / "package.json")
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    manifest = _read_text(root / "manifest.json")
    index_html = _read_text(root / "index.html").lower()

    # 小程序：微信开发者工程 / uni-app mp-weixin 构建目标
    is_mp = (
        (root / "project.config.json").exists()
        or ((root / "app.json").exists() and (root / "app.wxss").exists())
        or "mp-weixin" in manifest
        or "miniprogram-api-typings" in deps
    )
    if is_mp:
        platforms.append("mp")

    # App：uni-app app-plus / React Native / Flutter / 原生 Android
    is_app = (
        (root / "pubspec.yaml").exists()
        or "react-native" in deps
        or (root / "android" / "build.gradle").exists()
        or "app-plus" in manifest
    )
    if is_app:
        platforms.append("app")

    # web / h5：有前端框架或入口页
    is_front = bool(deps.keys() & {"vue", "react", "react-dom"}) or (root / "index.html").exists()
    if is_front and not is_mp:
        name = root.name.lower()
        # 移动端判定：目录名语义 / 移动端 UI 库（viewport meta 太普遍，不作依据）
        mobile_hint = any(k in name for k in ("h5", "mall", "mobile")) or "vant" in deps
        # 有 app 构建目标但同时在 Web 上可运行（uni-app）时，也归类为 h5 以供 Web UI 自动化
        platforms.append("h5" if mobile_hint else "web")

    seen: set[str] = set()
    return [p for p in platforms if not (p in seen or seen.add(p))]


def detect_project(pid: str) -> dict[str, Any]:
    """项目级探测：遍历已登记且已就绪的仓库，返回 {platforms, byRepo, caseTypes}。"""
    by_repo: list[dict[str, Any]] = []
    all_platforms: set[str] = set()
    for r in store.all("repos", pid):
        if r.get("status") != "已就绪" or not r.get("path"):
            continue
        plats = detect(str(r["path"]))
        by_repo.append({"repoId": r["id"], "name": r.get("name", ""),
                        "role": r.get("role", ""), "system": r.get("system", ""),
                        "path": r.get("path"), "platforms": plats})
        all_platforms.update(plats)
        if r.get("platforms") != plats:  # 回写仓库记录（仓库接入/图谱可展示）
            r["platforms"] = plats
            store.put("repos", r["id"], r)
    order = ["backend", "web", "h5", "mp", "app"]
    platforms = [p for p in order if p in all_platforms]
    return {"platforms": platforms, "byRepo": by_repo, "caseTypes": case_types_for(platforms)}


def case_types_for(platforms: list[str]) -> list[str]:
    """平台 → 可生成的用例类型（不存在的端不生成）。"""
    types = ["functional"]
    if "backend" in platforms:
        types += ["api", "unit"]
    if "web" in platforms or "h5" in platforms:
        types.append("ui")
    if "mp" in platforms:
        types.append("mp")
    if "app" in platforms:
        types.append("app")
    return types
