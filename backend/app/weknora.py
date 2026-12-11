"""WeKnora 知识源集成。

把已部署的 WeKnora（RAG/Agent/Wiki 知识框架）作为一路外部知识源接入本平台：
- 连接探测 / 列知识库 / 列文档
- 检索（走 WeKnora REST /api/v1/knowledge-search）
- 同步：把 WeKnora 文档正文拉进本平台知识库 store，复用本地召回链路

配置来源（优先级）：请求参数 > 环境变量 > 默认值。
部署地址与账号通过 .env 的 WEKNORA_* 注入，代码里不写死内网地址。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .config import settings
from .store import store


class WeKnoraError(RuntimeError):
    pass


def _config() -> dict[str, str]:
    """配置来自 Settings（pydantic-settings 已读取 backend/.env），环境变量可覆盖。"""
    return {
        "baseUrl": (os.environ.get("WEKNORA_BASE_URL") or settings.weknora_base_url).rstrip("/"),
        "email": os.environ.get("WEKNORA_EMAIL") or settings.weknora_email,
        "password": os.environ.get("WEKNORA_PASSWORD") or settings.weknora_password,
        "apiKey": os.environ.get("WEKNORA_API_KEY") or settings.weknora_api_key,
    }


def _request(
    method: str,
    path: str,
    *,
    token: str = "",
    body: dict[str, Any] | None = None,
    base_url: str | None = None,
    timeout: int = 30,
) -> Any:
    url = (base_url or _config()["baseUrl"]) + path
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        # WeKnora 部署在内网服务器，显式绕过系统代理，避免 502 误判
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace")
        raise WeKnoraError(f"HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise WeKnoraError(f"{type(exc).__name__}: {exc}") from exc


def _login(cfg: dict[str, str] | None = None) -> str:
    cfg = cfg or _config()
    if cfg.get("apiKey"):
        return cfg["apiKey"]
    if not cfg.get("password"):
        raise WeKnoraError("未配置 WEKNORA_PASSWORD 或 WEKNORA_API_KEY")
    data = _request(
        "POST", "/api/v1/auth/login",
        body={"email": cfg["email"], "password": cfg["password"]},
        base_url=cfg["baseUrl"],
    )
    token = data.get("token") or data.get("access_token") or ""
    if not token:
        raise WeKnoraError(f"WeKnora 登录未返回 token: {str(data)[:120]}")
    return token


def _items(data: Any) -> list[dict[str, Any]]:
    """WeKnora 分页响应两种形状：data 直接是数组 / data.items。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        payload = data.get("data")
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("items", "list", "records"):
                if isinstance(payload.get(key), list):
                    return payload[key]
    return []


def status() -> dict[str, Any]:
    """连接探测 + 知识库列表。"""
    cfg = _config()
    started = time.monotonic()
    try:
        token = _login(cfg)
        kbs = _items(_request("GET", "/api/v1/knowledge-bases?page=1&page_size=100", token=token, base_url=cfg["baseUrl"]))
        latency = int((time.monotonic() - started) * 1000)
        return {
            "connected": True,
            "baseUrl": cfg["baseUrl"],
            "latencyMs": latency,
            "knowledgeBases": [
                {"id": str(k.get("id") or ""), "name": k.get("name") or "", "type": k.get("type") or ""}
                for k in kbs
            ],
            "error": "",
        }
    except WeKnoraError as exc:
        return {
            "connected": False, "baseUrl": cfg["baseUrl"], "latencyMs": 0,
            "knowledgeBases": [], "error": str(exc),
        }


def list_documents(kb_id: str, token: str = "", base_url: str | None = None) -> list[dict[str, Any]]:
    token = token or _login()
    docs = _items(_request(
        "GET",
        f"/api/v1/knowledge-bases/{urllib.parse.quote(kb_id)}/knowledge?page=1&page_size=100",
        token=token, base_url=base_url,
    ))
    return [
        {
            "id": str(d.get("id") or ""),
            "title": d.get("title") or d.get("file_name") or "",
            "parseStatus": d.get("parse_status") or "",
            "description": d.get("description") or "",
        }
        for d in docs if d.get("id")
    ]


def fetch_document(doc_id: str, token: str = "", base_url: str | None = None) -> dict[str, Any]:
    """单文档详情，注意端点是 /api/v1/knowledge/{id}（非嵌套路径）。"""
    token = token or _login()
    data = _request("GET", f"/api/v1/knowledge/{urllib.parse.quote(doc_id)}", token=token, base_url=base_url)
    doc = data.get("data") or data if isinstance(data, dict) else {}
    return {
        "title": doc.get("title") or "",
        "body": doc.get("markdown_content") or doc.get("description") or "",
        "parseStatus": doc.get("parse_status") or "",
        "errorMessage": doc.get("error_message") or "",
    }


def search(query: str, top_k: int = 5, kb_id: str = "") -> list[dict[str, Any]]:
    """用 WeKnora 做检索。优先知识搜索 API；失败时回退到本地已同步文档的词面匹配。"""
    cfg = _config()
    try:
        token = _login(cfg)
        # WeKnora v0.9.x 要求至少带一个知识库 ID，先取默认知识库
        if not kb_id:
            kbs = _items(_request(
                "GET", "/api/v1/knowledge-bases?page=1&page_size=100",
                token=token, base_url=cfg["baseUrl"],
            ))
            kb_id = str((kbs[0] or {}).get("id") or "") if kbs else ""
        payload: dict[str, Any] = {"query": query, "top_k": top_k}
        if kb_id:
            payload["knowledge_base_id"] = kb_id
        data = _request(
            "POST", "/api/v1/knowledge-search", token=token,
            body=payload, base_url=cfg["baseUrl"], timeout=60,
        )
        hits = data.get("data") or data if isinstance(data, dict) else []
        if isinstance(hits, dict):
            hits = hits.get("items") or hits.get("results") or []
        results = [
            {
                "title": h.get("title") or h.get("document_title") or "",
                "content": h.get("content") or h.get("text") or "",
                "score": h.get("score") or 0,
                "source": "weknora",
            }
            for h in (hits or [])[:top_k]
        ]
        if results:
            return results
        # WeKnora 未配 embedding 时向量检索为空，落到本地已同步文档的词面召回
        return _local_fallback(query, top_k)
    except WeKnoraError:
        return _local_fallback(query, top_k)


def _local_fallback(query: str, top_k: int) -> list[dict[str, Any]]:
    """本地已同步的 WeKnora 文档做词面召回（无需 embedding）。"""
    cached = [d for d in store.all("kbDocs") if d.get("source") == "weknora"]
    q = query.lower()
    out = []
    for d in cached:
        body = d.get("content") or ""
        title = d.get("title") or ""
        # 二元组 + 整词命中计分，避免单字符误命中过多
        score = 0
        if q in body.lower() or q in title.lower():
            score += 10
        score += sum(1 for i in range(len(q) - 1) if q[i:i + 2] in body.lower())
        if score:
            out.append({
                "title": title,
                "content": body[:500],
                "score": score,
                "source": "weknora-cached",
            })
    return sorted(out, key=lambda x: x["score"], reverse=True)[:top_k]


def sync_into_platform(kb_id: str = "", project_id: str = "") -> dict[str, Any]:
    """把 WeKnora 知识库文档同步进本平台 store（kbDocs），复用本地召回。"""
    cfg = _config()
    token = _login(cfg)
    kbs = _items(_request("GET", "/api/v1/knowledge-bases?page=1&page_size=100", token=token, base_url=cfg["baseUrl"]))
    targets = [k for k in kbs if not kb_id or str(k.get("id")) == kb_id]
    docs_count = 0
    chunks_count = 0
    for kb in targets:
        kb_name = kb.get("name") or ""
        for doc in list_documents(str(kb.get("id") or ""), token, cfg["baseUrl"]):
            detail = fetch_document(doc["id"], token, cfg["baseUrl"])
            body = detail["body"]
            if not body:
                continue
            doc_ref = f"weknora:{doc['id']}"
            store.put("kbDocs", doc_ref, {
                "id": doc_ref,
                "title": f"[{kb_name}] {doc['title']}",
                "content": body,
                "source": "weknora",
                "sourceId": doc["id"],
                "kbId": str(kb.get("id") or ""),
                "projectId": project_id,
                "parseStatus": detail["parseStatus"],
            })
            docs_count += 1
            # 简单按空行切片，复用本平台 kbChunks 结构
            for idx, part in enumerate(p for p in body.split("\n\n") if p.strip()):
                chunk_id = f"{doc_ref}:{idx}"
                store.put("kbChunks", chunk_id, {
                    "id": chunk_id, "docId": doc_ref, "index": idx,
                    "content": part.strip(), "projectId": project_id,
                })
                chunks_count += 1
    return {"docs": docs_count, "chunks": chunks_count, "knowledgeBases": len(targets)}
