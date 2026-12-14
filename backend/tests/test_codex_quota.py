import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, Response
from app.codex_quota import QuotaUnavailable, summarize
from app.routers import core


class SubscriptionTests(unittest.IsolatedAsyncioTestCase):
    def test_windows(self):
        data = {"accountId": "sub", "rateLimitsByLimitId": {"codex": {
            "primary": {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": None},
            "secondary": {"usedPercent": 100, "windowDurationMins": 10080, "resetsAt": 100},
        }}}
        self.assertEqual([item["remaining"] for item in summarize(data, "sub")["windows"]], [100, 0])
        with self.assertRaises(QuotaUnavailable):
            summarize(data, "other")
        data["rateLimitsByLimitId"]["codex"] = {"primary": {"usedPercent": None}}
        with self.assertRaises(QuotaUnavailable):
            summarize(data, "sub")

    async def test_only_bound_admin(self):
        with patch.object(core.settings, "codex_quota_viewer_id", "owner"), \
             patch.object(core.settings, "codex_quota_account_id", "sub"), \
             patch.object(core, "subscription_quota", new_callable=AsyncMock) as read:
            for uid, role in [("other", "管理员"), ("owner", "开发者")]:
                with self.assertRaises(HTTPException) as denied:
                    await core.codex_quota(Response(), SimpleNamespace(id=uid, role=role))
                self.assertEqual(denied.exception.status_code, 403)
            read.assert_not_awaited()
            read.return_value = {"windows": []}
            response = Response()
            result = await core.codex_quota(response, SimpleNamespace(id="owner", role="管理员"))
            self.assertEqual(response.headers["Cache-Control"], "private, no-store")
            self.assertEqual(result["data"], read.return_value)
