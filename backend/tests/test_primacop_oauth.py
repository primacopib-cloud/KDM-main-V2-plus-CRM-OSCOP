"""Recette sans réseau, sans clé réelle et sans commande, base MongoDB simulée."""
import asyncio
import json
import secrets
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet
from mongomock_motor import AsyncMongoMockClient

from primacop.gateway import (
    BASE, CHECK, CREATE, DESCRIPTION, INVENTORY, QUOTE, SEARCH, TRACK,
    AlibabaError, Gateway, _sign,
)
from primacop.oauth import AUTHORIZE, CALLBACK, FLOW_TTL


def reply(data, status=200):
    return status, json.dumps(data).encode()


class OAuthTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = AsyncMongoMockClient().oauth_isolated
        self.cfg = dict(mode="lecture", vendor_id="vendeur-fictif", app_key="506472",
                        app_secret=secrets.token_urlsafe(), redirect_uri=CALLBACK, enabled=True,
                        token_key=Fernet.generate_key().decode())
        self.gw = Gateway(self.db, self.cfg)
        self.now = 1800000000
        self.actor = "super-admin-test"
        self.http = AsyncMock()
        self.start_patch("primacop.gateway._transport", self.http)
        self.start_patch("primacop.oauth._now", lambda: self.now)
        self.fresh = dict(code="0", buyer_id="420058731", account_platform="buyApp",
                          access_token=secrets.token_urlsafe(), refresh_token=secrets.token_urlsafe(),
                          expires_in=7200, refresh_expires_in=14400)
        self.http.return_value = reply(self.fresh)

    def start_patch(self, name, value):
        patcher = patch(name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def modified(self, **kw):
        return Gateway(self.db, dict(self.cfg, **kw))

    async def begin(self, gateway=None):
        data = await (gateway or self.gw).start(self.actor)
        target = urlsplit(data["url"])
        self.assertEqual(AUTHORIZE, target._replace(query="").geturl())
        args = parse_qs(target.query)
        self.assertEqual(args["response_type"], ["code"])
        self.assertEqual(args["redirect_uri"], [CALLBACK])
        self.assertEqual(args["client_id"], ["506472"])
        self.assertNotIn(data["binding"], data["url"])
        return args["state"][0], data["binding"]

    async def connect(self):
        await self.gw.callback("code-fictif", *await self.begin())
        status = await self.gw.confirm(self.actor)
        self.assertTrue(status["connected"])
        self.http.reset_mock()
        return status

    async def error(self, code, action):
        with self.assertRaises(AlibabaError) as cm:
            await action
        self.assertEqual(cm.exception.code, code)
        return cm.exception

    async def test_t01_never_call_disabled_simulated_or_misconfigured(self):
        for config in ({"enabled": False}, {"mode": "simulation"}, {"mode": "invalid"},
                       {"app_secret": ""}, {"token_key": "incorrect"}, {"vendor_id": ""},
                       {"redirect_uri": "https://testApp.com/callback"},
                       {"redirect_uri": "https://unknown.example/api/alibaba/callback"}):
            with self.subTest(config=config):
                gateway = self.modified(**config)
                self.assertFalse((await gateway.status())["configured"])
                with self.assertRaises(AlibabaError):
                    await gateway.start(self.actor)
                with self.assertRaises(AlibabaError):
                    await gateway.call(CHECK, {"query_req": {}})
        self.http.assert_not_awaited()
        self.assertEqual(await self.db.primacop_oauth.count_documents({}), 0)

    async def test_t03_callback_without_state_or_missing_binding(self):
        await self.error("state", self.gw.callback("", "", ""))
        self.assertEqual(await self.db.primacop_oauth.count_documents({}), 0)
        state, cookie = await self.begin()
        for candidate in (("", cookie), (state, ""), (state, secrets.token_urlsafe(32))):
            await self.error("state", self.gw.callback("code", *candidate))
        await self.error("state", self.modified(vendor_id="other").callback("code", state, cookie))
        await self.error("state", self.modified(mode="production").callback("code", state, cookie))
        self.now += FLOW_TTL
        await self.error("state", self.gw.callback("code", state, cookie))
        self.http.assert_not_awaited()

    async def test_t03_super_admin_removed_during_authorization(self):
        bound = self.modified(admin_ids={self.actor})
        await self.db.users.insert_one(dict(id=self.actor, role="SUPER_ADMIN", is_active=True))
        flow = await self.begin(bound)
        await self.db.users.update_one({"id": self.actor}, {"$set": {"is_active": False}})
        await self.error("state", bound.callback("code", *flow))
        self.http.assert_not_awaited()

    async def test_t03_denied_and_expired_code(self):
        flow = await self.begin()
        await self.error("authorization", self.gw.callback("", *flow))
        self.http.assert_not_awaited()
        await self.error("state", self.gw.callback("code", *flow))
        self.http.return_value = reply({"code": "InvalidCode", "message": "sensitive_code"})
        err = await self.error("authorization", self.gw.callback("expired", *await self.begin()))
        self.assertNotIn("sensitive_code", str(err))
        self.assertFalse((await self.gw.status())["connected"])

    async def test_t03_replay_pending_and_encryption(self):
        state, binding = await self.begin()
        callbacks = [self.gw.callback("unused-test-code", state, binding) for _ in range(2)]
        answers = await asyncio.gather(*callbacks, return_exceptions=True)
        self.assertEqual(sum(isinstance(a, AlibabaError) and a.code == "state" for a in answers), 1)
        self.assertEqual(self.http.await_count, 1)
        pending = await self.gw.status()
        self.assertTrue(pending["pending"])
        self.assertFalse(pending["connected"])
        await self.error("state", self.gw.confirm("other"))
        await self.error("reconnect", self.gw.call(CHECK, {"query_req": {}}))
        profile = await self.db.primacop_oauth.find_one({})
        for secret in (self.fresh["buyer_id"], self.fresh["access_token"], self.fresh["refresh_token"],
                       self.cfg["token_key"], self.cfg["app_secret"], state, binding, "unused-test-code"):
            self.assertNotIn(secret, repr((profile, pending)))
        self.assertTrue((await self.gw.confirm(self.actor))["connected"])
        await self.error("state", self.gw.confirm(self.actor))
        wrong = self.modified(token_key=Fernet.generate_key().decode())
        self.assertTrue((await wrong.status())["reconnect_required"])

    async def test_t03_wrong_buyer_never_replaces_approved_identity(self):
        self.http.return_value = reply(dict(self.fresh, account_platform="seller_center"))
        await self.error("account", self.gw.callback("code", *await self.begin()))
        self.http.return_value = reply(self.fresh)
        previous = await self.connect()
        self.http.return_value = reply(dict(self.fresh, buyer_id="330012345"))
        await self.error("account", self.gw.callback("code", *await self.begin()))
        self.assertEqual(await self.gw.status(), previous)
        await self.gw.disconnect(self.actor)
        self.assertNotIn("sealed", await self.db.primacop_oauth.find_one({}))
        await self.error("account", self.gw.callback("code", *await self.begin()))
        self.assertFalse((await self.gw.status())["connected"])

    async def test_t03_disconnect_fences_callback_in_flight(self):
        async def late_token(request):
            await self.gw.disconnect(self.actor)
            return reply(self.fresh)
        self.http.side_effect = late_token
        await self.error("state", self.gw.callback("code", *await self.begin()))
        self.assertNotIn("sealed", await self.db.primacop_oauth.find_one({}))

    async def test_t04_two_processes_one_refresh_both_tokens_rotated(self):
        await self.connect()
        original_deadline = self.now + self.fresh["refresh_expires_in"]
        self.now += 7200 - 1800
        rotated = dict(self.fresh, access_token=secrets.token_urlsafe(), refresh_token=secrets.token_urlsafe())

        async def rotate(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), BASE + "/auth/token/refresh")
            params = parse_qs(request.content.decode())
            self.assertEqual(params["refresh_token"], [self.fresh["refresh_token"]])
            self.assertNotIn("access_token", params)
            await asyncio.sleep(.01)
            return reply(rotated)
        self.http.side_effect = rotate
        await asyncio.gather(self.gw.refresh_if_due(), self.modified().refresh_if_due())
        self.http.assert_awaited_once()
        doc = await self.db.primacop_oauth.find_one({})
        keys = self.gw._unseal(doc)
        self.assertEqual(keys["access"], rotated["access_token"])
        self.assertEqual(keys["refresh"], rotated["refresh_token"])
        self.assertEqual(doc["refresh_until"], original_deadline)
        self.now = original_deadline + 1
        self.assertTrue((await self.gw.status())["reconnect_required"])
        await self.error("reconnect", self.gw.call(CHECK, {"query_req": {}}))
        self.http.assert_awaited_once()

    async def test_t04_nonrenewable_token_requires_authorization(self):
        self.http.return_value = reply(dict(self.fresh, refresh_expires_in="0"))
        await self.connect()
        self.now += 7201
        self.assertTrue((await self.gw.refresh_if_due())["reconnect_required"])
        self.http.assert_not_awaited()

    async def test_t04_refresh_cannot_reconnect_after_disconnect(self):
        await self.connect()
        self.now += 6500

        async def rotate(request):
            await self.gw.disconnect(self.actor)
            return reply(self.fresh)
        self.http.side_effect = rotate
        await self.error("reconnect", self.gw.refresh_if_due())
        self.assertNotIn("sealed", await self.db.primacop_oauth.find_one({}))

    async def test_t04_revocation_invalidates_only_the_refused_generation(self):
        await self.connect()
        self.http.return_value = reply({"code": "InvalidAccessToken"})
        await self.error("reconnect", self.gw.call(CHECK, {"query_req": {}}))
        self.assertTrue((await self.gw.status())["reconnect_required"])
        self.assertNotIn("sealed", await self.db.primacop_oauth.find_one({}))
        await self.error("reconnect", self.gw.call(CHECK, {"query_req": {}}))
        self.http.assert_awaited_once()

    async def test_t04_quota_refusal_backs_off(self):
        await self.connect()
        self.now += 6500
        self.http.return_value = (429, b"")
        await self.error("quota", self.gw.refresh_if_due())
        await self.error("unavailable", self.gw.refresh_if_due())
        self.http.assert_awaited_once()

    def test_signature_matches_published_http_example(self):
        # Vecteur public uniquement, Alibaba.com Open Platform, guide HTTP n° 61.
        params = dict(timestamp="1517820392000", code="3_500102_JxZ05Ux3cnnSSUm6dCxYg6Q26",
                      sign_method="sha256", simplify="true", app_key="12345678")
        self.assertEqual(_sign("/auth/token/create", params, "helloworld"),
                         "0B409A354C6FB222EE2C8095002ACDB2D30566151D1A2361AEE7D2627B9BCBEA")

    async def test_t05_list_business_errors_and_empty_result(self):
        await self.connect()
        params = {"query_req": {"size": 5, "index": 0, "product_type": "crossborder"}}
        empty = dict(code="0", result={"result_code": "200", "result_data": [], "result_total": "0"})
        self.http.return_value = reply(empty)
        self.assertEqual(await self.gw.call(CHECK, params), empty)
        request = self.http.await_args.args[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(str(request.url.copy_with(query=None)), BASE + CHECK)
        self.assertEqual(json.loads(request.url.params["query_req"]), params["query_req"])
        for code, result in [
            ("permission", reply({"code": "InsufficientPermission"})),
            ("permission", reply({"code": "0", "result": {"result_code": "403"}})),
            ("quota", reply({"code": "CallLimitExceeded"})),
            ("quota", (429, b"")),
            ("response", (200, b"invalid response")),
            ("business", reply({"code": "0", "result": {"result_code": "400", "result_msg": "secret"}})),
        ]:
            self.http.return_value = result
            exc = await self.error(code, self.gw.call(CHECK, params))
            self.assertNotIn("secret", exc.message)

    async def test_t05_response_shapes_and_retry_only_transient_reads(self):
        await self.connect()
        success = {"code": "0", "result": {"code": "200", "data": {"products": []}}}
        self.http.side_effect = [httpx.ReadTimeout("private"), reply(success)]
        self.assertEqual(await self.gw.call(SEARCH, {"param0": {"keyword": "boîte"}}), success)
        self.assertEqual(self.http.await_count, 2)
        self.http.side_effect = None
        for path, key, value in ((DESCRIPTION, "query_req", {"product_id": "66"}),
                                 (INVENTORY, "inv_req", [{"inventory_list": []}])):
            self.http.return_value = reply({"code": "0", "result": {"result_code": "200", "result_data": value}})
            answer = await self.gw.call(path, {key: {"product_id": 66}})
            self.assertEqual(answer["result"]["result_data"], value)
        self.http.return_value = reply({"code": "0", "value": []})
        await self.gw.call(QUOTE, {"destination_country": "GP", "e_company_id": "company",
                                  "address": {"zip": "97139"}, "logistics_product_list": []})
        self.assertEqual(str(self.http.await_args.args[0].url), BASE + QUOTE)
        self.http.return_value = reply({"code": "0", "tracking_list": []})
        self.assertEqual((await self.gw.call(TRACK, {"trade_id": 9}))["tracking_list"], [])

    def create_params(self):
        return dict(channel_refer_id="TEST", logistics_detail={
            "carrier_code": "test-carrier", "dispatch_location": "CN",
            "shipment_address": {"contact_person": "Fictif", "address": "Fictif",
                                 "country": "Guadeloupe", "country_code": "GP", "zip": "97139"}},
            product_list=[dict(product_id=44, quantity="1", sku_id="65")])

    async def test_t11_unsafe_operations_refused_and_timeout_never_retried(self):
        await self.connect()
        production = self.modified(mode="production", order_create=True, order_verified=True,
                                   transfers=True, publish=True)
        args = self.create_params()
        for client, path, payload, method in (
            (self.gw, CREATE, args, "POST"), (self.modified(mode="production"), CREATE, args, "POST"),
            (production, CREATE, args, "GET"), (production, CREATE, dict(args, payment_detail={}), "POST"),
            (production, "/alibaba/dropshipping/order/pay", {}, "POST"),
            (production, "/auth/token/create", {"code": "blocked"}, "POST"),
            (production, "https://outside.invalid", {}, "GET"),
            (production, CHECK, {"query_req": {}, "access_token": "untrusted"}, "GET"),
        ):
            await self.error("forbidden", client.call(path, payload, method))
        self.http.assert_not_awaited()
        self.http.side_effect = httpx.ReadTimeout("private")
        exc = await self.error("uncertain", production.call(CREATE, args, "POST"))
        self.assertTrue(exc.uncertain)
        self.http.assert_awaited_once()
        self.http.side_effect = None
        self.http.return_value = reply({"code": "0", "value": {}})
        await self.error("uncertain", production.call(CREATE, args, "POST"))
        self.assertEqual(self.http.await_count, 2)

    async def test_t13_stop_blocks_new_orders_without_blocking_tracking(self):
        await self.connect()
        await self.db.primacop_controls.insert_one({"_id": "production", "paused": True})
        production = self.modified(mode="production", order_create=True, order_verified=True,
                                   transfers=True, publish=True)
        await self.error("paused", production.call(CREATE, self.create_params(), "POST"))
        self.http.assert_not_awaited()
        self.http.return_value = reply({"code": "0", "tracking_list": []})
        await production.call(TRACK, {"trade_id": 42})
        self.http.assert_awaited_once()

    async def test_t13_pause_and_resume_during_refresh_requires_new_validation(self):
        await self.connect()
        self.now += 6500

        async def interrupted(request):
            self.assertEqual(str(request.url), BASE + "/auth/token/refresh")
            await self.db.primacop_controls.insert_one({"_id": "production", "paused": False, "generation": 1})
            return reply(dict(self.fresh, access_token=secrets.token_urlsafe(),
                              refresh_token=secrets.token_urlsafe()))

        self.http.side_effect = interrupted
        production = self.modified(mode="production", order_create=True, order_verified=True,
                                   transfers=True, publish=True)
        await self.error("paused", production.call(CREATE, self.create_params(), "POST"))
        self.http.assert_awaited_once()
