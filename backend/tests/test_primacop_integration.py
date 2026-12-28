"""Contrats HTTP et isolation du paiement. Toutes les dépendances externes sont remplacées."""
import os
import secrets
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from mongomock_motor import AsyncMongoMockClient

from auth import get_current_user_id
from primacop.api import attach
from primacop.catalog import Catalog, local_id
from primacop.customer import Checkout, checkout, offer, session
from primacop.fulfillment import _unpack_address, destination
from primacop.jobs import indexes, run_once
from primacop.orders import _snapshot
from primacop.pricing import Quote, calculate
from primacop.products import sample
from primacop.settings import MODEL, CALLBACK, now
from datetime import timedelta


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMongoMockClient().primacop
        self.user = "demo"
        await self.db.users.insert_one(dict(id=self.user, role="SUPER_ADMIN"))
        await self.db.users.insert_one(dict(id="other", role="SUPER_ADMIN"))
        await self.db.users.insert_one(dict(id="vendor", role="VENDOR"))
        self.headers = {"X-Requested-With": "XMLHttpRequest", "origin": "https://centrale.objectifscopoutremer.com"}
        self.api = "/api/admin/alibaba"

    def client(self, mode="simulation"):
        app = FastAPI()
        with patch.dict(os.environ, {"ALIBABA_ENABLED": "true", "ALIBABA_MODE": mode,
                                     "ALIBABA_ADMIN_IDS": "demo,vendor"}, clear=True):
            attach(app, self.db)
        app.dependency_overrides[get_current_user_id] = lambda: self.user
        return httpx.AsyncClient(base_url="https://test.invalid", transport=httpx.ASGITransport(app=app))

    async def test_t01_off_without_keys_and_invalid_callback(self):
        async with self.client("invalid") as c:
            self.assertFalse((await c.get(self.api + "/status")).json()["enabled"])
            self.assertEqual((await c.post(self.api + "/connect", headers=self.headers)).status_code, 503)
            self.assertEqual((await c.get("/api/alibaba/callback")).status_code, 400)
            self.assertEqual((await c.post("/api/primacop/checkout", json={})).status_code, 404)
        async with self.client("production") as c:
            self.assertEqual((await c.post(self.api + "/connect", headers=self.headers)).status_code, 503)
        self.assertEqual(await self.db.orders.count_documents({}), 0)

    async def test_t02_no_access_even_by_url(self):
        async with self.client() as c:
            self.assertEqual((await c.post(self.api + "/pause", json={"paused": True})).status_code, 403)
            for identity in ("unknown", "vendor", "other"):
                self.user = identity
                self.assertEqual((await c.get(self.api + "/drafts")).status_code, 403)
                self.assertEqual((await c.post(self.api + "/sync", headers=self.headers)).status_code, 403)

    async def test_t06_simulation_sync_and_pause(self):
        async with self.client() as c:
            body = {"items": [{"product_id": "9001", "sku_id": "900101"}]}
            for _ in range(2):
                response = await c.post(self.api + "/import", json=body, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len((await c.get(self.api + "/drafts")).json()["items"]), 1)
            sync = await c.post(self.api + "/sync", headers=self.headers)
            self.assertEqual(sync.json()["updated"], 1)
            self.assertTrue((await c.get(self.api + "/status")).json()["last_sync"])
            self.assertEqual((await c.post(self.api + "/orders/simulate", headers=self.headers)).status_code, 200)
            await c.post(self.api + "/pause", json={"paused": True}, headers=self.headers)
            self.assertEqual((await c.post(self.api + "/sync", headers=self.headers)).status_code, 409)
            self.assertEqual((await c.post(self.api + "/orders/xyz/confirm", headers=self.headers, json={"reference": "xyz"})).status_code, 409)
        for collection in ("primacop_products", "products", "orders", "alibaba_lots", "zone_prices"):
            self.assertEqual(await self.db[collection].count_documents({}), 0)

    async def test_t13_locks_recover_after_restart(self):
        await indexes(self.db)
        await indexes(self.db)
        catalog = Catalog(self.db, {"vendor_id": "test", "mode": "production"}, AsyncMock())
        job = AsyncMock(return_value="OK")
        self.assertEqual(await run_once(catalog, "test", job, 60), "OK")
        self.assertIsNone(await run_once(catalog, "test", job, 60))
        await self.db.primacop_leases.update_one({}, {"$set": {"until": now() + timedelta(seconds=1)}})
        with self.assertRaises(HTTPException):
            await run_once(catalog, "test", job, 60, manual=True)
        self.assertEqual(job.await_count, 1)


class Customer(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMongoMockClient().checkout
        self.cfg = dict(mode="production", enabled=True, vendor_id="shop", app_key="506472",
                        app_secret=secrets.token_urlsafe(), redirect_uri=CALLBACK, publish=True,
                        transfers=True, order_create=True, order_verified=True, token_key=Fernet.generate_key())
        await self.db.vendors.insert_one(dict(id="shop", status="approved", siret="43323070300020"))
        self.row = sample("9001")[0]
        self.row.update(id=str(uuid4()), account_id="hash", vendor_id="shop", status="published",
                        title_fr="Produit test", stock_until=(now() + timedelta(hours=1)).isoformat())
        self.row["quote"] = calculate(self.row, Quote(
            quantity=1, postal_code="97139", delivery_mode="direct", rate="1", fx_source="Test",
            freight="6", insurance="1", duties="1", octroi="1", handling="1", last_mile="1", other="1",
            price_type="markup", percent="25", min_margin="10", vat_percent="8.5", incoterm="DDP",
            carrier="Transport", carrier_code="DEMO", days=8, reference="TEST", validated=True, all_included=True))
        self.view = offer(self.row)
        self.form = Checkout(product_id=local_id(self.row), accepted=True, quote_version=self.view["quote_version"],
                             request_id=uuid4(), address=dict(contact="Acheteur démo", city="Les Abymes",
                             postal_code="97139", street="Voie fictive", phone="+590000000000"))
        prod = dict(id=local_id(self.row), sku="PAC-01", name="Produit test", unit="PIECE", vendor_id="shop",
                    sale_model=MODEL, alibaba_draft_id=self.row["id"], status="ACTIVE")
        await self.db.products.insert_one(prod)
        await self.db.primacop_products.insert_one({"_id": self.row["id"], **self.row})
        self.service = AsyncMock()
        self.service.verify.return_value = (prod, destination(self.form.address, self.row["quote"]), 0)
        self.roles = AsyncMock(return_value={"items": [{"sale_model": MODEL, "product_id": prod["id"]}]})

    async def test_t07_t10_offer_checked_before_payment(self):
        self.assertFalse({"account_id", "margin_cents", "supplier_id", "product_price", "rate"} & set(self.view))
        stub = types.SimpleNamespace(build_roles_snapshot=self.roles)
        with patch.dict(sys.modules, {"routes_sale_model": stub}), \
             patch("primacop.customer._stripe_config"), \
             patch("primacop.customer.session", return_value=("cs_live_demo", "https://checkout.stripe.com/")) as start:
            async def submit():
                return await checkout(self.db, self.cfg, self.service, self.row, self.form, "buyer", "org")
            self.form.accepted = False
            with self.assertRaises(HTTPException):
                await submit()
            self.form.accepted = True
            self.row["quote"]["days"] = 9
            with self.assertRaises(HTTPException):
                await submit()
            start.assert_not_awaited()
            self.row["quote"]["days"] = 8
            result = await submit()
            self.assertEqual(result, await submit())
            self.assertEqual(await self.db.orders.count_documents({}), 1)
            order, snap, quote = await _snapshot(self.db, "shop", result["order_id"])
            self.assertEqual(order["payment_status"], "pending")
            self.assertEqual(quote["subtotal_ht_cents"], 4000)
            self.assertNotIn(self.form.address.street, str(order))
            self.assertEqual(_unpack_address(self.cfg["token_key"], snap)[0], self.form.address)
            self.assertEqual(await self.db.alibaba_lots.count_documents({}), 0)
            self.form.address.city = "Autre"
            with self.assertRaises(HTTPException):
                await submit()

    async def test_t10_wrong_merchant_prevents_session(self):
        calls = []

        def response(req):
            calls.append(req.url.path)
            return httpx.Response(200, json={"id": "different", "charges_enabled": True})

        client = httpx.AsyncClient(transport=httpx.MockTransport(response), base_url="https://mock.invalid/v1/")
        with patch("primacop.customer.httpx.AsyncClient", return_value=client), \
             patch("primacop.customer._stripe_config", return_value=("expected", secrets.token_urlsafe())):
            with self.assertRaises(HTTPException):
                await session(dict(id="id", order_number="TEST", total_ttc_cents=1000, primacop_checkout_until=1,
                                   items=[dict(product_name="test", quantity=1)]))
        self.assertEqual(calls, ["/v1/account"])
