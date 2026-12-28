"""Recette en mémoire. Aucune connexion MongoDB distante, aucun paiement ni appel réseau."""
import asyncio
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

from primacop.orders import Orders, PARTNER, record_payment


class Purchases(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMongoMockClient().primacop_test
        self.secret = os.urandom(24).hex()
        env = patch.dict(os.environ, {
            "STRIPE_MODE": "live", "ALIBABA_STRIPE_WEBHOOK_SECRET": self.secret,
            "STRIPE_KDMARCHE_ACCOUNT_ID": "acct_Demo", "STRIPE_KDMARCHE_LIVE_KEY": os.urandom(25).hex(),
        })
        env.start()
        self.addCleanup(env.stop)
        self.cfg = dict(mode="production", enabled=True, vendor_id="vendor1",
                        order_create=True, publish=True, order_verified=True, transfers=True)
        self.service = AsyncMock()
        self.s = Orders(self.db, self.cfg, self.service)
        self.quote = dict(quantity=2, unit_price_cents=4000, total_cents=4000, currency="EUR",
                          total_eur_cents=6400, margin_cents=1600, subtotal_ht_cents=8000,
                          tax_cents=680, total_ttc_cents=8680, validated=True, delivery_mode="direct",
                          expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat())
        snap = dict(vendor_id="vendor1", account_id="buyer1", supplier_id="seller1",
                    product_id="local1", sku="SKU-1", alibaba_product_id="999", variant_id="23",
                    quantity=2, quote=self.quote, delivery_mode="direct", destination="97139 GP",
                    recipient="Client", address={"address": "Confidentiel-test"}, draft_id="d1")
        item = dict(product_id="local1", sku="SKU-1", quantity=2, price_ht_cents=4000,
                    vendor_id="vendor1", sale_model=PARTNER)
        self.order = dict(id="o1", order_number="KDM-1", status="PENDING", payment_status="pending",
                          total_ttc_cents=8680, stripe_session_id="cs_live_Demo", items=[item],
                          org_id="org1", primacop=snap)
        await self.db.orders.insert_one(copy.deepcopy(self.order))
        await self.db.products.insert_one(dict(id="local1", sku="SKU-1", vendor_id="vendor1",
                                               sale_model=PARTNER, status="ACTIVE", alibaba_draft_id="d1"))
        await self.db.primacop_products.insert_one(dict(_id="d1", vendor_id="vendor1",
                                                      account_id="buyer1", supplier_id="seller1",
                                                      product_id="999", sku_id="23", status="published"))
        await self.db.vendors.insert_one(dict(id="vendor1", siret="43323070300020", status="approved"))
        self.service.requote.return_value = copy.deepcopy(self.quote)
        self.service.send.return_value = {"alibaba_order_id": "1234"}
        meta = {"order_id": "o1", "order_number": "KDM-1"}
        self.session = dict(id="cs_live_Demo", livemode=True, status="complete", mode="payment",
                            payment_status="paid", currency="eur", amount_total=8680,
                            client_reference_id="o1", payment_intent="pi_Demo", metadata=meta)
        self.charge = dict(livemode=True, paid=True, captured=True, amount=8680, amount_captured=8680,
                           amount_refunded=0, refunded=False, disputed=False, payment_intent="pi_Demo",
                           currency="eur", payment_method_details={"type": "card"})
        self.pi = dict(id="pi_Demo", livemode=True, amount=8680, amount_received=8680,
                       status="succeeded", currency="eur", metadata=meta, latest_charge=self.charge)
        self.owner = {"id": "acct_Demo"}
        self.calls = []
        client = httpx.AsyncClient

        def stub(request):
            self.calls.append(request.url.path)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "api.stripe.com")
            data = {"/v1/account": self.owner, "/v1/checkout/sessions/cs_live_Demo": self.session,
                    "/v1/payment_intents/pi_Demo": self.pi}[request.url.path]
            return httpx.Response(200, json=data)
        http_mock = patch("primacop.orders_payment.httpx.AsyncClient",
                          side_effect=lambda **kw: client(transport=httpx.MockTransport(stub), **kw))
        http_mock.start()
        self.addCleanup(http_mock.stop)

    async def webhook(self, kind="payment_intent.succeeded", obj=None, bad=False,
                      account="acct_Demo", livemode=True):
        event = dict(id="evt_" + kind.replace(".", "_"), object="event", type=kind, account=account,
                     livemode=livemode, data={"object": obj or self.pi})
        payload = json.dumps(event).encode()
        timestamp = str(int(time.time()))
        signature = hmac.new(self.secret.encode(), timestamp.encode() + b"." + payload,
                             hashlib.sha256).hexdigest()
        if bad:
            payload += b" "
        return await record_payment(self.db, payload, f"t={timestamp},v1={signature}")

    async def lot(self):
        await self.webhook()
        return (await self.s.prepare("o1", "admin"))[0]

    async def send(self):
        row = await self.lot()
        return await self.s.confirm(row["id"], "admin")

    async def test_simulation_without_access_to_business_data(self):
        self.cfg.update(mode="simulation")
        sandbox = Orders(self.db, self.cfg, self.service)
        before = await self.db.orders.find_one({})
        rows = await sandbox.simulate("admin")
        self.assertEqual({row["status"] for row in rows}, {"delivered", "uncertain"})
        self.assertEqual(rows[0]["quote"]["freight_cents"], 1200)
        self.assertEqual(before, await self.db.orders.find_one({}))
        self.assertEqual(await self.db.alibaba_lots.count_documents({}), 0)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.service.mock_calls)
        with self.assertRaises(HTTPException):
            await sandbox.confirm(rows[0]["id"], "admin")

    async def test_invalid_signature_account_or_environment(self):
        for bad in [{"bad": True}, {"account": "acct_Other"}, {"livemode": False}]:
            with self.assertRaises(HTTPException):
                await self.webhook(**bad)
        self.assertEqual(0, await self.db.alibaba_stripe_proofs.count_documents({}))

    async def test_local_payment_or_late_signed_event(self):
        await self.db.orders.update_one({}, {"$set": {"status": "CONFIRMED", "payment_status": "succeeded"}})
        with self.assertRaises(HTTPException):
            await self.s.prepare("o1", "admin")
        await self.webhook("checkout.session.async_payment_succeeded", self.session)
        result = await self.s.prepare("o1", "admin")
        self.assertEqual(result[0]["status"], "draft")
        self.assertNotIn("Confidentiel-test", str(result))
        self.assertNotIn("pi_Demo", str(result))

    async def test_duplicate_events_and_concurrent_preparations(self):
        await self.webhook("checkout.session.completed", self.session)
        await self.webhook()
        await self.webhook()
        rows = await asyncio.gather(*(self.s.prepare("o1", "admin") for _ in range(3)))
        self.assertEqual(len({r[0]["id"] for r in rows}), 1)
        self.assertEqual(1, await self.db.alibaba_stripe_proofs.count_documents({}))
        self.assertEqual(1, await self.db.alibaba_lots.count_documents({}))
        self.service.send.assert_not_awaited()

    async def test_direct_intent_without_session(self):
        await self.db.orders.update_one({}, {"$unset": {"stripe_session_id": ""},
                                             "$set": {"stripe_payment_intent_id": "pi_Demo"}})
        self.assertEqual((await self.lot())["status"], "draft")
        self.assertEqual(self.calls, ["/v1/account", "/v1/payment_intents/pi_Demo"])

    async def test_distinct_payments_on_same_order_require_review(self):
        row = await self.lot()
        await self.webhook("payment_intent.succeeded", {**self.pi, "id": "pi_Other"})
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.assertEqual((await self.s.list_orders())[0]["status"], "blocked")
        self.service.send.assert_not_awaited()

    async def test_open_review_cannot_be_bypassed_by_manual_prepare(self):
        await self.db.orders.update_one({}, {"$set": {"primacop_incident": "Examen"}})
        with self.assertRaises(HTTPException):
            await self.lot()
        self.assertFalse(self.calls)

    async def test_mixed_order_or_wrong_circuit(self):
        await self.webhook()
        for change in [{"items.0.vendor_id": "other"}, {"primacop.variant_id": ""},
                       {"items.0.sale_model": "OSCOP_DIRECT_RESALE"},
                       {"items": self.order["items"] * 2}, {"is_installment": True},
                       {"payment_method": "cod"}, {"status": "CANCELLED"}]:
            await self.db.orders.replace_one({}, copy.deepcopy(self.order))
            await self.db.orders.update_one({}, {"$set": change})
            with self.assertRaises(HTTPException):
                await self.s.prepare("o1", "admin")
        self.assertEqual(self.calls, [])

    async def test_modified_vendor_product(self):
        await self.db.products.update_one({}, {"$set": {"vendor_id": "other"}})
        with self.assertRaises(HTTPException):
            await self.lot()
        self.assertEqual(self.calls, [])

    async def test_partial_refund_dispute_redirect_account_or_session_errors(self):
        await self.webhook()
        for container, key, bad in [
            (self.owner, "id", "acct_Other"), (self.pi, "amount_received", 4300),
            (self.pi, "currency", "usd"), (self.pi, "livemode", False),
            (self.pi, "transfer_data", {"destination": "acct_Other"}),
            (self.charge, "refunded", True), (self.charge, "amount_refunded", 1),
            (self.charge, "disputed", True), (self.charge, "captured", False),
            (self.session, "client_reference_id", "order_other"),
        ]:
            with self.subTest(field=key), patch.dict(container, {key: bad}), self.assertRaises(HTTPException):
                await self.s.prepare("o1", "admin")
        self.assertEqual(0, await self.db.alibaba_lots.count_documents({}))

    async def test_fallback_key_rejected(self):
        with patch.dict(os.environ, STRIPE_KDMARCHE_LIVE_KEY="", STRIPE_LIVE_KEY="other"):
            with self.assertRaises(HTTPException):
                await self.lot()
        self.assertEqual(self.calls, [])

    async def test_refund_before_success_is_sticky(self):
        await self.webhook("charge.refunded", self.charge)
        with self.assertRaises(HTTPException):
            await self.lot()

    async def test_network_cut_double_click_and_reconciliation(self):
        row = await self.lot()
        ref = row["id"]
        self.service.send.side_effect = TimeoutError("ne pas exposer")
        results = await asyncio.gather(*(self.s.confirm(ref, "admin") for _ in range(2)),
                                       return_exceptions=True)
        self.service.send.assert_awaited_once()
        self.assertEqual(sum(isinstance(r, HTTPException) for r in results), 1)
        self.assertEqual((await self.s.list_orders())[0]["status"], "uncertain")
        self.assertNotIn("ne pas exposer", str(results))
        self.service.tracking.return_value = {}
        with self.assertRaises(HTTPException):
            await self.s.track(ref, "admin")
        with self.assertRaises(HTTPException):
            await self.s.confirm(ref, "admin")
        self.service.tracking.return_value = {"alibaba_order_id": "1234"}
        self.assertEqual((await self.s.track(ref, "admin"))["status"], "sent")
        self.service.send.assert_awaited_once()

    async def test_amount_change_or_modified_quote(self):
        row = await self.lot()
        self.service.requote.return_value["total_cents"] += 1
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.assertEqual((await self.s.list_orders())[0]["status"], "blocked")
        self.service.send.assert_not_awaited()

    async def test_paused_then_resumed_draft(self):
        row = await self.lot()
        await self.db.primacop_controls.insert_one({"_id": "production", "generation": 1})
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.service.send.assert_not_awaited()

    async def test_payment_rechecked_before_send(self):
        row = await self.lot()
        self.charge["refunded"] = True
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.service.send.assert_not_awaited()

    async def test_refund_before_dispatch_after_or_cancellation(self):
        row = await self.lot()
        await self.db.orders.update_one({}, {"$set": {"status": "CANCELLED"}})
        self.assertEqual((await self.s.reconcile(row["id"], "admin"))["status"], "blocked")
        self.service.send.assert_not_awaited()

    async def test_refund_after_dispatch_opens_after_sales(self):
        row = await self.send()
        await self.webhook("refund.created", self.charge)
        await self.webhook("refund.created", self.charge)
        updated = (await self.s.list_orders())[0]
        self.assertEqual(updated["after_sales"], "open")
        self.assertEqual(updated["payment_status"], "review")
        self.assertEqual(row["supplier_payment_status"], updated["supplier_payment_status"])
        self.assertEqual(len(updated["history"]), len(row["history"]) + 1)

    async def test_parcels_partial_then_complete_then_return(self):
        ref = (await self.send())["id"]
        async def parcel(number, state, progress):
            self.service.tracking.return_value = {
                "parcels": [dict(tracking_number=number, carrier="Transport", status=state,
                                 arbitrary="privé")], "status": progress}
            return await self.s.track(ref, "admin")
        a = await parcel("1", "delivered", "partial")
        self.assertEqual("partial", a["status"])
        self.assertEqual(a, await parcel("1", "delivered", "partial"))
        b = await parcel("2", "delivered", "delivered")
        self.assertEqual("delivered", b["status"])
        self.assertEqual(len(b["parcels"]), 2)
        customer = await self.s.customer("o1", "org1")
        self.assertEqual(set(customer), {"order_id", "status", "warehouse_received", "parcels"})
        self.assertNotIn("privé", str(customer))
        with self.assertRaises(HTTPException):
            await self.s.customer("o1", "other")
        self.assertEqual((await parcel("1", "returned", "partial"))["after_sales"], "open")

    async def test_groupage_is_not_final_delivery(self):
        await self.db.orders.update_one({}, {"$set": {
            "primacop.delivery_mode": "groupage", "primacop.quote.delivery_mode": "groupage"}})
        self.service.requote.return_value["delivery_mode"] = "groupage"
        ref = (await self.send())["id"]
        self.service.tracking.return_value = {
            "parcels": [{"tracking_number": "1", "carrier": "Transport", "status": "delivered"}],
            "status": "delivered"}
        row = await self.s.track(ref, "admin")
        self.assertTrue(row["warehouse_received"])
        self.assertEqual(row["status"], "partial")

    async def test_flags(self):
        for changes in ({"enabled": False}, {"mode": "lecture"}, {"mode": "invalid"}, {"order_create": False},
                        {"publish": False}, {"order_verified": False}, {"transfers": False}):
            with patch.dict(self.cfg, **changes), self.assertRaises(HTTPException):
                await self.s.confirm("lot", "admin")
        self.service.send.assert_not_awaited()

    async def test_periodic_job_late_event_activation_and_idempotent_billing(self):
        from primacop.orders_jobs import reconcile_sales, guard_generic_invoice

        with self.assertRaises(HTTPException):
            guard_generic_invoice(self.order)
        guard_generic_invoice({"id": "untouched"})
        self.assertEqual(await reconcile_sales(self.db, self.cfg, self.s), {"pending": 1})
        self.assertFalse(self.calls)
        await self.webhook()
        await self.db.orders.update_one({}, {"$unset": {"primacop_next_check": ""}})
        await asyncio.gather(*(reconcile_sales(self.db, self.cfg, self.s) for _ in range(2)))
        actual = await self.db.orders.find_one({})
        self.assertEqual(actual["status"], "PAID")
        self.assertEqual(actual["stripe_payment_intent_id"], "pi_Demo")
        self.assertEqual(actual["amount_paid_cents"], 8680)
        self.assertEqual(await self.db.alibaba_lots.count_documents({}), 1)
        await self.db.orders.update_one({}, {"$unset": {"primacop_next_check": ""}})
        self.assertEqual(await reconcile_sales(self.db, self.cfg, self.s), {"checked": 1})
        self.assertEqual(await self.db.alibaba_billing_tasks.count_documents({}), 1)
        self.assertEqual((await self.db.alibaba_billing_tasks.find_one({}))["status"], "pending")
        self.service.send.assert_not_awaited()

    async def test_periodic_refund_or_ineligible_sale(self):
        from primacop.orders_jobs import reconcile_sales

        await self.webhook()
        await reconcile_sales(self.db, self.cfg, self.s)
        self.charge["refunded"] = True
        await self.db.orders.update_one({}, {"$unset": {"primacop_next_check": ""}})
        self.assertEqual(await reconcile_sales(self.db, self.cfg, self.s), {"review": 1})
        self.assertEqual((await self.db.alibaba_lots.find_one({}))["status"], "blocked")
        self.assertEqual((await self.db.alibaba_billing_tasks.find_one({}))["status"], "review")
        self.service.send.assert_not_awaited()

    async def test_periodic_job_no_production_calls_in_other_modes(self):
        from primacop.orders_jobs import reconcile_sales

        await self.webhook()
        for change in ({"mode": "lecture"}, {"mode": "simulation"}, {"enabled": False}):
            with patch.dict(self.cfg, change):
                self.assertEqual({}, await reconcile_sales(self.db, self.cfg, self.s))
        self.assertFalse(self.calls)
        self.assertEqual((await self.db.orders.find_one({}))["status"], "PENDING")

    async def test_variant_must_match_mapping(self):
        await self.db.primacop_products.update_one({}, {"$set": {"sku_id": "unexpected"}})
        with self.assertRaises(HTTPException):
            await self.lot()
        self.assertFalse(self.calls)

    async def test_authorization_rejection_is_not_uncertain(self):
        from primacop.oauth import AlibabaError

        self.service.send.side_effect = AlibabaError("permission", "Droit de création refusé.")
        result = await self.send()
        self.assertEqual(result["status"], "rejected")
        self.assertIn("refusé", result["incident"])
        with self.assertRaises(HTTPException):
            await self.s.confirm(result["id"], "admin")
        self.service.send.assert_awaited_once()

    async def test_refund_arrives_during_price_validation(self):
        row = await self.lot()
        async def late_refund(_):
            await self.webhook("charge.refunded", self.charge)
            return self.quote
        self.service.requote.side_effect = late_refund
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.assertEqual((await self.s.list_orders())[0]["status"], "blocked")
        self.service.send.assert_not_awaited()

    async def test_lost_worker_result_is_not_resent(self):
        row = await self.lot()
        past = datetime.now(timezone.utc) - timedelta(minutes=11)
        await self.db.alibaba_lots.update_one({}, {"$set": {"status": "sending", "updated_at": past.isoformat()}})
        result = await self.s.reconcile(row["id"], "admin")
        self.assertEqual(result["status"], "uncertain")
        with self.assertRaises(HTTPException):
            await self.s.confirm(row["id"], "admin")
        self.service.send.assert_not_awaited()

    async def test_before_activation_no_lot_from_legacy_product(self):
        await self.db.orders.update_one({}, {"$unset": {"primacop": ""}})
        await self.webhook()
        self.assertEqual(await self.db.alibaba_stripe_proofs.count_documents({}), 0)

    async def test_old_cart_cannot_bypass_delivery_rules(self):
        from primacop.orders_legacy import guard_cart, guard_product, guard_generic_order

        guard_generic_order({"id": "legacy"})
        await self.db.products.insert_one({"id": "legacy"})
        guard_product({"id": "legacy"})
        await guard_cart(self.db, {"items": [{"product_id": "legacy"}]})
        for item in ({"id": "pac-test"}, {"id": "local1", "alibaba_draft_id": "d1"}):
            with self.assertRaises(HTTPException) as error:
                guard_product(item)
            self.assertEqual(error.exception.status_code, 409)
            with self.assertRaises(HTTPException) as error:
                await guard_cart(self.db, {"items": [{"product_id": "legacy"}, {"product_id": item["id"]}]})
            self.assertEqual(error.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            guard_generic_order(self.order)

    async def test_old_checkout_webhooks_and_invoice_cannot_modify_pilot(self):
        import checkout_common
        import checkout_handlers
        import routes_invoices

        await self.db.org_memberships.insert_one({"user_id": "u", "org_id": "org1"})
        await self.db.orders.insert_one({"id": "legacy", "org_id": "org1"})
        before = await self.db.orders.find_one({"id": "o1"})
        with patch.object(checkout_common, "db", self.db), patch.object(checkout_handlers, "db", self.db), \
                patch.object(routes_invoices, "db", self.db):
            for attempt in (checkout_common.get_order_with_access_check("o1", {"id": "u"}),
                            routes_invoices.generate_invoice_for_order("o1")):
                with self.assertRaises(HTTPException) as error:
                    await attempt
                self.assertEqual(error.exception.status_code, 409)
            await checkout_handlers.handle_checkout_completed(self.session)
            await checkout_handlers.handle_payment_succeeded(self.pi)
            await checkout_handlers.handle_payment_failed(self.pi)
            self.assertEqual(await self.db.orders.find_one({"id": "o1"}), before)
            self.assertEqual(await self.db.invoices.count_documents({}), 0)
            await checkout_handlers.handle_payment_failed({"metadata": {"order_id": "legacy"}})
            legacy, _ = await checkout_common.get_order_with_access_check("legacy", {"id": "u"})
            self.assertEqual(legacy["payment_status"], "failed")

    async def test_generic_order_response_redacts_private_fields(self):
        import importlib.util
        import sys
        from pathlib import Path
        from unittest.mock import MagicMock

        # Charger les vraies classes de réponse sans initialiser le serveur ni le fournisseur d'identité.
        modules = {m: MagicMock() for m in ("schema_v2", "abac_policy", "routes_catalog",
                                            "routes_sale_model", "role_guards", "charte_v33")}
        modules["routes_catalog"].get_current_user_catalog = lambda: {}
        path = Path(__file__).resolve().parents[1] / "routes_orders_v2.py"
        spec = importlib.util.spec_from_file_location("public_order_view", path)
        mod = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(mod)
        sample = {"private": "do-not-export"}
        item = dict(self.order["items"][0], product_name="Test", product_sku="SKU",
                    unit="PIECE", line_total_ht_cents=8000)
        data = dict(self.order, items=[item], items_count=1, tax_cents=680, subtotal_ht_cents=8000,
                    zone_code="GUADELOUPE", incoterm="DDP", pickup_location_id="",
                    created_at=datetime.now(timezone.utc), freight_quote=sample, carrier=sample,
                    logistics=sample, installment_plan=sample)
        output = (await mod._build_order_response(data)).model_dump()
        self.assertNotIn("primacop", output)
        self.assertNotIn("do-not-export", str(output))
        self.assertNotIn("Confidentiel-test", str(output))
        data.pop("primacop")
        self.assertEqual((await mod._build_order_response(data)).carrier, sample)
