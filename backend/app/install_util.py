"""把已生成的 Skill / MCP 配置安装到本机 ~/.claude 目录（供 Claude Code 直接加载）。

因为浏览器安全沙箱无法直接写本机指定目录，安装统一由后端（本机 FastAPI 进程）落盘：
- Skill：写出 standard Anthropic 结构 ~/.claude/skills/<slug>/SKILL.md
- MCP：写出 ~/.claude/mcp/<filename>（配置片段），并附接入说明 notes

同时提供 install_script()，供前端生成「手动安装脚本」作为无写权限时的降级通道。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


def claude_home() -> Path:
    """~/.claude 目录（兼容 $CLAUDE_HOME；默认取 HOME）。"""
    override = os.environ.get("CLAUDE_HOME")
    base = Path(override).expanduser() if override else Path.home() / ".claude"
    return base


def skills_dir() -> Path:
    return claude_home() / "skills"


def mcp_dir() -> Path:
    return claude_home() / "mcp"


def settings_file() -> Path:
    return claude_home() / "settings.json"


def _safe_name(name: str, fallback: str) -> str:
    """目录/文件名安全化：仅保留字母数字、连字符、下划线、点，连续分隔符合并。"""
    s = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in (name or "").strip())
    s = re.sub(r"-{2,}", "-", s)
    s = s.strip("-._")
    return s or fallback


def install_skill(slug: str, content: str) -> dict[str, Any]:
    """把 SKILL.md 内容安装到 ~/.claude/skills/<slug>/SKILL.md。返回目标路径与是否新建。"""
    target_dir = skills_dir() / _safe_name(slug, "skill")
    target = target_dir / "SKILL.md"
    created = not target.exists()
    target_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {
        "dir": str(target_dir),
        "file": str(target),
        "created": created,
    }


def install_mcp(filename: str, content: str, notes: list[str]) -> dict[str, Any]:
    """把 MCP 配置片段安装到 ~/.claude/mcp/<filename>。"""
    target_dir = mcp_dir()
    target = target_dir / _safe_name(filename, "mcp-config.json")
    created = not target.exists()
    target_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    # 附带一份接入说明（并列 .notes.txt）
    note_path = target_dir / f"{target.stem}.notes.txt"
    note_path.write_text("\n".join(notes), encoding="utf-8")
    return {
        "dir": str(target_dir),
        "file": str(target),
        "notesFile": str(note_path),
        "created": created,
    }


def merge_mcp_settings(server_key: str, server_body: dict[str, Any]) -> dict[str, Any]:
    """把 mcpServers[server_key] 合并进 ~/.claude/settings.json，保留已有键、不覆盖其它服务。

    同名 key 已存在时仍更新该 key（符合「重复下载=刷新配置」直觉），
    但通过 overwritten 标记提示调用方发生了覆盖。

    返回 {file, merged, created, overwritten, serverKey}。
    """
    target = settings_file()
    created = not target.exists()
    if target.exists():
        try:
            settings = json.loads(target.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            settings = {}
    else:
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    servers = settings.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
    overwritten = server_key in servers
    servers[server_key] = server_body
    settings["mcpServers"] = servers
    target.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "file": str(target),
        "merged": True,
        "created": created,
        "overwritten": overwritten,
        "serverKey": server_key,
    }


def install_script(kind: str, slug: str, content: str) -> str:
    """生成一段可执行的 shell 脚本，用户手动运行时把内容写入 ~/.claude。

    kind=skill：写 ~/.claude/skills/<slug>/SKILL.md
    kind=mcp：写 ~/.claude/mcp/<slug>.json
    """
    if kind == "skill":
        rel = f"skills/{_safe_name(slug, 'skill')}/SKILL.md"
    else:
        rel = f"mcp/{_safe_name(slug, 'mcp-config')}.json"
    heredoc = f'cat > "$DEST" <<\'WORKBUDDY_EOF\'\n{content}\nWORKBUDDY_EOF'
    return (
        "#!/usr/bin/env bash\n"
        "set -e\n"
        'CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"\n'
        f'DEST="$CLAUDE_HOME/{rel}"\n'
        f'mkdir -p "$(dirname "$DEST")"\n'
        f"{heredoc}\n"
        f'echo "installed -> $DEST"\n'
    )
