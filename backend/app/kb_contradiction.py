"""知识库矛盾检测（批次 6）。

规则优先：同一知识库内切片两两比对，找主题相近但结论冲突的片段对。
- 数值冲突：同一主题出现不同的上限/下限数值（如「最多 3 张」vs「最多 5 张」）；
- 结论对立：是/否、允许/禁止、支持/不支持 等相反表述；
- 疑似重复：高度相似的两段（内容重复而非矛盾，同样值得清理）。

不做：自动改写文档；LLM 仅作为可选增强（不可用时降级为规则检测并明确标注）。
"""
from __future__ import annotations

import re
import secrets
import time
from typing import Any

from .logic import now_label
from .store import store

CONFLICTS = "kbConflicts"

# 冲突类型
NUMERIC = "数值冲突"
OPPOSITE = "结论对立"
DUPLICATE = "疑似重复"

_PAIRS = [
    ("允许", "禁止"), ("允许", "不允许"), ("可以", "不可以"), ("可以", "不可"),
    ("支持", "不支持"), ("可用", "不可用"), ("能", "不能"), ("能", "无法"),
    ("是", "不是"), ("需要", "不需要"), ("必须", "无需"), ("应当", "无需"),
]
_LIMIT = re.compile(r"(最多|至少|不超过|不少于|上限|下限)[^\d]{0,6}(\d+)")


def _bigrams(text: str) -> set[str]:
    clean = re.sub(r"\s+", "", text)
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _similarity(a: str, b: str) -> float:
    sa, sb = _bigrams(a), _bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _numeric_limits(text: str) -> dict[str, int]:
    return {m.group(1): int(m.group(2)) for m in _LIMIT.finditer(text)}


def _opposite_pairs(a: str, b: str) -> list[str]:
    found = []
    for x, y in _PAIRS:
        if (x in a and y in b) or (y in a and x in b):
            found.append(f"{x} / {y}")
    return found


def detect(pid: str, kb_id: str, threshold: float = 0.35, max_pairs: int = 20000) -> list[dict[str, Any]]:
    """规则检测：返回冲突候选（未落库）。

    性能：真实知识库动辄上千切片，两两比对是 O(n²)。因此
    - 数值冲突 / 结论对立 走倒排索引，只在同关键词/反义关键词的切片间比较（精确且接近线性）；
    - 疑似重复需要相似度，做长度预筛 + 比较次数上限（max_pairs），超出时标注截断。
    """
    chunks = [c for c in store.all("kbChunks", pid) if not kb_id or c.get("kbId") == kb_id]
    # kbDocs 的展示名在 filename 字段（name 可能为空）
    docs = {d["id"]: {"name": d.get("filename") or d.get("name") or d["id"]} for d in store.all("kbDocs", pid)}

    # 预处理：每段只算一次 bigram，并建立关键词倒排
    prepared = []
    limit_index: dict[str, list[int]] = {}
    pair_index: dict[str, list[int]] = {w: [] for pair in _PAIRS for w in pair}
    for idx, chunk in enumerate(chunks):
        content = chunk.get("content", "") or ""
        if not content.strip():
            continue
        grams = _bigrams(content)
        prepared.append({"chunk": chunk, "content": content, "grams": grams})
        for key in _numeric_limits(content):
            limit_index.setdefault(key, []).append(len(prepared) - 1)
        for word in pair_index:
            if word in content:
                pair_index[word].append(len(prepared) - 1)

    seen: set[tuple[int, int]] = set()
    results: list[dict[str, Any]] = []
    truncated = False

    def _emit(i: int, j: int, kind: str, reason: str, sim: float) -> None:
        a, b = sorted((i, j))
        if (a, b) in seen:
            return
        seen.add((a, b))
        left, right = prepared[i], prepared[j]
        results.append({
            "left": {"docId": left["chunk"].get("docId"),
                     "doc": docs.get(left["chunk"].get("docId"), {}).get("name", ""),
                     "chunkIndex": left["chunk"].get("index"), "content": left["content"][:400]},
            "right": {"docId": right["chunk"].get("docId"),
                      "doc": docs.get(right["chunk"].get("docId"), {}).get("name", ""),
                      "chunkIndex": right["chunk"].get("index"), "content": right["content"][:400]},
            "kind": kind,
            "reason": reason,
            "similarity": round(sim, 3),
        })

    def _sim(i: int, j: int) -> float:
        a, b = prepared[i]["grams"], prepared[j]["grams"]
        if not a or not b:
            return 0.0
        return len(a & b) / len(a | b)

    def _topic_overlap(i: int, j: int) -> int:
        """主题重叠：共同 bigram 数。矛盾表述常换用词，不能用全文相似度卡阈值，
        但同一主题一定共享若干词（如「优惠券/叠加/金额」）。"""
        return len(prepared[i]["grams"] & prepared[j]["grams"])

    # 1) 数值冲突：同一「最多/至少…」关键词下数值不同
    for key, indexes in limit_index.items():
        for x in range(len(indexes)):
            for y in range(x + 1, len(indexes)):
                i, j = indexes[x], indexes[y]
                la = _numeric_limits(prepared[i]["content"]).get(key)
                lb = _numeric_limits(prepared[j]["content"]).get(key)
                if la is not None and lb is not None and la != lb:
                    if key in prepared[i]["content"] and key in prepared[j]["content"] \
                            and _topic_overlap(i, j) >= 3:
                        _emit(i, j, NUMERIC, f"{key}：{la} vs {lb}", _sim(i, j))

    # 2) 结论对立：反义关键词各在一侧
    for x_word, y_word in _PAIRS:
        for i in pair_index[x_word]:
            for j in pair_index[y_word]:
                if i == j:  # 同一段内同时出现正反表述不算矛盾
                    continue
                if _topic_overlap(i, j) >= 5:
                    _emit(i, j, OPPOSITE, f"{x_word} / {y_word}", _sim(i, j))

    # 3) 疑似重复：长度相近的段间算相似度（有上限，避免超大库拖垮）
    comparisons = 0
    for i in range(len(prepared)):
        li = len(prepared[i]["content"])
        for j in range(i + 1, len(prepared)):
            lj = len(prepared[j]["content"])
            if min(li, lj) / max(li, lj, 1) < 0.6:  # 长度差太大，不可能重复
                continue
            comparisons += 1
            if comparisons > max_pairs:
                truncated = True
                break
            sim = _sim(i, j)
            if sim >= 0.9:
                _emit(i, j, DUPLICATE, f"相似度 {sim:.2f}", sim)
        if truncated:
            break

    for item in results:
        item["truncated"] = truncated
    return results


def _pair_key(candidate: dict[str, Any]) -> str:
    parts = sorted([
        f"{candidate['left']['docId']}#{candidate['left']['chunkIndex']}",
        f"{candidate['right']['docId']}#{candidate['right']['chunkIndex']}",
    ])
    return "|".join(parts)


def run_detection(pid: str, kb_id: str, mode: str = "rules") -> dict[str, Any]:
    """执行检测并落库：已忽略的片段对不再重复提示；同对已存在的保留原状态。"""
    candidates = detect(pid, kb_id)
    existing = {c.get("key"): c for c in store.all(CONFLICTS, pid) if c.get("kbId") == kb_id}
    created = updated = ignored = 0
    for cand in candidates:
        key = _pair_key(cand)
        prior = existing.get(key)
        if prior and prior.get("status") == "已忽略":
            ignored += 1
            continue
        if prior:
            prior.update({"kind": cand["kind"], "reason": cand["reason"], "similarity": cand["similarity"],
                          "left": cand["left"], "right": cand["right"], "lastSeenAt": now_label()})
            store.put(CONFLICTS, prior["id"], prior)
            updated += 1
            continue
        record = {
            "id": f"CF-{secrets.token_hex(5)}",
            "projectId": pid,
            "kbId": kb_id,
            "key": key,
            "kind": cand["kind"],
            "reason": cand["reason"],
            "similarity": cand["similarity"],
            "left": cand["left"],
            "right": cand["right"],
            "status": "待确认",
            "mode": mode,
            "createdAt": now_label(),
            "createdAtEpoch": time.time(),
            "handledBy": "",
        }
        store.put(CONFLICTS, record["id"], record)
        created += 1
    return {"created": created, "updated": updated, "ignoredSkipped": ignored, "mode": mode,
            "scanned": len(candidates)}


def list_conflicts(pid: str, kb_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    items = store.all(CONFLICTS, pid)
    if kb_id:
        items = [c for c in items if c.get("kbId") == kb_id]
    if status:
        items = [c for c in items if c.get("status") == status]
    return list(reversed(sorted(items, key=lambda c: c.get("createdAtEpoch") or 0)))


def handle(pid: str, conflict_id: str, action: str, operator: str) -> dict[str, Any]:
    from fastapi import HTTPException

    record = store.get(CONFLICTS, conflict_id, pid)
    if not record:
        raise HTTPException(404, "冲突项不存在")
    if action not in ("confirm", "ignore"):
        raise HTTPException(400, "操作必须是 confirm 或 ignore")
    record.update({"status": "已确认" if action == "confirm" else "已忽略",
                   "handledBy": operator, "handledAt": now_label()})
    store.put(CONFLICTS, conflict_id, record)
    return record
