#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only recovery check. Session metadata is read only with --thread-id.

Use backend/.venv/bin/python (3.11+) so tomllib is available.
This does not trigger compaction, install hooks, or claim host hot reload.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import tomllib


def inspect(plan: Path, config: Path, thread_id: str | None, sessions: Path) -> dict:
    errors = []
    files = {}
    next_step = None
    for name in ('task_plan.md', 'findings.md', 'progress.md', 'context-recovery.md'):
        path = plan / name
        if not path.is_file():
            errors.append(f'Missing recovery file: {name}')
            continue
        raw = path.read_bytes()
        files[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        if not raw.strip():
            errors.append(f'Empty recovery file: {name}')
        if name == 'task_plan.md':
            sections = re.findall(r'^## Next Step\s*\n(.*?)(?=^## |\Z)',
                                  raw.decode('utf-8'), re.M | re.S)
            if len(sections) != 1 or not sections[0].strip():
                errors.append('Expected exactly one nonempty Next Step')
            else:
                next_step = sections[0].strip()
    limit = None
    try:
        with config.open('rb') as handle:
            limit = tomllib.load(handle).get('model_auto_compact_token_limit')
        if type(limit) is not int or limit <= 0:
            errors.append('Missing or invalid positive auto-compaction threshold')
    except (OSError, ValueError) as exc:
        errors.append(f'Configuration unreadable: {type(exc).__name__}')
    observations = {}
    examined = 0
    if thread_id:
        for path in sessions.rglob(f'*{thread_id}*.jsonl'):
            examined += 1
            with path.open(encoding='utf-8') as handle:
                for line in handle:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue  # The active writer may have an incomplete final line.
                    if not isinstance(event, dict):
                        continue
                    payload = event.get('payload')
                    subtype = payload.get('type') if isinstance(payload, dict) else None
                    if event.get('type') == 'compacted' or subtype == 'context_compacted':
                        stamp = event.get('timestamp')
                        key = (stamp, event.get('type'), subtype)
                        observations[key] = {'timestamp': stamp, 'type': event.get('type'),
                                             'eventType': subtype}
    ordered = sorted(observations.values(), key=lambda e: str(e['timestamp']))
    return {'recoveryCheck': 'failed' if errors else 'pass', 'errors': errors,
            'configuredTokenLimit': limit, 'checkpointFiles': files, 'nextStep': next_step,
            'sessionMetadataRequested': bool(thread_id), 'sessionFilesExamined': examined,
            'observedCompactionCount': len(ordered), 'lastCompactionEvents': ordered[-5:],
            'automaticThresholdTrigger': 'unverified', 'currentThreadHotReload': 'unverified',
            'limitations': 'Checks file availability and config syntax, not checkpoint factual accuracy. '
                           'Compacted events prove occurrence but do not identify automatic/manual cause. '
                           'Does not trigger compaction or install lifecycle hooks.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan-dir', required=True, type=Path)
    parser.add_argument('--config', type=Path, default=Path.home()/'.codex/config.toml')
    parser.add_argument('--thread-id', help='Explicit consent to read only this chat event metadata')
    parser.add_argument('--sessions-dir', type=Path, default=Path.home()/'.codex/sessions')
    args = parser.parse_args()
    if args.thread_id and not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', args.thread_id):
        parser.error('thread-id must be a UUID; glob patterns are not accepted')
    result = inspect(args.plan_dir, args.config, args.thread_id, args.sessions_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['recoveryCheck'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
