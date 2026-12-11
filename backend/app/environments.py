"""项目级被测环境配置（地基一 W2 预埋；地基三环境台账的数据层）。

存储：JSONB 集合 ``environments``，每项目一份默认环境，doc_id = ``env-{pid}``。
凭证（管理端账号/C 端手机号验证码）用 crypto.encrypt_json 加密后落库，读取时解密。

地基三将在此基础上补齐：多环境、用途/owner/数据基线版本、TTL 与台账 UI。
"""
from __future__ import annotations

from typing import Any

from .case_runner import DEMO_ENV, Env
from .crypto import decrypt_json, encrypt_json
from .store import store

COLLECTION = "environments"


def get_env(pid: str) -> Env:
    """解析项目的被测环境；未配置时回落到演示默认值 DEMO_ENV。"""
    doc = store.get(COLLECTION, f"env-{pid}", pid)
    if not doc:
        docs = store.all(COLLECTION, pid)
        doc = docs[0] if docs else None
    if not doc:
        return DEMO_ENV
    credential_error = ""
    try:
        creds = decrypt_json(doc.get("credentials"))
    except Exception as exc:  # noqa: BLE001 —— 旧密钥/损坏凭证不应阻断执行，回退默认身份
        creds = {}
        # 关键：凭证解密失败会让 dbUrl 丢失，DB 落库校验被静默跳过 -> 假通过。
        # 显式暴露原因，供运行评审降级结论（不能判「通过」）。
        credential_error = f"环境凭证解密失败（{type(exc).__name__}），请重新保存环境凭证以启用 DB 校验"
    return Env(
        base_url=str(doc.get("baseUrl") or DEMO_ENV.base_url).rstrip("/"),
        admin_user=str(creds.get("adminUser") or DEMO_ENV.admin_user),
        admin_pass=str(creds.get("adminPass") or DEMO_ENV.admin_pass),
        c_phone=str(creds.get("cPhone") or DEMO_ENV.c_phone),
        c_sms=str(creds.get("cSms") or DEMO_ENV.c_sms),
        db_url=str(creds.get("dbUrl") or ""),
        redis_url=str(creds.get("redisUrl") or ""),
        mq_type=str(creds.get("mqType") or ""),
        mq_url=str(creds.get("mqUrl") or ""),
        mq_user=str(creds.get("mqUser") or ""),
        mq_pass=str(creds.get("mqPass") or ""),
        credential_error=credential_error,
    )


def save_env(
    pid: str,
    base_url: str,
    *,
    name: str = "默认环境",
    admin_user: str,
    admin_pass: str,
    c_phone: str,
    c_sms: str,
) -> dict[str, Any]:
    """保存项目环境；凭证加密存储，返回的文档不含明文凭证。"""
    doc: dict[str, Any] = {
        "id": f"env-{pid}",
        "projectId": pid,
        "name": name,
        "baseUrl": base_url.rstrip("/"),
        "credentials": encrypt_json({
            "adminUser": admin_user,
            "adminPass": admin_pass,
            "cPhone": c_phone,
            "cSms": c_sms,
        }),
    }
    store.put(COLLECTION, doc["id"], doc)
    return {k: v for k, v in doc.items() if k != "credentials"}


# ---------------------------------------------------------------- 环境台账（地基三扩展）
def list_envs(pid: str) -> list[dict[str, Any]]:
    """台账列表（不含密文凭证；hasCredentials 标记是否已配置）。"""
    docs = store.all(COLLECTION, pid)
    result = []
    for d in docs:
        try:
            creds = decrypt_json(d.get("credentials")) if d.get("credentials") else {}
        except Exception:  # noqa: BLE001 —— 列表只做摘要，解密失败按未配置处理
            creds = {}
        result.append({
            **{k: v for k, v in d.items() if k != "credentials"},
            "hasCredentials": bool(d.get("credentials")),
            "hasRedis": bool(creds.get("redisUrl")),
            "hasMq": bool(creds.get("mqUrl")),
            "mqType": str(creds.get("mqType") or ""),
        })
    return result


def save_env_doc(
    pid: str,
    *,
    name: str,
    base_url: str,
    env_id: str | None = None,
    purpose: str = "",
    owner: str = "",
    baseline_version: str = "",
    credentials: dict[str, str] | None = None,
) -> dict[str, Any]:
    """台账登记/更新（多环境）。凭证仅在显式提供时更新，避免误清空。"""
    doc_id = env_id or f"env-{pid}-{len(store.all(COLLECTION, pid)) + 1}"
    existing = store.get(COLLECTION, doc_id, pid) or {}
    doc: dict[str, Any] = {
        **existing,
        "id": doc_id,
        "projectId": pid,
        "name": name,
        "baseUrl": base_url.rstrip("/"),
        "purpose": purpose,
        "owner": owner,
        "baselineVersion": baseline_version,
    }
    if credentials is not None:
        # 合并而不是整体替换：表单留空的凭证项保持原值（Redis/MQ 连接不会被误清空）
        previous: dict[str, Any] = {}
        if existing.get("credentials"):
            try:
                previous = decrypt_json(existing["credentials"])
            except Exception:  # noqa: BLE001 —— 旧密钥/损坏凭证：以本次输入为准
                previous = {}
        merged = {**previous, **{k: v for k, v in credentials.items() if v not in (None, "")}}
        doc["credentials"] = encrypt_json(merged)
    store.put(COLLECTION, doc_id, doc)
    return {k: v for k, v in doc.items() if k != "credentials"}


def delete_env(pid: str, env_id: str) -> None:
    store.delete(COLLECTION, env_id)


def get_env_by_id(pid: str, env_id: str) -> Env | None:
    doc = store.get(COLLECTION, env_id, pid)
    if not doc:
        return None
    credential_error = ""
    try:
        creds = decrypt_json(doc.get("credentials"))
    except Exception as exc:  # noqa: BLE001 —— 旧密钥/损坏凭证不应阻断执行，回退默认身份
        creds = {}
        credential_error = f"环境凭证解密失败（{type(exc).__name__}），请重新保存环境凭证以启用 DB 校验"
    return Env(
        base_url=str(doc.get("baseUrl") or DEMO_ENV.base_url).rstrip("/"),
        admin_user=str(creds.get("adminUser") or DEMO_ENV.admin_user),
        admin_pass=str(creds.get("adminPass") or DEMO_ENV.admin_pass),
        c_phone=str(creds.get("cPhone") or DEMO_ENV.c_phone),
        c_sms=str(creds.get("cSms") or DEMO_ENV.c_sms),
        db_url=str(creds.get("dbUrl") or ""),
        redis_url=str(creds.get("redisUrl") or ""),
        mq_type=str(creds.get("mqType") or ""),
        mq_url=str(creds.get("mqUrl") or ""),
        mq_user=str(creds.get("mqUser") or ""),
        mq_pass=str(creds.get("mqPass") or ""),
        credential_error=credential_error,
    )
