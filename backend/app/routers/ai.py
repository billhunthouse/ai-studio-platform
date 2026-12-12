from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import task_runner
from ..auth import get_current_user, project_editor_scope, project_scope, project_role
from ..db import get_db
from ..config import settings
from ..kb import delete_chunks, index_text, search
from ..models import User
from ..llm import LLMError, LLMUnavailable, chat_text
from ..llm_config import get_user_config
from ..logic import now_label, uid
from ..parsing import SUPPORTED_EXTENSIONS, extract_text, safe_filename
from ..response import ok
from ..schemas import (
    ChatConfigModel, ChatSend, ConversationCreate, KbCreate, RecallRequest, RenameRequest,
    WorkflowRunRequest, WorkflowSave,
)
from ..store import store
from ..knowledge_transactions import knowledge_transaction

router = APIRouter()
UPLOAD_ROOT = Path(settings.upload_dir).resolve()


def doc_public(doc: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in doc.items() if key != "storedPath"}


def refresh_kb_counts(pid: str, kb_id: str, source=store) -> None:
    kb = source.get("kbs", kb_id, pid)
    if not kb:
        return
    kb["docs"] = len([item for item in source.all("kbDocs", pid) if item.get("kbId") == kb_id])
    kb["chunks"] = len([item for item in source.all("kbChunks", pid) if item.get("kbId") == kb_id])
    kb["updatedAt"] = now_label()
    if kb.get("activeIndexId"):
        kb["vectorStatus"] = "stale"
    source.put("kbs", kb_id, kb)


def must_doc(collection: str, doc_id: str, pid: str, source=store) -> dict[str, Any]:
    item = source.get(collection, doc_id, pid)
    if not item:
        raise HTTPException(404, f"{collection} 不存在: {doc_id}")
    return item


# ---------------- knowledge ----------------
@router.get("/knowledge")
def list_knowledge(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """知识库列表：文档数/切片数按真实数据实时统计（不信任存量字段，避免展示与事实不符）。"""
    docs = store.all("kbDocs", pid)
    chunk_counts: dict[str, int] = {}
    for chunk in store.all("kbChunks", pid):
        kb_id = chunk.get("kbId", "")
        chunk_counts[kb_id] = chunk_counts.get(kb_id, 0) + 1
    rows = []
    for kb in store.all("kbs", pid):
        doc_count = sum(1 for d in docs if d.get("kbId") == kb["id"])
        rows.append({**kb, "docs": doc_count, "chunks": chunk_counts.get(kb["id"], 0)})
    return ok(rows)


@router.post("/knowledge")
def create_knowledge(body: KbCreate, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    kb = {
        "id": uid("KB"), "projectId": pid, **body.model_dump(),
        "docs": 0, "chunks": 0, "status": "已完成", "updatedAt": now_label(),
    }
    store.put("kbs", kb["id"], kb)
    return ok(kb)


@router.delete("/knowledge/{kb_id}")
def delete_knowledge(kb_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    with knowledge_transaction(pid, kb_id) as source:
        must_doc("kbs", kb_id, pid, source)
        source.delete("kbs", kb_id)
        for doc in source.all("kbDocs", pid):
            if doc.get("kbId") == kb_id:
                delete_chunks(source, pid, doc["id"])
                source.delete("kbDocs", doc["id"])
    return ok(None)


@router.get("/knowledge/docs")
def list_kb_docs(kbId: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = store.all("kbDocs", pid)
    if kbId:
        items = [item for item in items if item.get("kbId") == kbId]
    return ok([doc_public(item) for item in items])


@router.post("/knowledge/docs")
async def upload_kb_doc(
    kbId: str = Form(...),
    file: UploadFile = File(...),
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    must_doc("kbs", kbId, pid)
    filename = safe_filename(file.filename or "document")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(400, f"不支持的文件类型：{filename}")
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"文件超过 {settings.max_upload_mb}MB")
    folder = UPLOAD_ROOT / pid / "kb" / kbId
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"{secrets.token_hex(8)}{suffix}"
    stored.write_bytes(content)
    try:
        text = extract_text(stored, filename)
    except Exception as exc:  # noqa: BLE001 - parser failure is returned to the uploader
        stored.unlink(missing_ok=True)
        raise HTTPException(400, f"解析失败：{exc}") from exc
    doc = {
        "id": uid("DOC"),
        "projectId": pid,
        "kbId": kbId,
        "filename": file.filename or filename,
        "size": len(content),
        "mime": file.content_type or "",
        "storedPath": str(stored.relative_to(UPLOAD_ROOT)),
        "parseStatus": "已解析",
        "chunks": 0,
        "uploadedAt": now_label(),
    }
    try:
        with knowledge_transaction(pid, kbId) as source:
            must_doc("kbs", kbId, pid, source)
            doc["chunks"] = index_text(source, pid, kbId, doc["id"], text)
            source.put("kbDocs", doc["id"], doc)
            refresh_kb_counts(pid, kbId, source)
    except Exception:
        stored.unlink(missing_ok=True)
        raise
    return ok(doc_public(doc))


@router.post("/knowledge/docs/{doc_id}/reparse")
def reparse_kb_doc(doc_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    doc = must_doc("kbDocs", doc_id, pid)
    stored_path = doc.get("storedPath")
    if not stored_path:
        raise HTTPException(400, "源文件不存在，请重新上传")
    path = (UPLOAD_ROOT / stored_path).resolve()
    if UPLOAD_ROOT not in path.parents or not path.exists():
        raise HTTPException(400, "源文件已丢失，请重新上传")
    text = extract_text(path, doc["filename"])
    with knowledge_transaction(pid, doc["kbId"]) as source:
        must_doc("kbs", doc["kbId"], pid, source)
        doc = must_doc("kbDocs", doc_id, pid, source)
        doc["chunks"] = index_text(source, pid, doc["kbId"], doc_id, text)
        doc["parseStatus"] = "已解析"
        source.put("kbDocs", doc_id, doc)
        refresh_kb_counts(pid, doc["kbId"], source)
    return ok(doc_public(doc))


@router.delete("/knowledge/docs/{doc_id}")
def delete_kb_doc(doc_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    doc = must_doc("kbDocs", doc_id, pid)
    with knowledge_transaction(pid, doc["kbId"]) as source:
        doc = must_doc("kbDocs", doc_id, pid, source)
        delete_chunks(source, pid, doc_id)
        source.delete("kbDocs", doc_id)
        refresh_kb_counts(pid, doc["kbId"], source)
    return ok(None)


@router.get("/knowledge/docs/{doc_id}/chunks")
def kb_doc_chunks(doc_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = must_doc("kbDocs", doc_id, pid)
    chunks = sorted(
        [item for item in store.all("kbChunks", pid) if item.get("docId") == doc["id"]],
        key=lambda item: item.get("index", 0),
    )
    return ok([{"index": item.get("index", 0), "content": item.get("content", "")} for item in chunks])


@router.post("/knowledge/recall")
def recall(body: RecallRequest, pid: str = Depends(project_scope)) -> dict[str, Any]:
    if body.mode == "hybrid":
        from ..knowledge_search import search as hybrid_search
        try:
            return ok(hybrid_search(pid, body.query, body.topK, getattr(body, "kbId", None), body.rerank))
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(503, "混合检索失败：" + str(exc)[:200]) from exc
    return ok(search(pid, body.query, body.topK, getattr(body, "kbId", None)))


# ---------------- WeKnora 知识源（AI 智能浏览器 / 外部 RAG） ----------------
class WeKnoraSync(BaseModel):
    kbId: str = ""
    projectId: str = ""


@router.get("/weknora/status")
def weknora_status(_: User = Depends(get_current_user)) -> dict[str, Any]:
    from .. import weknora

    return ok(weknora.status())


@router.get("/weknora/knowledge-bases")
def weknora_kbs(_: User = Depends(get_current_user)) -> dict[str, Any]:
    from .. import weknora

    st = weknora.status()
    return ok(st["knowledgeBases"])


@router.post("/weknora/search")
def weknora_search(
    body: RecallRequest,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    from .. import weknora

    return ok(weknora.search(body.query, body.topK, getattr(body, "kbId", None) or ""))


@router.post("/weknora/sync")
def weknora_sync(
    body: WeKnoraSync,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    from .. import weknora

    return ok(weknora.sync_into_platform(body.kbId, body.projectId))


# ---------------- 知识库向量索引（main 引入：租约式任务 + 原子发布） ----------------
@router.post("/knowledge/{kb_id}/index")
def index_knowledge(kb_id: str, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from .. import knowledge_jobs
    return ok(knowledge_jobs.submit(db, pid, kb_id, user.id))


# ---------------- 知识库评测集（批次 6） ----------------
class EvalSetCreate(BaseModel):
    name: str
    kbId: str | None = None


class EvalQuestionCreate(BaseModel):
    question: str
    expectDoc: str = ""
    points: str = ""


class EvalImport(BaseModel):
    text: str


@router.get("/knowledge/evalsets")
def list_evalsets(pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.list_evalsets(pid))


@router.post("/knowledge/evalsets")
def create_evalset(body: EvalSetCreate, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    if not body.name.strip():
        raise HTTPException(400, "评测集名称不能为空")
    return ok(kb_eval.create_evalset(pid, body.name, body.kbId))


@router.delete("/knowledge/evalsets/{evalset_id}")
def delete_evalset(evalset_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    kb_eval.delete_evalset(pid, evalset_id)
    return ok(True)


@router.get("/knowledge/evalsets/{evalset_id}/questions")
def list_eval_questions(evalset_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.list_questions(pid, evalset_id))


@router.post("/knowledge/evalsets/{evalset_id}/questions")
def add_eval_question(evalset_id: str, body: EvalQuestionCreate, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.add_question(pid, evalset_id, body.question, body.expectDoc, body.points))


@router.delete("/knowledge/eval-questions/{question_id}")
def delete_eval_question(question_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    kb_eval.delete_question(pid, question_id)
    return ok(True)


@router.post("/knowledge/evalsets/{evalset_id}/import")
def import_eval_questions(evalset_id: str, body: EvalImport, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.import_questions(pid, evalset_id, body.text))


@router.post("/knowledge/evalsets/{evalset_id}/run")
def run_eval(evalset_id: str, topK: int = 5, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.run_eval(pid, evalset_id, topK))


@router.get("/knowledge/evalsets/{evalset_id}/runs")
def list_eval_runs(evalset_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_eval

    return ok(kb_eval.list_runs(pid, evalset_id))


# ---------------- 矛盾检测（批次 6） ----------------
class ContradictionRun(BaseModel):
    kbId: str
    mode: str = "rules"


class ConflictAction(BaseModel):
    action: str  # confirm / ignore


def _contradiction_executor(task: dict[str, Any], report) -> str:
    from .. import kb_contradiction

    pid = task.get("projectId", "")
    payload = task.get("payload") or {}
    report(10, "读取知识库切片")
    result = kb_contradiction.run_detection(pid, payload.get("kbId", ""), payload.get("mode", "rules"))
    report(90, f"检测完成：新增 {result['created']}、更新 {result['updated']}、跳过已忽略 {result['ignoredSkipped']}")
    return f"扫描 {result['scanned']} 个候选，新增 {result['created']} 条冲突"


task_runner.register("kb_contradiction", _contradiction_executor)


@router.post("/knowledge/contradictions/run")
def run_contradiction(body: ContradictionRun, pid: str = Depends(project_scope),
                      user: User = Depends(get_current_user)) -> dict[str, Any]:
    if not body.kbId:
        raise HTTPException(400, "请选择知识库")
    task = task_runner.dispatch(pid, "知识库矛盾检测", "检测", user.name,
                                kind="kb_contradiction", payload={"kbId": body.kbId, "mode": body.mode})
    return ok(task)


@router.get("/knowledge/contradictions")
def list_contradictions(kbId: str | None = None, status: str | None = None,
                        pid: str = Depends(project_scope)) -> dict[str, Any]:
    from .. import kb_contradiction

    return ok(kb_contradiction.list_conflicts(pid, kbId, status))


@router.post("/knowledge/contradictions/{conflict_id}/handle")
def handle_contradiction(conflict_id: str, body: ConflictAction, pid: str = Depends(project_scope),
                         user: User = Depends(get_current_user)) -> dict[str, Any]:
    from .. import kb_contradiction

    return ok(kb_contradiction.handle(pid, conflict_id, body.action, user.name))


# ---------------- chat ----------------
@router.get("/ai/conversations")
def list_conversations(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("conversations", pid))


@router.post("/ai/conversations")
def create_conversation(body: ConversationCreate, pid: str = Depends(project_scope)) -> dict[str, Any]:
    conversation = {
        "id": uid("CV"), "projectId": pid, "title": body.title, "updatedAt": now_label(), "messages": [],
    }
    store.put("conversations", conversation["id"], conversation)
    return ok(conversation)


@router.patch("/ai/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: str, body: RenameRequest, pid: str = Depends(project_scope)
) -> dict[str, Any]:
    conversation = must_doc("conversations", conversation_id, pid)
    conversation["title"] = body.title
    store.put("conversations", conversation_id, conversation)
    return ok(store.all("conversations", pid))


@router.delete("/ai/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    must_doc("conversations", conversation_id, pid)
    store.delete("conversations", conversation_id)
    return ok(store.all("conversations", pid))


class ConfirmPatch(BaseModel):
    status: str  # submitted / skipped / pending
    parked: bool | None = None


@router.patch("/ai/conversations/{conversation_id}/messages/{message_id}/confirm")
def patch_confirm(
    conversation_id: str,
    message_id: str,
    body: ConfirmPatch,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """更新确认卡状态（提交/跳过/挂起），刷新后可恢复。"""
    if body.status not in ("pending", "submitted", "skipped"):
        raise HTTPException(400, "非法确认卡状态")
    conversation = must_doc("conversations", conversation_id, pid)
    for message in conversation.get("messages", []):
        if message.get("id") == message_id and message.get("confirm"):
            message["confirm"]["status"] = body.status
            if body.parked is not None:
                message["confirm"]["parked"] = body.parked
            store.put("conversations", conversation_id, conversation)
            return ok(message["confirm"])
    raise HTTPException(404, "确认卡不存在")


def _effective_chat_config(pid: str, user_id: str) -> dict[str, Any]:
    """助手实际使用的配置：项目配置覆盖全局配置，用户模型配置优先。"""
    config = dict(store.single("chatConfig", {}) or {})
    config.update(store.get("chatConfigs", pid, pid) or {})
    user_cfg = get_user_config(user_id) or {}
    if user_cfg.get("model"):
        config["model"] = user_cfg["model"]
    return config


@router.get("/ai/config")
def get_chat_config(pid: str = Depends(project_scope), user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(_effective_chat_config(pid, user.id))


@router.put("/ai/config")
def save_chat_config(body: ChatConfigModel, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    store.put("chatConfigs", pid, {"projectId": pid, **body.model_dump()})
    return ok(body.model_dump())


@router.post("/ai/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str,
    body: ChatSend,
    pid: str = Depends(project_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conversation = store.get("conversations", conversation_id, pid)
    if not conversation:
        conversation = {
            "id": uid("CV"), "projectId": pid, "title": body.text[:16], "updatedAt": now_label(), "messages": [],
        }
    user_message = {"id": uid("M"), "role": "user", "content": body.text}
    config = _effective_chat_config(pid, user.id)
    kb_ids = config.get("kbIds") or []
    retrieve = search
    if config.get("retrievalMode") == "hybrid":
        from ..knowledge_search import search as hybrid_search
        retrieve = lambda p, q, k, kid=None: hybrid_search(p, q, k, kid, bool(config.get("rerank")))
    if kb_ids:
        merged = []
        for kb_id in kb_ids:
            merged.extend(retrieve(pid, body.text, 5, kb_id))
        hits = []
        seen = set()
        for hit in sorted(merged, key=lambda item: item["score"], reverse=True):
            key = (hit["doc"], hit["chunkIndex"])
            if key not in seen:
                seen.add(key)
                hits.append(hit)
        hits = hits[:5]
    else:
        hits = retrieve(pid, body.text, 5)
    context = "\n\n".join(f"[{hit['doc']} · 段落 {hit['chunkIndex']}]\n{hit['content']}" for hit in hits) or "（知识库没有检索到相关内容）"
    system_prompt = config.get("systemPrompt") or "你是物业与测试领域的资深助手。"
    system = (
        f"{system_prompt}\n\n"
        "回答时优先使用下方知识库片段；如果片段不足以回答，明确说明缺少什么，不要编造。\n\n"
        "行为规范：\n"
        "1. 执行节奏：用户明示「一次做完/不用确认/直接做完」时跳过中间确认直接做到产出；未明示时按任务默认流程，在设计/生成类确认门停下等待用户确认。\n"
        "2. 凭据纪律：不主动索要密码、令牌、密钥等凭据明文；生成脚本或配置时一律用 ${变量名} 引用，并说明需先在「数据工厂 → 环境台账」登记同名变量（凭据加密存储、不回显）。\n"
        f"\n\n知识库片段：\n{context}"
    )
    tool_traces: list[dict[str, Any]] = []
    usage: dict[str, int] = {}
    try:
        content, usage, tool_traces = _answer_with_tools(system, body.text, pid, user.name, config, tool_traces, role=project_role(pid, user, db))
    except LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    assistant_message = {
        "id": uid("M"),
        "role": "assistant",
        "content": content,
        "citations": [
            {"doc": hit["doc"], "chunk": f"段落 {hit['chunkIndex']}", "score": hit["score"]}
            for hit in hits
        ],
        "toolCalls": (
            [{"name": "knowledge.search", "args": f'{{"query":"{body.text[:80]}","top_k":5}}', "result": f"{len(hits)} chunks"}]
            + tool_traces
        ),
        "usage": usage,
    }
    # 结构化确认卡：编排类工具产出 agentRunId 时，附「编排计划确认」卡（首个生产者）
    confirm = _build_confirm_card(tool_traces, body.text)
    if confirm:
        assistant_message["confirm"] = confirm
    conversation.setdefault("messages", []).extend([user_message, assistant_message])
    conversation["updatedAt"] = now_label()
    if conversation["title"] == "新会话":
        conversation["title"] = body.text[:16]
    store.put("conversations", conversation["id"], conversation)
    return ok({"conversationId": conversation["id"], "userMessage": user_message, "message": assistant_message})


def _build_confirm_card(tool_traces: list[dict[str, Any]], task_text: str) -> dict[str, Any] | None:
    """从工具调用留痕组装结构化确认卡（首个生产者：主控编排计划确认）。

    触发条件：trace 带 ref.agentRunId（orchestrate_agents 输出透传）。
    勾选项为编排计划中的 Skill 序列；确认结果由前端格式化为用户消息回传。
    """
    run_id = next((t.get("ref", {}).get("agentRunId") for t in tool_traces if t.get("ref", {}).get("agentRunId")), None)
    if not run_id:
        return None
    from ..agent_registry import AGENT_RUNS_COLLECTION
    from ..store import store

    run = store.get(AGENT_RUNS_COLLECTION, run_id)
    if not run:
        return None
    skill_ids = [s for s in (run.get("skillId") or "").split(",") if s]
    skills = {s.get("id"): s.get("name", s.get("id")) for s in store.all("skills")}
    return {
        "id": uid("CF"),
        "kind": "orchestration_plan",
        "title": "编排计划确认",
        "description": f"任务「{task_text[:60]}」已编排 {len(skill_ids)} 个技能。勾掉不需要的技能，选择下一步后提交。",
        "items": [{"key": sid, "label": skills.get(sid, sid)} for sid in skill_ids],
        "nextOptions": ["按计划执行", "调整计划"],
        "freeTextPlaceholder": "要补充或修改的内容（可不填）",
        "status": "pending",
        "parked": False,
        "agentRunId": run_id,
    }


def _answer_with_tools(
    system: str,
    question: str,
    pid: str,
    operator: str,
    config: dict[str, Any],
    traces: list[dict[str, Any]],
    *, role: str,
) -> tuple[str, dict[str, int], list[dict[str, Any]]]:
    """对话主循环：模型可调用内建工具（地基二缺陷工具集），最多 3 轮。

    复用通用 ReAct 运行时（react_runtime.run_react）：
    - 模型自主决定是否调用工具、调用哪些、调用几次（按需选择）；
    - 工具异常作为结果回传给模型，由模型决定如何解释，不让对话整体失败；
    - 每轮工具调用写入 trace（名称/参数/结果摘要），随消息落库可追溯；
    - 模型不支持工具时回退普通对话（既有行为不变）。
    """
    from ..react_runtime import registry_from_agent_tools, run_react

    if not config.get("enableTools", True):
        content, usage = chat_text(system, question, config.get("model"))
        return content, usage, traces

    registry = registry_from_agent_tools(pid, operator, role=role)
    try:
        content, new_traces, usage_total = run_react(
            system,
            question,
            registry,
            model=config.get("model"),
            max_rounds=3,
        )
    except (LLMUnavailable, LLMError):
        # 首轮模型/网关不支持 function calling → 回退普通对话（既有行为不变）
        content, usage_total = chat_text(system, question, config.get("model"))
        return content, usage_total, traces
    traces.extend(new_traces)
    return content, usage_total, traces


# ---------------- workflow ----------------
@router.get("/workflows")
def list_workflows(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("workflows", pid))


@router.post("/workflows")
def save_workflow(body: WorkflowSave, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    existing = next((item for item in store.all("workflows", pid) if item.get("name") == body.name), None)
    workflow = {
        "id": existing["id"] if existing else uid("WF"),
        "projectId": pid,
        "name": body.name,
        "description": body.description or (existing or {}).get("description", ""),
        "nodes": body.nodes,
        "updatedAt": now_label(),
    }
    store.put("workflows", workflow["id"], workflow)
    return ok(workflow)


@router.post("/workflows/run")
def run_workflow(body: WorkflowRunRequest, pid: str = Depends(project_editor_scope),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    if not body.nodes:
        raise HTTPException(400, "工作流没有节点")
    from ..workflow_engine import run
    from .. import tasks as task_service
    task = task_service.create(pid, body.name, "工作流", user.name)
    try:
        result = run(body.name, body.nodes, pid, user.name, project_role(pid, user, db))
    except Exception as exc:
        task_service.finish(task, False, str(exc))
        raise
    task_service.finish(task, result["status"] == "已完成", result["logs"][-1] if result["logs"] else result["status"])
    return ok(result)
