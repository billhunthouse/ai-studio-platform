"""子进程环境清洗：隔离 WorkBuddy 沙箱 broker 钩子（回归测试）。"""
from __future__ import annotations

import os

from app.subprocess_env import BASE_KEEP_ENV, broker_free_env, scrubbed_env


def test_broker_free_env_removes_hook_switches_and_attempt_id():
    base = dict(os.environ)
    base.update({
        "CODEBUDDY_BROKERED_FS_HOOK_ENABLED": "1",
        "CODEBUDDY_SAFE_DELETE_SANDBOX": "1",
        "CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID": "sandbox-broker-attempt:1:dead",
        "CODEBUDDY_SANDBOX_BROKER_IPC_ADDRESS": "/tmp/dead.sock",
        "DATABASE_URL": "postgresql://user:pwd@host/db",
        "LLM_API_KEY": "secret-key",
    })
    env = broker_free_env(base)
    for key in ("CODEBUDDY_BROKERED_FS_HOOK_ENABLED", "CODEBUDDY_SAFE_DELETE_SANDBOX",
                "CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID",
                "CODEBUDDY_SANDBOX_BROKER_IPC_ADDRESS"):
        assert key not in env
    # 业务凭证必须保留，否则 agent 连不上数据库 / 调不了 LLM
    assert env["DATABASE_URL"] == "postgresql://user:pwd@host/db"
    assert env["LLM_API_KEY"] == "secret-key"


def test_broker_free_env_strips_shim_from_pythonpath():
    base = {
        "PYTHONPATH": "/opt/app:" +
                      "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/" +
                      "cli/vendor/sandbox-center-runtime-kit/shim:/opt/plugins",
    }
    env = broker_free_env(base)
    assert "sandbox-center-runtime-kit" not in env["PYTHONPATH"]
    assert "/opt/app" in env["PYTHONPATH"]
    assert "/opt/plugins" in env["PYTHONPATH"]


def test_scrubbed_env_whitelist_drops_all_secrets():
    base = {
        "PATH": "/usr/bin", "HOME": "/Users/test", "LANG": "zh_CN.UTF-8",
        "DATABASE_URL": "postgresql://secret", "LLM_API_KEY": "secret",
        "CODEBUDDY_BROKERED_FS_HOOK_ENABLED": "1",
        "PYTHONPATH": "/some/shim",
    }
    env = scrubbed_env(base=base)
    assert env == {"PATH": "/usr/bin", "HOME": "/Users/test", "LANG": "zh_CN.UTF-8"}
    assert set(env) <= set(BASE_KEEP_ENV)


def test_scrubbed_env_custom_keep_still_strips_broker_keys():
    base = {"PATH": "/usr/bin", "CODEBUDDY_BROKERED_FS_HOOK_ENABLED": "1",
            "CODEBUDDY_SAFE_DELETE_SANDBOX": "1"}
    env = scrubbed_env(("PATH", "CODEBUDDY_BROKERED_FS_HOOK_ENABLED",
                        "CODEBUDDY_SAFE_DELETE_SANDBOX"), base=base)
    assert env == {"PATH": "/usr/bin"}
