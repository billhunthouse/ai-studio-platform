"""重跑已回填 DB 校验 SQL 但尚无 dbResult 的存量用例（通过 API，结果持久化到 lastRun）。

用法：
    cd backend && .venv/bin/python ../scripts/rerun_db_check_cases.py [--mode landing] [--limit 50]

默认只跑 mode=landing 的用例（原始 37 条存量用例属于此类），
可用 --mode consistency / no_side_effect 跑其它类别。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import config  # noqa: E402
from app.store import store  # noqa: E402

BASE = "http://127.0.0.1:8000"
PID = "ecommerce"


def call(method: str, path: str, body=None, token: str = ""):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    req.add_header("X-Project-Id", PID)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="landing")
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()

    status, login = call("POST", "/api/v1/auth/login",
                         {"email": "zhangwei@corp.com",
                          "password": config.settings.seed_admin_password})
    if status != 200:
        print("登录失败:", status, login)
        return
    token = (login.get("data") or {}).get("accessToken") or ""

    targets = [c for c in store.all("testCases")
               if c.get("caseType") == "api"
               and (c.get("verifyDb") or {}).get("mode") == args.mode
               and not (c.get("lastRun") or {}).get("dbResult")]
    targets = targets[:args.limit]
    print(f"待重跑 mode={args.mode}: {len(targets)} 条")

    stats: Counter = Counter()
    for c in targets:
        cid = c["id"]
        force = str(c.get("relatedApi") or "").startswith("DELETE")
        code, resp = call("POST", f"/api/v1/testcases/{cid}/run", {"force": force}, token)
        if code != 200:
            stats[f"HTTP {code}"] += 1
            print(f"  {cid}: HTTP {code} {str(resp)[:80]}")
            continue
        d = resp.get("data") or {}
        verdict = d.get("verdict") or "?"
        has_db = bool(d.get("dbResult"))
        rv = d.get("review") or {}
        stats[f"{verdict}|db={'Y' if has_db else 'N'}"] += 1
        print(f"  {cid}: {verdict} db={'Y' if has_db else 'N'} review={rv.get('verdict') or '-'}")

    print("重跑统计:", dict(stats))


if __name__ == "__main__":
    main()
