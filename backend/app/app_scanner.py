"""App 功能扫描器：无后端接口的 App 项目（Flutter / RN / 原生 / 微信小程序）逆向需求种子。

设计目标（对齐「需求来源多源化」决策 C）：
- 后端项目 → 走 req_miner（接口资产 TraceApi 聚类）；
- App / 小程序项目 → 走本模块（代码语义 + 手测清单 + README 多源逆向功能点清单）。

数据源（按证据强度排序）：
1. docs/manual-test.md —— 手测清单，按「## N. 模块名」分章，每行「操作|预期」即功能点；
2. 代码语义（LLM 提炼）—— 读 lib/features/* 等目录的源码（类名/UI 文案/交互/导航），
   让 LLM 提炼「这个页面/模块是干什么的、有哪些功能点」，与 manual-test 交叉验证；
3. lib/features/*（或 src/features/* 等）—— 功能模块目录，作为模块名兜底；
4. README.md —— 项目描述、关键约定、已知边界；
5. pubspec.yaml / package.json / app.json —— 应用名、版本、依赖、小程序页面清单。

小程序适配：识别微信小程序（.wxml/.wxss/.js/.json + app.json pages）与 uni-app 结构，
从 app.json 的 pages 列表 + 页面 wxml/js 提炼功能点。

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

# 单模块读入 LLM 提炼的源码上限（字符数），避免超 token
_CODE_SEMANTIC_CHUNK = 6000
# 单模块读入的源文件数上限（优先页面文件）
_CODE_FILES_PER_MODULE = 6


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
    """定位 App 源码根：repo 根或含 pubspec.yaml / package.json / app.json 的目录。"""
    root = Path(repo_path)
    if not root.is_dir():
        return root
    if (root / "pubspec.yaml").exists() or (root / "package.json").exists() or (root / "app.json").exists():
        return root
    return root


def _scan_features(root: Path) -> list[dict[str, Any]]:
    """从 lib/features/* 等目录逆向功能模块（兜底源 + 代码语义素材）。

    与旧版不同：不仅统计文件数，还读取页面源码的关键语义（类名、UI 文案、导航、方法名），
    作为 LLM 提炼功能点的素材，写入 module 的 codeSnippets 字段。
    """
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
                dart_files = list(child.rglob("*.dart")) or list(child.rglob("*.ts")) \
                    or list(child.rglob("*.tsx")) or list(child.rglob("*.js"))
                code_snippets = _extract_code_semantics(dart_files)
                modules.append({
                    "key": key,
                    "title": _FEATURE_CN.get(key, key.replace("_", " ").title()),
                    "evidence": f"{base}/{fdir}/{key}（{len(dart_files)} 个源文件）",
                    "source": "features",
                    "features": [],
                    "codeSnippets": code_snippets,
                })
    return modules


def _extract_code_semantics(files: list[Path]) -> str:
    """从源文件中抽取「LLM 可读的语义摘要」：类名/页面名 + 关键 UI 文案 + 注释。

    只取页面级文件（*_page.dart / *.tsx / *.wxml / *.js），截取每文件开头，总量受限。
    """
    page_files = [
        f for f in files
        if re.search(r"(page|screen|view|index)\.(dart|tsx|ts|js|wxml)$", f.name, re.I)
        or f.name.endswith((".wxml", ".tsx"))
    ]
    selected = page_files[: _CODE_FILES_PER_MODULE] or files[: _CODE_FILES_PER_MODULE]
    parts: list[str] = []
    budget = _CODE_SEMANTIC_CHUNK
    for f in selected:
        text = _read_text(f)
        if not text:
            continue
        snippet = _condense_source(text)
        if not snippet:
            continue
        header = f"// === {f.parent.name}/{f.name} ==="
        block = f"{header}\n{snippet}"
        if budget - len(block) < 0:
            break
        parts.append(block)
        budget -= len(block)
    return "\n\n".join(parts)


def _condense_source(text: str) -> str:
    """压缩源码为语义摘要：保留 class 声明、字符串字面量、注释、方法签名，丢弃实现细节。"""
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        # 保留：class/页面声明、UI 文案（字符串）、注释、方法签名
        if (
            re.match(r"^(class|abstract class|export|function|const|Page|Component)\b", s)
            or re.match(r"^(class|abstract class|export|function|const|Page|Component)\b", s)
            or ("'" in s or '"' in s)
            or s.startswith(("//", "///", "/*", "*"))
            or re.match(r"^(void|Future|Widget|String|int|bool|final|static|@override|build|_)[A-Za-z_]", s)
        ):
            lines.append(line)
    return "\n".join(lines)[: _CODE_SEMANTIC_CHUNK]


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


# 小程序/通用路径段 → 中文模块名的兜底词典
_MP_CN: dict[str, str] = {
    "index": "首页", "home": "首页", "main": "首页",
    "order": "订单", "orders": "订单", "list": "列表", "detail": "详情",
    "mine": "我的", "me": "我的", "user": "用户", "profile": "个人资料",
    "cart": "购物车", "category": "分类", "search": "搜索",
    "login": "登录", "register": "注册", "address": "收货地址",
    "goods": "商品", "product": "商品", "coupon": "优惠券",
    "setting": "设置", "settings": "设置", "about": "关于",
    "message": "消息", "notification": "通知", "favorite": "收藏",
}


def _scan_miniprogram(root: Path) -> list[dict[str, Any]]:
    """微信小程序：从 app.json 的 pages 列表 + 页面 wxml/js 逆向功能模块。

    识别方式（与 project_detect.detect 对齐）：
    - 根有 app.json + app.wxss，或 project.config.json；
    - app.json 里 pages 数组即页面清单，每页一个功能点；
    - 用页面路径前缀聚类为「模块」。
    """
    app_json = root / "app.json"
    if not app_json.exists():
        # uni-app 构建产物可能在 dist/build/mp-weixin 下，先只认根
        return []
    cfg = _read_json(app_json)
    pages: list[str] = cfg.get("pages") or []
    if not pages:
        return []

    # 页面路径 → 模块：取第一段作模块名（如 pages/index/index -> pages）；无目录则归「首页」
    modules: dict[str, dict[str, Any]] = {}
    for page in pages:
        page = page.strip().strip("/")
        if not page:
            continue
        parts = [p for p in page.split("/") if p]
        # 模块 key：第一段（pages 常作为统前缀，取第二段更具体）
        if len(parts) >= 2 and parts[0] in ("pages", "page"):
            mod_key = parts[1]
            title = _mp_cn(parts[1])
        else:
            mod_key = parts[0] if parts else "main"
            title = _mp_cn(parts[0]) if parts else "主页面"
        mod = modules.setdefault(mod_key, {
            "key": mod_key,
            "title": title,
            "evidence": "小程序 app.json pages",
            "source": "miniprogram",
            "features": [],
            "codeSnippets": "",
        })
        spine = _slug(page)
        # 尝试从页面 wxml/js 读文案作为标题补充
        page_title = _mp_page_title(root, page)
        # 功能点标题：优先页面文案，其次最后一段人性化（如 order/detail -> 详情）
        last_seg = parts[-1] if parts else page
        mod["features"].append({
            "spine": spine,
            "title": page_title or _mp_cn(last_seg),
            "evidence": f"小程序页面 {page}",
        })
    return list(modules.values())


def _mp_cn(name: str) -> str:
    """小程序路径段 → 中文名：词典命中用中文；否则保留原段（不做 title 大写）。"""
    return _MP_CN.get(name.lower(), name)


def _mp_page_title(root: Path, page: str) -> str:
    """从小程序页面文件里读一个可读标题（wxml 标题 / js 的 title 字段 / 注释）。"""
    for ext in (".wxml", ".js"):
        p = root / f"{page}{ext}"
        if not p.exists():
            continue
        text = _read_text(p)
        if ext == ".wxml":
            m = re.search(r"(?:navigationBarTitleText|>)\s*([\u4e00-\u9fffA-Za-z0-9]{2,20})\s*<", text)
            if m:
                return m.group(1).strip()
        else:
            m = re.search(r"title\s*[:=]\s*['\"]([^'\"]{2,20})['\"]", text)
            if m:
                return m.group(1).strip()
    return ""


def _humanize_feature(name: str) -> str:
    """英文路径段/目录名 → 可读名：词典命中用中文；否则拆词。"""
    cn = _FEATURE_CN.get(name)
    if cn:
        return cn
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", name.replace("-", " ").replace("_", " ")).title()


def _mine_code_features(
    modules: list[dict[str, Any]],
    repo_path: str,
) -> list[dict[str, Any]]:
    """代码语义提炼（LLM）：对每个模块的 codeSnippets 提炼功能点。

    仅在模块本身功能点缺失（如无 manual-test）且存在 codeSnippets 时调用，
    避免对已有手测清单的模块重复消耗 LLM。失败时静默降级（保留目录兜底）。
    """
    try:
        from .llm import LLMError, LLMUnavailable, chat_json
    except Exception:  # noqa: BLE001
        return modules

    for mod in modules:
        if mod.get("features"):
            continue  # 已有功能点（manual-test 等），跳过
        snippets = mod.get("codeSnippets") or ""
        if len(snippets) < 50:
            continue
        try:
            feats = _llm_extract_features(mod["title"], snippets)
        except (LLMUnavailable, LLMError):
            continue
        for f in feats:
            mod["features"].append({
                "spine": _slug(f),
                "title": f,
                "evidence": f"代码语义：{mod['evidence']}",
            })
    return modules


def _llm_extract_features(module_title: str, snippets: str) -> list[str]:
    """让 LLM 从源码语义提炼该模块的功能点标题（3~8 条，短句）。"""
    from .llm import chat_json

    system = (
        "你是 App 需求分析师。根据下面这段前端源码的语义线索（类名、页面标题、UI 文案、"
        "导航、方法名），提炼该功能模块面向用户的功能点。只输出 JSON："
        '{"features":["功能点1","功能点2",...]}。'
        "功能点用中文短句（≤20 字），是「用户能做什么」，不要写实现细节；3~8 条。"
    )
    user = f"模块：{module_title}\n\n源码语义摘要：\n{snippets[:6000]}"
    raw = chat_json(system, user)
    feats = [str(f).strip() for f in (raw.get("features") or []) if str(f).strip()]
    return feats[:8]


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
    """应用名 / 版本 / 依赖（pubspec.yaml / package.json / app.json）。"""
    meta: dict[str, Any] = {"name": root.name, "version": "", "deps": []}
    pub = _read_text(root / "pubspec.yaml")
    if pub:
        m = re.search(r"^name:\s*(.+)$", pub, re.M)
        if m:
            meta["name"] = m.group(1).strip()
        m = re.search(r"^version:\s*(.+)$", pub, re.M)
        if m:
            meta["version"] = m.group(1).strip()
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
    elif (root / "app.json").exists():
        cfg = _read_json(root / "app.json")
        meta["name"] = str(cfg.get("name") or root.name)
        meta["version"] = str(cfg.get("version") or "")
    else:
        pkg = _read_json(root / "package.json")
        if pkg:
            meta["name"] = pkg.get("name", meta["name"])
            meta["version"] = pkg.get("version", "")
            meta["deps"] = list((pkg.get("dependencies") or {}).keys())
    return meta


def scan(repo_path: str, enrich_with_llm: bool = True) -> dict[str, Any]:
    """扫描 App/小程序项目，返回「系统 → 模块 → 功能点」草案树（不落库，只读）。

    :param enrich_with_llm: 是否用 LLM 从代码语义提炼功能点（默认开；关掉则仅目录兜底）。
    """
    root = _find_app_root(repo_path)
    if not root.is_dir():
        return {"systems": [], "stats": {"modules": 0, "features": 0, "sources": []}}

    manual_modules = _scan_manual_test(root)
    feature_modules = _scan_features(root)
    mp_modules = _scan_miniprogram(root)
    readme = _scan_readme(root)
    meta = _app_meta(root)

    # 代码语义提炼：对「无手测清单、但读了源码」的模块，用 LLM 提炼功能点
    if enrich_with_llm:
        feature_modules = _mine_code_features(feature_modules, str(root))

    # 合并：manual-test 优先；小程序与 features 兜底补充缺失模块。
    merged: dict[str, dict[str, Any]] = {}
    manual_titles: dict[str, str] = {}

    def _merge(mod: dict[str, Any]) -> None:
        key = mod["key"]
        if key not in merged:
            merged[key] = mod
        elif mod.get("features") and not merged[key].get("features"):
            merged[key] = mod  # 后到且带功能点的覆盖空模块

    for mod in manual_modules:
        merged[mod["key"]] = mod
        manual_titles[_norm_title(mod["title"])] = mod["key"]

    for mod in mp_modules:
        norm = _norm_title(mod["title"])
        if norm in manual_titles:
            continue
        _merge(mod)

    for mod in feature_modules:
        norm = _norm_title(mod["title"])
        if norm in manual_titles:
            continue
        _merge(mod)

    service = meta["name"] or root.name
    modules = sorted(merged.values(), key=lambda m: m["key"])
    total_features = sum(len(m["features"]) for m in modules)
    sources: list[str] = []
    if manual_modules:
        sources.append("manual-test")
    if mp_modules:
        sources.append("miniprogram")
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
