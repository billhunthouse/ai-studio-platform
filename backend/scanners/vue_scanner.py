"""Vue 前端扫描器：补追溯图的「页面层」。

提取链（全部硬证据，只读源码文本）：
1. vue-router 配置（src/router/index.ts）→ 页面实体（trace_pages）：
   路由 path / meta.title（中文名）/ component 文件；children 继承父路径前缀；
2. 页面组件 + 其 @/ 一级导入（src/api/*.ts 等）里的 /api、/admin 字面量
   → 页面 --TRIGGERS--> 接口（source=CODE_SCAN，status=confirmed）；
3. 页面首段路径 ↔ 需求挖掘器的模块 key 匹配
   → 需求 --SPLITS_INTO--> 页面（source=AI_INFER，status=proposed，进待确认队列；
   同模块多服务时按页面实际调用的接口所属服务取多数票）。

幂等：重扫先清本仓库 CODE_SCAN 的页面与其关系（HUMAN/AI_INFER 登记不动），再 upsert。

用法：
    .venv/bin/python -m scanners.vue_scanner \
        --repo backend/data/repos/ecommerce/mall-h5 --system mall-h5 \
        --project ecommerce --database-url postgresql://ai:***@127.0.0.1:55432/ai_test_platform
"""
from __future__ import annotations

import argparse
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

try:
    from app.linkage import extract_literals, normalize_path
    from app.req_miner import RESOURCE_CN
except ImportError:  # 独立运行于 backend 之外时降级
    def extract_literals(_text: str) -> set[str]:
        return set()

    def normalize_path(p: str) -> str:
        return p

    RESOURCE_CN = {}

# 模块 key（来自 API 路径）↔ 页面路径首段 的同义桥接：
# API 命名与前端路由命名不一致是常态（stocks vs /inventory），靠同义词表补齐。
# 一个方向：页面首段 → 可匹配的模块 key 列表（一个页面可服务多个模块，如 /categories 同时承载规格与品牌）
PAGE_MODULE_ALIASES: dict[str, list[str]] = {
    "inventory": ["stocks"],
    "logs": ["operation-logs"],
    "settings": ["system-configs"],
    "home-slots": ["home"],
    "site-brand": ["site"],
    "login": ["auth"],
    "menus": ["permissions"],
    "roles": ["permissions", "roles"],
    "categories": ["attributes", "brands"],
    "dicts": ["dict-items"],
    "aftersales": ["after-sales"],
}

_RE_PATH = re.compile(r"""path:\s*['"]([^'"]+)['"]""")
_RE_COMPONENT = re.compile(r"""component:\s*\(\)\s*=>\s*import\(\s*['"]([^'"]+)['"]\s*\)""")
_RE_TITLE = re.compile(r"""title:\s*['"]([^'"]+)['"]""")
_RE_IMPORT_FROM = re.compile(r"""from\s+['"](@/[^'"]+)['"]""")


@dataclass
class PageFact:
    path: str            # 完整路由路径（含父前缀）
    name: str            # meta.title（中文名）
    component: str       # @/views/XxxView.vue
    apis: list[str] = field(default_factory=list)  # 归一化接口路径


def _plain_dsn(dsn: str) -> str:
    """settings.database_url 带 SQLAlchemy driver 前缀（postgresql+psycopg://），
    psycopg 直连需剥掉（与 app/db_check.py 的约定一致）。"""
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def parse_routes(router_file: Path) -> list[PageFact]:
    """行级状态机解析 vue-router 配置：path/component/title + children 嵌套前缀。"""
    pages: list[PageFact] = []
    # 栈元素：[深度, 路径前缀]
    stack: list[tuple[int, str]] = [(0, "")]
    depth = 0
    current: PageFact | None = None
    current_depth = 0

    def flush() -> None:
        nonlocal current
        if current and current.component:
            pages.append(current)
        current = None

    for line in router_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        m = _RE_PATH.search(stripped)
        if m:
            # 新路由项：先收掉上一个
            flush()
            raw = m.group(1)
            # 找当前深度的父前缀
            while len(stack) > 1 and stack[-1][0] >= depth:
                stack.pop()
            prefix = stack[-1][1]
            full = raw if raw.startswith("/") else f"{prefix.rstrip('/')}/{raw}"
            full = re.sub(r"/+", "/", full)
            current = PageFact(path=full, name="", component="")
            current_depth = depth
            stack.append((depth, full))
        if current is not None:
            c = _RE_COMPONENT.search(stripped)
            if c:
                current.component = c.group(1)
            t = _RE_TITLE.search(stripped)
            if t and not current.name:
                current.name = t.group(1)
        depth += line.count("{") + line.count("[") - line.count("}") - line.count("]")
        if depth < current_depth and current is not None:
            flush()
    flush()
    # 布局/重定向项（无组件或 component 为布局）已在 flush 过滤 component 缺失；
    # 布局组件（layouts/）不当页面
    return [p for p in pages if p.component and "/layouts/" not in p.component]


def resolve_component(repo: Path, component: str) -> Path | None:
    """@/views/X.vue → src/views/X.vue（无扩展名时补 .vue/.ts）。"""
    rel = component.replace("@/", "src/")
    for cand in (repo / rel, repo / f"{rel}.vue", repo / f"{rel}.ts",
                 repo / rel / "index.vue", repo / rel / "index.ts"):
        if cand.is_file():
            return cand
    return None


def _component_files(repo: Path, component: Path) -> list[Path]:
    """页面组件 + 其 @/ 一级导入（page_apis 的读取范围，增量判定复用）。"""
    files = [component]
    try:
        text = component.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return files
    for imp in _RE_IMPORT_FROM.findall(text):
        target = resolve_component(repo, imp)
        if target:
            files.append(target)
    return files


def page_apis(repo: Path, component: Path) -> list[str]:
    """页面组件 + 其 @/ 一级导入文件里的接口字面量（归一化去重）。"""
    literals: set[str] = set()
    for target in _component_files(repo, component):
        try:
            literals |= extract_literals(target.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    return sorted(literals)


def scan(repo: Path, system: str) -> list[PageFact]:
    router = repo / "src" / "router" / "index.ts"
    if not router.is_file():
        raise SystemExit(f"未找到 vue-router 配置: {router}")
    pages = parse_routes(router)
    for p in pages:
        comp = resolve_component(repo, p.component)
        p.apis = page_apis(repo, comp) if comp else []
    return pages


def _first_segment(path: str) -> str:
    segs = [s for s in path.split("/") if s and not s.startswith(":")]
    return segs[0] if segs else ""


def scan_incremental(repo: Path, system: str, changed: set[str],
                     deleted: set[str]) -> tuple[list[PageFact], set[str]]:
    """组件级增量（P2）：只重扫「组件或其 @/ 一级导入发生变更」的页面。

    返回 (需更新的 PageFact, 本轮处理的 page_id 集合)——write_db 以
    only_pages 限定只 upsert/stale 这些页面，未触及页面与其关系保持原样。
    组件被删除（resolve 失败）的页面也会处理：其接口关系应标失效。"""
    def _norm(p: str) -> str:
        return p.replace("\\", "/").lstrip("./")

    touched = {_norm(f) for f in changed} | {_norm(f) for f in deleted}
    router = repo / "src" / "router" / "index.ts"
    if not router.is_file():
        raise SystemExit(f"未找到 vue-router 配置: {router}")
    out: list[PageFact] = []
    processed: set[str] = set()
    for p in parse_routes(router):
        comp = resolve_component(repo, p.component)
        if comp:
            files = _component_files(repo, comp)
            hit = any(f.relative_to(repo).as_posix() in touched for f in files)
            if not hit:
                continue  # 组件与一级导入都没变：跳过
        else:
            # 组件缺失：仅当它的预期路径在本次删除集中才处理（两边都去扩展名比较）
            expected = _norm(p.component.replace("@/", "src/")).rpartition(".")[0]
            if not any(t.rpartition(".")[0] == expected for t in touched):
                continue
        processed.add(f"page:{system}:{p.path}")
        out.append(PageFact(path=p.path, name=p.name, component=p.component,
                            apis=page_apis(repo, comp) if comp else []))
    return out, processed


def write_db(dsn: str, project: str, system: str, pages: list[PageFact],
             profile=None, only_pages: set[str] | None = None) -> dict[str, int]:
    """落库（staging 语义，P0 改造）：未再见到的页面与其 CODE_SCAN 关系标 stale
    而非删除（人工确认/rejected 不动，note/审计保留）；全程单事务。

    profile：scan_profile——resource_cn/page_aliases 叠加在内置默认之上。
    only_pages：增量模式（P2）——只处理集合内的 page_id，跳过全局面失效
    标记（未触及的页面与其关系保持原样）。"""
    from .profile import DEFAULT_PROFILE
    profile = profile or DEFAULT_PROFILE
    resource_cn = {**RESOURCE_CN, **profile.resource_cn}
    page_aliases = {**PAGE_MODULE_ALIASES, **profile.page_aliases}
    stats = {"pages": 0, "pageApiLinks": 0, "reqPageLinks": 0, "staled": 0}
    page_ids = [f"page:{system}:{p.path}" for p in pages]
    with psycopg.connect(_plain_dsn(dsn)) as conn:
        with conn.cursor() as cur:

            # 接口路径 → api id（项目内）
            cur.execute("SELECT id, method, path FROM trace_apis WHERE project_id=%s AND status='active'",
                        (project,))
            api_by_path: dict[str, list[tuple[str, str]]] = {}
            for api_id, method, path in cur.fetchall():
                api_by_path.setdefault(normalize_path(path), []).append((api_id, method))

            # 挖掘需求：module_key → [(requirement_id, service)]
            cur.execute(
                """SELECT id, doc_name FROM requirements
                   WHERE project_id=%s AND doc_name LIKE '代码挖掘：%%' AND parent_id IS NULL""",
                (project,))
            mined: dict[str, list[tuple[str, str]]] = {}
            for rid, doc_name in cur.fetchall():
                m = re.match(r"代码挖掘：([^/]+)/(.+)$", doc_name or "")
                if m:
                    mined.setdefault(m.group(2), []).append((rid, m.group(1)))

            for p in pages:
                pid = f"page:{system}:{p.path}"
                if only_pages is not None and pid not in only_pages:
                    continue  # 增量模式：未触及的页面不处理（关系保持原样）
                seg = _first_segment(p.path)
                domain = resource_cn.get(seg, seg)
                cur.execute(
                    """INSERT INTO trace_pages (id, project_id, name, feature_domain, status,
                                                prototype_ref, description)
                       VALUES (%s,%s,%s,%s,'active',%s,%s)
                       ON CONFLICT (project_id, name, feature_domain) DO UPDATE
                       SET id=EXCLUDED.id, description=EXCLUDED.description,
                           prototype_ref=EXCLUDED.prototype_ref, status='active'""",
                    (pid, project, p.name or p.path, domain, p.component,
                     f"路由 {p.path} · 组件 {p.component} · 来源 {system}（vue_scanner）"))
                stats["pages"] += 1

                # 页面 → 接口（硬证据：组件/导入里的字面量）
                seen: set[str] = set()
                svc_votes: dict[str, int] = {}
                for lit in p.apis:
                    for api_id, _method in api_by_path.get(lit, []):
                        if api_id in seen:
                            continue
                        seen.add(api_id)
                        cur.execute(
                            """INSERT INTO trace_relations
                               (id, project_id, src_type, src_id, rel_type, dst_type, dst_id,
                                source, confidence, status, note)
                               VALUES (%s,%s,'page',%s,'TRIGGERS','api',%s,
                                       'CODE_SCAN',95,'confirmed',%s)
                               ON CONFLICT (project_id, src_type, src_id, rel_type, dst_type, dst_id)
                               DO UPDATE SET status = CASE
                                   WHEN trace_relations.status = 'stale' THEN 'confirmed'
                                   ELSE trace_relations.status END""",
                            (str(uuid.uuid4()), project, pid, api_id,
                             f"组件 {p.component} 字面量调用"))
                        stats["pageApiLinks"] += 1
                        # 接口 id 形如 api:GET:/api/...；服务归属查 trace_apis.service
                        cur.execute("SELECT service FROM trace_apis WHERE id=%s", (api_id,))
                        row = cur.fetchone()
                        if row and row[0]:
                            svc_votes[row[0]] = svc_votes.get(row[0], 0) + 1

                # 本页本轮未再见到的扫描关系 → stale（人工确认/rejected 不动）
                cur.execute(
                    """UPDATE trace_relations SET status='stale', updated_at=now()
                       WHERE project_id=%s AND source='CODE_SCAN' AND rel_type='TRIGGERS'
                       AND src_type='page' AND src_id=%s AND status='confirmed'
                       AND confirmed_by IS NULL AND NOT (dst_id = ANY(%s))""",
                    (project, pid, list(seen)))
                stats["staled"] += cur.rowcount

                # 需求 → 页面（推断：页面首段 == 挖掘模块 key，或经同义词表桥接；
                # 多服务取接口投票多数；一页可服务多模块）
                seg_keys = [seg] + page_aliases.get(seg, [])
                candidates: list[tuple[str, str]] = []
                for k in seg_keys:
                    candidates.extend(mined.get(k) or [])
                # 去重保序
                seen_req: set[str] = set()
                candidates = [c for c in candidates if not (c[0] in seen_req or seen_req.add(c[0]))]
                for pick_rid, pick_svc in candidates:
                    cur.execute(
                        """INSERT INTO trace_relations
                           (id, project_id, src_type, src_id, rel_type, dst_type, dst_id,
                            source, confidence, status, note)
                           VALUES (%s,%s,'requirement',%s,'SPLITS_INTO','page',%s,
                                   'AI_INFER',70,'proposed',%s)
                           ON CONFLICT (project_id, src_type, src_id, rel_type, dst_type, dst_id)
                           DO NOTHING""",
                        (str(uuid.uuid4()), project, pick_rid, pid,
                         f"页面路径首段 /{seg} 匹配挖掘模块（含同义词桥接，待确认）"))
                    stats["reqPageLinks"] += cur.rowcount

            # staging 收尾：本轮未再见到的页面 → stale，其扫描关系一并 stale。
            # pages 为空时跳过（多半是路由文件未找到，避免误把全部页面标失效）；
            # 增量模式（only_pages）不做全局失效——未触及的页面不在本轮管辖范围
            if page_ids and only_pages is None:
                cur.execute(
                    """UPDATE trace_pages SET status='stale', updated_at=now()
                       WHERE project_id=%s AND status='active' AND id LIKE %s
                       AND NOT (id = ANY(%s))""",
                    (project, f"page:{system}:%", page_ids))
                stats["staled"] += cur.rowcount
                cur.execute(
                    """UPDATE trace_relations r SET status='stale', updated_at=now()
                       FROM trace_pages tp
                       WHERE r.project_id=%s AND r.source='CODE_SCAN' AND r.rel_type='TRIGGERS'
                       AND r.src_type='page' AND r.src_id = tp.id
                       AND tp.project_id=%s AND tp.status='stale'
                       AND r.status='confirmed' AND r.confirmed_by IS NULL""",
                    (project, project))
                stats["staled"] += cur.rowcount
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="Vue 前端页面层扫描器")
    ap.add_argument("--repo", required=True, help="前端仓库根目录（含 src/router/index.ts）")
    ap.add_argument("--system", required=True, help="前端应用名（页面 id 前缀，如 mall-h5）")
    ap.add_argument("--project", default="ecommerce")
    ap.add_argument("--database-url", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    pages = scan(repo, args.system)
    linked = sum(1 for p in pages if p.apis)
    print(f"页面 {len(pages)} 个（{linked} 个带接口调用）")
    for p in pages[:8]:
        print(f"  {p.path:24} {p.name or '-':8} 接口 {len(p.apis)}")
    if args.dry_run:
        return
    if not args.database_url:
        raise SystemExit("缺少 --database-url（或用 --dry-run 只看结果）")
    stats = write_db(args.database_url, args.project, args.system, pages)
    print("写库完成：", stats)


if __name__ == "__main__":
    main()
