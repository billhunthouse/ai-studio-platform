"""App 功能扫描器：无后端接口的 App 项目（Flutter / RN / 原生）逆向需求种子。

设计目标（对齐「需求来源多源化」决策 C）：
- 后端项目 → 走 req_miner（接口资产 TraceApi 聚类）；
- App 项目 → 走本模块（从功能模块 / 手测清单 / README / 依赖 逆向功能点清单）。

数据源（按证据强度排序）：
1. docs/manual-test.md —— 手测清单，按「## N. 模块名」分章，每行「操作|预期」即功能点；
2. lib/features/*（或 src/features/* 等）—— 功能模块目录，作为模块名兜底；
3. README.md —— 项目描述、关键约定、已知边界；
4. pubspec.yaml / package.json —— 应用名、版本、依赖。

产物结构与 req_miner.mine 平行：{systems: [{service, modules: [{key, title, features:[{spine,title,evidence}]}]}]}
- 只做只读扫描，不落库、不执行仓库代码；
- 幂等、可独立验证、可兜底（任何源缺失都降级到其余源，最终至少给出「应用骨架」一级模块）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# 手测清单的章节标题：`## 1. 首次启动与引导` / `## 7b2. 内置四级词书`
_SECTION_RE = re.compile(r"^#{1,3}\s+(\d+[a-z0-9]*\.?\s*[^\n#]+)$", re.M)
# 章节标题内的序号前缀，剥离后作模块名：`7b2. 内置四级词书` -> `内置四级词书`
_STRIP_NUM = re.compile(r"^\d+[a-z0-9]*\.?\s*")
# 非功能模块的元章节（已知不覆盖 / 前置 / 说明 等），跳过
_SKIP_TITLES = ("已知不覆盖", "前置", "说明", "概述")

# features 目录名 → 中文模块名的兜底词典（未知目录名回退原英文）
_FEATURE_CN: dict[str, str] = {
    "auth": "注册与登录", "onboarding": "首次启动引导", "shell": "应用骨架",
    "today": "今日学习", "import": "内容导入", "library": "资料库",
    "review": "复习会话", "plan": "学习计划", "stats": "统计",
    "me": "我的", "settings": "设置", "dev": "开发者工具",
    "book": "词书", "wordbook": "词书", "notification": "提醒通知",
}

# 特征文件命中 → 证据行（用于「模块存在但无手测清单」时的兜底）
_FEATURE_DIRS = ("features", "pages", "screens", "views", "modules")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:  # noqa: BLE001
        return {}


def _find_app_root(repo_path: str) -> Path:
    """定位 App 源码根：repo 根或含 pubspec.yaml / package.json 的目录。"""
    root = Path(repo_path)
    if not root.is_dir():
        return root
    # 若根目录直接有 pubspec/package.json，即为根
    if (root / "pubspec.yaml").exists() or (root / "package.json").exists():
        return root
    return root


def _scan_features(root: Path) -> list[dict[str, Any]]:
    """从 lib/features/* 等目录逆向功能模块（兜底源）。"""
    modules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for base in ("lib", "src", "app"):
        base_dir = root / base
        if not base_dir.is_dir():
            continue
        for fdir in _FEATURE_DIRS:
            feat = base_dir / fdir
            if not feat.is_dir():
                continue
            for child in sorted(feat.iterdir()):
                if not child.is_dir() or child.name.startswith(("_", ".")):
                    continue
                key = child.name
                if key in seen:
                    continue
                seen.add(key)
                # 统计 dart/ts/js 文件作为「有实现」的证据
                dart_files = list(child.rglob("*.dart")) or list(child.rglob("*.ts")) \
                    or list(child.rglob("*.tsx")) or list(child.rglob("*.js"))
                modules.append({
                    "key": key,
                    "title": _FEATURE_CN.get(key, key.replace("_", " ").title()),
                    "evidence": f"{base}/{fdir}/{key}（{len(dart_files)} 个源文件）",
                    "source": "features",
                    "features": [],
                })
    return modules


def _scan_manual_test(root: Path) -> list[dict[str, Any]]:
    """从 docs/manual-test.md 逆向「模块 + 功能点」清单（首选源）。"""
    path = root / "docs" / "manual-test.md"
    text = _read_text(path)
    if not text:
        return []
    # 按章节切分：每个 `## N. 标题` 是一块，标题后的表格行是功能点
    modules: list[dict[str, Any]] = []
    # 用 finditer 找所有章节标题位置
    matches = list(_SECTION_RE.finditer(text))
    if not matches:
        return []
    for idx, m in enumerate(matches):
        title = _STRIP_NUM.sub("", m.group(1)).strip()
        if not title or title in _SKIP_TITLES or title.startswith(_SKIP_TITLES):
            continue
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end]
        # 提取功能点：表格行 `| 步骤 | 预期 |` 或 `| 场景 | 预期 |`
        points: list[str] = []
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) < 2:
                continue
            first = cells[0]
            # 跳过表头 / 分隔行 / 前置命令
            if first in ("步骤", "场景", "前置", "---", "") or set(first) <= {"-", ":"}:
                continue
            if first.startswith(("```", "cd ", "export", "flutter", "adb")):
                continue
            points.append(first)
        modules.append({
            "key": _slug(title),
            "title": title,
            "evidence": f"docs/manual-test.md §{m.group(1).strip()}（{len(points)} 个手测项）",
            "source": "manual-test",
            "features": [{"spine": _slug(p), "title": p, "evidence": "manual-test"} for p in points],
        })
    return modules


def _slug(name: str) -> str:
    """中文/英文名 → 稳定 id 脊柱（保留中文，替换空白与特殊符号）。"""
    return re.sub(r"[^\w\u4e00-\u9fff]+", "-", name.strip()).strip("-") or "untitled"


def _norm_title(title: str) -> str:
    """标题归一化（去空白/标点/括号内注），用于 features 与 manual-test 模块去重匹配。"""
    t = re.sub(r"[（(].*?[)）]", "", title)  # 去掉「（重点，Web 无法验证）」等注
    t = re.sub(r"[\s、，。·/]+", "", t)
    return t


def _scan_readme(root: Path) -> dict[str, Any]:
    """README：项目描述 + 关键约定 + 已知边界（作为系统级背景）。"""
    text = _read_text(root / "README.md")
    desc = ""
    if text:
        # 首段（标题行之后第一段非空文本）
        lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
        desc = lines[0][:200] if lines else ""
    return {"description": desc}


def _app_meta(root: Path) -> dict[str, Any]:
    """应用名 / 版本 / 依赖（pubspec.yaml 或 package.json）。"""
    meta: dict[str, Any] = {"name": root.name, "version": "", "deps": []}
    pub = _read_text(root / "pubspec.yaml")
    if pub:
        m = re.search(r"^name:\s*(.+)$", pub, re.M)
        if m:
            meta["name"] = m.group(1).strip()
        m = re.search(r"^version:\s*(.+)$", pub, re.M)
        if m:
            meta["version"] = m.group(1).strip()
        # 仅在 dependencies: / dev_dependencies: 段内抽取依赖键（避免抓到 launcher_icons/fonts 等配置段）
        deps: list[str] = []
        in_deps = False
        for line in pub.splitlines():
            if re.match(r"^[a-zA-Z_]+:\s*$", line):
                in_deps = line.strip().rstrip(":") in ("dependencies", "dev_dependencies")
                continue
            if not in_deps:
                continue
            m = re.match(r"^(\s{2,4})([a-zA-Z0-9_]+):", line)
            if m:
                deps.append(m.group(2))
        meta["deps"] = [d for d in deps if d not in ("dependencies", "dev_dependencies", "flutter", "sdk")]
    else:
        pkg = _read_json(root / "package.json")
        if pkg:
            meta["name"] = pkg.get("name", meta["name"])
            meta["version"] = pkg.get("version", "")
            meta["deps"] = list((pkg.get("dependencies") or {}).keys())
    return meta


def scan(repo_path: str) -> dict[str, Any]:
    """扫描 App 项目，返回「系统 → 模块 → 功能点」草案树（不落库，只读）。"""
    root = _find_app_root(repo_path)
    if not root.is_dir():
        return {"systems": [], "stats": {"modules": 0, "features": 0, "sources": []}}

    manual_modules = _scan_manual_test(root)
    feature_modules = _scan_features(root)
    readme = _scan_readme(root)
    meta = _app_meta(root)

    # 合并：manual-test 优先；features 兜底补充缺失模块。
    # 去重策略：先按 key 精确匹配；再按「标题归一化」匹配（如 features 的「注册与登录」对应 manual-test 的「注册与登录」）。
    merged: dict[str, dict[str, Any]] = {}
    manual_titles: dict[str, str] = {}  # 归一化标题 → module key
    for mod in manual_modules:
        merged[mod["key"]] = mod
        manual_titles[_norm_title(mod["title"])] = mod["key"]
    for mod in feature_modules:
        norm = _norm_title(mod["title"])
        # 标题归一化命中 manual-test 模块 → 跳过（不重复建）
        if norm in manual_titles:
            continue
        if mod["key"] not in merged:
            merged[mod["key"]] = mod

    service = meta["name"] or root.name
    modules = sorted(merged.values(), key=lambda m: m["key"])
    total_features = sum(len(m["features"]) for m in modules)
    sources: list[str] = []
    if manual_modules:
        sources.append("manual-test")
    if feature_modules:
        sources.append("features")
    if readme.get("description"):
        sources.append("readme")

    return {
        "app": {"name": service, "version": meta.get("version", ""),
                "description": readme.get("description", ""), "deps": meta.get("deps", [])},
        "systems": [{"service": service, "modules": modules}],
        "stats": {"modules": len(modules), "features": total_features, "sources": sources},
    }
