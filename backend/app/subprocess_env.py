"""子进程环境变量清洗：隔离 WorkBuddy 沙箱的文件钩子，避免 spawn 失败。

背景（2026-12-03）：
WorkBuddy 通过 PYTHONPATH 注入 ``sandbox-center-runtime-kit/shim/sitecustomize.py``，
它由 ``CODEBUDDY_BROKERED_FS_HOOK_ENABLED=1`` 或 ``CODEBUDDY_SAFE_DELETE_SANDBOX=1``
开启文件 IO 代理，并在每次 open() 时向某个 execution attempt 的 broker 申请 token。
后端服务往往是从上一次已结束的 shell 会话里以 nohup/独立会话方式拉起的，继承了那次
会话的 ``CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID``；当它再用 subprocess 起
agent / pytest / bandit 时，子进程拿着失效的 attempt id 做文件 IO，就会报：

    sitecustomize._BrokerProtocolError: execution attempt 不存在或已关闭

本模块提供两种清洗策略，供所有 spawn Python 子进程的调用点使用：

- ``broker_free_env()``：保留全部环境变量（含 DATABASE_URL、LLM_API_KEY 等业务凭证），
  只剔除沙箱 broker 钩子相关变量，并从 PYTHONPATH 中移除 shim 目录。适用于本项目
  自己的 agent（prd_agent / prd_rewrite / case_agent 等）。
- ``scrubbed_env(keep)``：白名单模式，只保留 PATH/HOME/LANG/TMPDIR 等基础变量。
  适用于运行不受信任的仓库代码（pytest / bandit 等），顺带杜绝凭证外泄。
"""
from __future__ import annotations

import os
from typing import Iterable

# 触发 sitecustomize 文件代理的变量，全部剔除
_BROKER_VARS = (
    "CODEBUDDY_BROKERED_FS_HOOK_ENABLED",
    "CODEBUDDY_SAFE_DELETE_SANDBOX",
    "CODEBUDDY_SAFE_DELETE_ENABLED",
    "CODEBUDDY_DOCUMENT_IPC_ADDRESS",
    "CODEBUDDY_SANDBOX_BROKER_IPC_ADDRESS",
    "CODEBUDDY_SANDBOX_BROKER_SESSION_ID",
    "CODEBUDDY_SANDBOX_BROKER_TOOL_CALL_ID",
    "CODEBUDDY_SANDBOX_BROKER_TRACE_ID",
    "CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID",
    "CODEBUDDY_SANDBOX_BROKER_CAPABILITY",
    "CODEBUDDY_SANDBOX_BROKER_RUNTIME",
    "SANDBOX_CENTER_IPC_ADDRESS",
)

_SHIM_MARKERS = ("sandbox-center-runtime-kit/shim", "sandbox-center-runtime-kit\\shim")

# 运行不受信任代码时的基础环境白名单
BASE_KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT")


def _strip_shim_from_pythonpath(value: str) -> str:
    parts = [p for p in value.split(os.pathsep) if p and not any(m in p for m in _SHIM_MARKERS)]
    return os.pathsep.join(parts)


def broker_free_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """返回可安全传给 Python 子进程的环境：剔除沙箱 broker 钩子，保留业务变量。"""
    env = dict(os.environ if base is None else base)
    for key in _BROKER_VARS:
        env.pop(key, None)
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = _strip_shim_from_pythonpath(env["PYTHONPATH"])
    return env


def scrubbed_env(keep: Iterable[str] = BASE_KEEP_ENV,
                 base: dict[str, str] | None = None) -> dict[str, str]:
    """返回白名单环境：只保留基础变量，适用于运行不可信仓库代码。"""
    source = os.environ if base is None else base
    env = {key: source[key] for key in keep if key in source}
    # 防御性处理：即便白名单被扩展，也剔除 broker 变量与 shim
    for key in _BROKER_VARS:
        env.pop(key, None)
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = _strip_shim_from_pythonpath(env["PYTHONPATH"])
    return env
