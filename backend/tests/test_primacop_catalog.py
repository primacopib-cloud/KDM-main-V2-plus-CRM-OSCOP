"""Recette T05 à T08. API remplacée et MongoDB en mémoire, aucune vente externe."""
import asyncio
import copy
import json
import os
import secrets
import unittest
from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from pydantic import ValidationError

from primacop.catalog import Catalog, local_id, safe_edit, usable
from primacop.fulfillment import Address, Fulfillment, destination, options
from primacop.gateway import AlibabaError
from primacop.orders import _digest
from primacop.pricing import Destination, Quote, calculate, unit_cost
from primacop.products import (
    CREATE, TRACK, Edit, FREIGHT, INFO, LIST, SEARCH, SHIP, STOCK, Sourcing, Variant, image_url, normalize,
)
from primacop.settings import CALLBACK, MODEL, ZONE, now, pause

PID = "16000000000001"
SKU = "100000000001"
IDENTITY = Variant(product_id=PID, sku_id=SKU)


def quote(**changes):
    values = dict(quantity=1, postal_code="97139", delivery_mode="direct", rate="1",
                  fx_source="Simulation en euros", freight="6", insurance="1", duties="1",
                  octroi="1", handling="1", last_mile="1", other="1", price_type="markup",
                  percent="25", min_margin="10", vat_percent="8.5", incoterm="DAP",
                  carrier="Transporteur fictif", carrier_code="DEMO", days=8, reference="TEST",
                  validated=True, all_included=True)
    return Quote(**{**values, **changes})


def details():
    return dict(product_id=PID, title="Box <b>20</b>", description="<p>Sample &amp; test</p>",
                status="PRODUCT_ONLINE", supplier="Fournisseur test", eCompanyId="S-1",
                main_image="https://sc04.alicdn.com/demo.jpg", min_order_quantity="1",
                wholesale_trade={"batch_number": "1"}, currency="EUR", skus=[{
                    "sku_id": SKU, "unit": "Piece", "cost_origin_price": "22.00",
                    "cost_discount_price": "20.00", "cost_price_currency": "EUR",
                    "status": "NORMAL", "sku_attr_list": [
                        {"attr_name_desc": "Color", "attr_value_desc": "Blue"}],
                }])


def inventory(count="25"):
    return [{"shipping_from": "US", "inventory_list": [
                {"product_id": PID, "sku_id": SKU, "inventory_count": "300"}]},
            {"shipping_from": "CN", "inventory_list": [
                {"product_id": "002", "sku_id": SKU, "inventory_count": "79"},
                {"product_id": PID, "sku_id": "003", "inventory_count": "86"},
                {"product_id": PID, "sku_id": SKU, "inventory_count": count}]}]


def edit(**changes):
    values = dict(title_fr="<p>Boîte française</p>", description_fr="Article de démonstration",
                  category_id="test", rights_ok=True, compliance_ok=True, media_ok=True,
                  regulated=False, documents_ok=False, image="https://sc04.alicdn.com/demo.jpg")
    return safe_edit(Edit(**{**values, **changes}))


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.row = normalize(PID, details(), inventory())[0]

    def test_t05_exact_product_variant_and_origin(self):
        self.assertEqual(self.row["product_id"], PID)
        self.assertEqual(self.row["sku_id"], SKU)
        self.assertEqual(self.row["stock"], 25)
        self.assertEqual(self.row["price"], "20.00")
        self.assertEqual(self.row["supplier_id"], "S-1")
        self.assertEqual(self.row["label"], "Color Blue")
        self.assertEqual(self.row["description"], "Sample & test")
        self.assertEqual(self.row["title"], "Box 20")
        with self.assertRaises(HTTPException):
            normalize("999", details(), inventory())
        self.assertIsNone(normalize(PID, details(), inventory("unknown"))[0]["stock"])
        self.assertIsNone(normalize(PID, details(), [inventory()[0]])[0]["stock"])
        self.assertEqual(normalize(PID, dict(details(), status="OFFLINE"), inventory())[0]["stock"], 0)

    def test_t05_moq_multiples_tiers_currency_and_unknown_stock(self):
        product = dict(self.row, moq=2, multiple=2,
                       tiers=[dict(min=2, max=6, price="12.50", currency="EUR"),
                              dict(min=10, max=20, price="8.99", currency="EUR")])
        self.assertEqual(unit_cost(product, 4), Decimal("12.50"))
        self.assertEqual(unit_cost(product, 10), Decimal("8.99"))
        for qty in (1, 3, 8, 24, 50):
            with self.assertRaises(HTTPException):
                unit_cost(product, qty)
        for changes in ({"stock": None}, {"stock": 0}, {"currency": "USD"}, {"moq": None}):
            with self.assertRaises(HTTPException):
                unit_cost(dict(product, **changes), 4)

    def test_t06_html_and_untrusted_image(self):
        self.assertEqual(edit()["title_fr"], "Boîte française")
        for url in ("javascript:alert(1)", "http://sc04.alicdn.com/demo", "https://alicdn.com.invalid/a",
                    "https://localhost/a", "https://user:pass@sc04.alicdn.com/a"):
            self.assertEqual(image_url(url), "")
            with self.assertRaises(HTTPException):
                edit(image=url)

    def test_t07_groupage_and_destination(self):
        for changes in (dict(delivery_mode="groupage", warehouse=""),
                        dict(delivery_mode="groupage", warehouse="Entrepôt test", validated=False),
                        dict(validated=False), dict(postal_code="97133"), dict(postal_code="97150")):
            with self.assertRaises(HTTPException):
                calculate(self.row, quote(**changes))
        with self.assertRaises(ValidationError):
            Destination(quantity=1, postal_code="75001")
        with self.assertRaises(ValidationError):
            Destination(quantity=True, postal_code="97139")
        grouped = calculate(self.row, quote(delivery_mode="groupage", warehouse="Entrepôt test"))
        self.assertEqual(grouped["delivery_mode"], "groupage")

    def test_t07_malformed_options_do_not_imply_free_or_available_freight(self):
        offer = {"destination_country": "GP", "vendor_code": "DEMO", "trade_term": "DAP",
                 "delivery_time": "4~8", "fee": {"amount": "5.00", "currency": "EUR"}}
        invalid = [None, offer, dict(offer, dispatch_country="US"), dict(offer, dispatch_country="CN",
                   delivery_time="8~4"), dict(offer, dispatch_country="CN", trade_term="")]
        invalid += [dict(offer, dispatch_country="CN", fee={"amount": v, "currency": "EUR"})
                    for v in (None, "-0.01", "NaN", "1e1000", "∞", "2,50", "abc", False)]
        self.assertEqual(options({"value": invalid}, "GP"), [])
        zero = dict(offer, dispatch_country="CN", fee={"amount": "0", "currency": "EUR"})
        self.assertEqual(options({"value": [zero]}, "GP")[0]["amount"], "0")

    def test_t08_reference_prices_margin_ceiling_and_vat(self):
        markup = calculate(self.row, quote())
        self.assertEqual(markup["total_eur_cents"], 3200)
        self.assertEqual(markup["unit_price_cents"], 4000)
        self.assertEqual(markup["margin_cents"], 800)
        self.assertEqual(markup["total_ttc_cents"], 4340)
        rate = calculate(self.row, quote(price_type="margin", min_margin="25"))
        self.assertEqual(rate["unit_price_cents"], 4267)
        self.assertEqual(rate["margin_cents"], 1067)
        self.assertGreaterEqual(100 * rate["margin_cents"], 25 * rate["subtotal_ht_cents"])
        with self.assertRaises(HTTPException):
            calculate(self.row, quote(price_type="margin", percent="100"))
        with self.assertRaises(HTTPException):
            calculate(self.row, quote(min_margin="20.01"))

    def test_t08_total_freight_counted_once_and_fx_direction(self):
        measured = calculate(dict(self.row, currency="USD"), quote(quantity=2, rate="0.9"))
        self.assertEqual(measured["total_cents"], 4000)
        self.assertEqual(measured["total_eur_cents"], 4800)
        self.assertEqual(measured["unit_price_cents"], 3000)
        self.assertEqual(measured["margin_cents"], 1200)
        with self.assertRaises(HTTPException):
            calculate(self.row, quote(rate="0.85"))
        for changes in (dict(rate=0), dict(freight=None), dict(octroi=-1), dict(duties="NaN")):
            with self.assertRaises(ValidationError):
                quote(**changes)


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMongoMockClient().catalogue_test
        self.cfg = dict(mode="production", enabled=True, vendor_id="vendeur-test",
                        publish=True, order_create=True, transfers=True, order_verified=True,
                        redirect_uri=CALLBACK, app_key="506472", app_secret=secrets.token_urlsafe(),
                        token_key=Fernet.generate_key().decode())
        self.gateway = AsyncMock()
        self.gateway.status.return_value = {"connected": True, "account_ref": "acheteur-test"}
        self.product, self.stock = details(), inventory()
        self.gateway.call.side_effect = self.fake_api
        self.catalog = Catalog(self.db, self.cfg, self.gateway)
        await self.db.categories.insert_one({"id": "test", "name": "Test", "is_active": True})
        await self.db.vendors.insert_one({"id": "vendeur-test", "status": "approved",
                                          "siret": "43323070300020"})

    async def fake_api(self, path, params):
        if path == LIST:
            self.assertEqual(params, {"query_req": {"size": 5, "index": 0, "product_type": "crossborder"}})
            data = [int(PID)]
        elif path == INFO:
            self.assertEqual(params["query_req"]["product_id"], int(PID))
            self.assertEqual(params["query_req"]["ship_to_country"], "GP")
            data = self.product
        elif path == STOCK:
            self.assertEqual(params["inv_req"], {"product_id": int(PID), "shipping_from": "CN", "ship_to": "GP"})
            data = self.stock
        elif path == SEARCH:
            req = params["param0"]
            self.assertEqual((req["index"], req["size"], req["shipToCountry"]), (1, 5, "GP"))
            self.assertEqual((req["searchScope"], req["productType"]), ("dropshipping", "crossborder"))
            return {"code": "0", "result": {"code": "200", "data": {
                "products": [{"product_id": PID}], "pagination": {"total_product_count": "12"}}}}
        else:
            self.fail(f"Opération inattendue {path}")
        return {"code": "0", "result": {"result_code": "200", "result_total": "1",
                                         "result_data": copy.deepcopy(data)}}

    async def ready(self, catalog=None, **changes):
        catalog = catalog or self.catalog
        row = (await catalog.load([IDENTITY]))["items"][0]
        row = await catalog.revise(row, edit(**changes))
        return await catalog.quote(row["id"], quote())

    async def test_t05_real_contract_fakes_and_search_denied(self):
        source = Sourcing(self.gateway, False)
        listing = await source.search()
        self.assertEqual((listing["total"], listing["items"][0]["sku_id"]), (1, SKU))
        self.assertEqual((await source.search("box"))["total"], 12)

        async def limited(path, params):
            if path == SEARCH:
                raise AlibabaError("permission", "Recherche non autorisée.")
            return await self.fake_api(path, params)
        self.gateway.call.side_effect = limited
        with self.assertRaises(AlibabaError):
            await source.search("box")
        self.assertEqual((await source.search(PID))["items"][0]["stock"], 25)

    async def test_t06_simulation_isolated_from_actual_products(self):
        demo = Catalog(self.db, dict(self.cfg, mode="simulation", vendor_id="simulation"), self.gateway)
        item = Variant(product_id="9001", sku_id="900101")
        row = (await demo.load([item]))["items"][0]
        await demo.revise(row, edit(image=""))
        await demo.quote(row["id"], quote())
        self.assertEqual((await demo.publish(row["id"]))["status"], "published")
        for name in ("products", "zone_prices", "zone_stocks", "primacop_products"):
            self.assertEqual(await self.db[name].count_documents({}), 0)
        self.gateway.call.assert_not_awaited()
        self.gateway.status.assert_not_awaited()

    async def test_t06_repeat_import_preserves_private_draft_and_local_edits(self):
        first, second = await asyncio.gather(self.catalog.load([IDENTITY]), self.catalog.load([IDENTITY]))
        a, b = first["items"][0], second["items"][0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["status"], "draft")
        await self.catalog.revise(a, edit())
        with self.assertRaises(HTTPException):
            await self.catalog.revise(b, edit(title_fr="Écrasement concurrent"))
        self.product["title"] = "New original title"
        row = (await self.catalog.load([IDENTITY]))["items"][0]
        self.assertEqual(row["title_fr"], "Boîte française")
        self.assertEqual(await self.db.primacop_products.count_documents({}), 1)
        self.assertEqual(await self.db.products.count_documents({}), 0)
        other = Catalog(self.db, dict(self.cfg, vendor_id="other"), self.gateway)
        with self.assertRaises(HTTPException):
            await other.one(a["id"])

    async def test_t06_publication_requires_evidence_and_active_vendor(self):
        row = await self.ready(regulated=True)
        for field in ("documents_ok", "rights_ok", "compliance_ok", "media_ok"):
            row = await self.catalog.revise(row, edit(**{"regulated": True, "documents_ok": True, field: False}))
            with self.assertRaises(HTTPException):
                await self.catalog.publish(row["id"])
        row = await self.catalog.revise(row, edit())
        await self.db.vendors.update_one({}, {"$set": {"status": "inactive"}})
        with self.assertRaises(HTTPException):
            await self.catalog.publish(row["id"])
        await self.db.vendors.update_one({}, {"$set": {"status": "approved", "siret": "00000000000000"}})
        with self.assertRaises(HTTPException):
            await self.catalog.publish(row["id"])
        self.assertEqual(await self.db.products.count_documents({}), 0)

    async def test_t06_read_only_never_publishes(self):
        read = Catalog(self.db, dict(self.cfg, mode="lecture"), self.gateway)
        row = await self.ready(read)
        with self.assertRaises(HTTPException):
            await read.publish(row["id"])
        self.assertEqual(await self.db.products.count_documents({}), 0)

    async def test_t06_balance_due_on_arrival_prevents_publication(self):
        row = await self.ready()
        await self.catalog.quote(row["id"], quote(all_included=False))
        with self.assertRaises(HTTPException):
            await self.catalog.publish(row["id"])
        self.assertEqual(await self.db.products.count_documents({}), 0)

    async def test_t06_existing_offer_protected_in_read_mode_and_account_isolation(self):
        row = await self.catalog.publish((await self.ready())["id"])
        read = Catalog(self.db, dict(self.cfg, mode="lecture"), self.gateway)
        self.stock = inventory("3")
        with self.assertRaises(HTTPException):
            await read.sync_one(row)
        with self.assertRaises(HTTPException):
            await read.suspend(row["id"])
        self.assertEqual((await self.db.zone_stocks.find_one({}))["quantity_available"], 25)
        self.assertEqual((await self.catalog.one(row["id"]))["status"], "published")
        self.gateway.status.return_value = {"connected": True, "account_ref": "another-buyer"}
        self.assertEqual((await self.catalog.all())["items"], [])
        with self.assertRaises(HTTPException):
            await self.catalog.one(row["id"])

    async def test_t07_estimate_filters_france_and_uses_guadeloupe(self):
        service = Fulfillment(self.catalog)
        row = await self.ready()
        request = Destination(quantity=1, postal_code="97139")
        offer = {"destination_country": "FR", "dispatch_country": "CN",
                 "vendor_code": "DEMO", "trade_term": "DAP", "delivery_time": "4~8",
                 "fee": {"amount": "6.00", "currency": "EUR"}}
        self.gateway.call.side_effect = None
        self.gateway.call.return_value = {"code": "0", "value": [offer]}
        blocked = await service.estimate(row, request)
        self.assertEqual(blocked["options"], [])
        self.assertEqual(blocked["message"], "Livraison à confirmer")
        self.gateway.call.assert_awaited_with(FREIGHT, {"destination_country": "GP",
            "dispatch_location": "CN", "quantity": 1, "zip_code": "97139", "product_id": int(PID)}, "POST")
        self.gateway.call.return_value = {"code": "0", "value": [offer, dict(offer, destination_country="GP")]}
        eligible = await service.estimate(row, request)
        self.assertEqual(len(eligible["options"]), 1)
        self.assertEqual(eligible["options"][0]["days"], 8)

    async def test_t07_groupage_checks_price_stock_and_warehouse_in_china(self):
        service = Fulfillment(self.catalog)
        initial = await self.ready()
        await self.catalog.quote(initial["id"], quote(delivery_mode="groupage", warehouse="Démo"))
        row = await self.catalog.publish(initial["id"])
        address = Address(contact="Démo", street="Voie fictive", city="Les Abymes",
                          postal_code="97139", phone="+590000000000")
        depot = dict(name="Démo", approved=True, contact_person="Test", city="Test", zip="000000",
                     address="Voie de test", telephone={"country": "86", "number": "00000000000"})
        data = {"code": "0", "value": [{"destination_country": "CN", "vendor_code": "DEMO",
                "dispatch_country": "CN", "trade_term": "DAP", "delivery_time": "1-4",
                "fee": {"amount": "6", "currency": "EUR"}}]}
        self.gateway.call.reset_mock()
        self.gateway.call.side_effect = [
            {"result": {"result_code": "200", "result_data": self.product}},
            {"result": {"result_code": "200", "result_data": self.stock}}, data]
        with patch.dict(os.environ, {"ALIBABA_WAREHOUSE_CN": json.dumps(depot)}):
            _, shipment, _ = await service.verify(row, address)
        info, stock, freight = self.gateway.call.await_args_list
        self.assertEqual(info.args[1]["query_req"]["ship_to_country"], "CN")
        self.assertEqual(stock.args[1]["inv_req"]["ship_to"], "CN")
        self.assertEqual(freight.args[1]["address"]["zip"], depot["zip"])
        self.assertEqual(shipment["country_code"], "CN")
        self.assertNotIn(address.phone, repr(shipment))

    async def test_t07_advanced_freight_final_recheck_and_refusal(self):
        service = Fulfillment(self.catalog)
        row = await self.catalog.publish((await self.ready())["id"])
        address = Address(contact="Démo", street="Voie fictive", city="Les Abymes",
                          postal_code="97139", phone="+590000000000")
        offer = {"destination_country": "GP", "dispatch_country": "CN",
                 "vendor_code": "DEMO", "trade_term": "DAP", "delivery_time": "4~8",
                 "fee": {"amount": "6.00", "currency": "EUR"}}

        async def final_check(path, params, method="GET"):
            if path != SHIP:
                return await self.fake_api(path, params)
            self.assertEqual(method, "POST")
            self.assertEqual(params["address"]["zip"], "97139")
            self.assertEqual(params["destination_country"], "GP")
            self.assertNotIn(address.phone, repr(params))
            self.assertNotIn(address.contact, repr(params))
            self.assertEqual(params["logistics_product_list"], [
                {"product_id": int(PID), "sku_id": int(SKU), "quantity": 1}])
            return {"code": "0", "value": [offer]}

        self.gateway.call.side_effect = final_check
        _, shipment, _ = await service.verify(row, address)
        self.assertEqual(shipment["country_code"], "GP")
        offer["fee"]["amount"] = "6.01"
        with self.assertRaises(HTTPException):
            await service.verify(row, address)
        offer["fee"]["amount"] = "6.00"
        self.product["skus"][0]["sku_attr_list"][0]["attr_value_desc"] = "Autre variante"
        with self.assertRaises(HTTPException):
            await service.verify(row, address)
        self.product = details()
        await self.db.zone_stocks.update_one({}, {"$set": {"quantity_reserved": 25}})
        with self.assertRaises(HTTPException):
            await service.verify(row, address)
        with patch.dict(os.environ, {"ALIBABA_WAREHOUSE_CN": "{}"}):
            with self.assertRaises(HTTPException):
                destination(address, dict(row["quote"], delivery_mode="groupage", warehouse="Non validé"))

    async def test_t06_product_zone_price_and_stock_then_suspend(self):
        initial = await self.ready()
        row = await self.catalog.publish(initial["id"])
        pid = local_id(row)
        product = await self.db.products.find_one({"id": pid})
        self.assertEqual((product["status"], product["sale_model"], product["vendor_id"]),
                         ("ACTIVE", MODEL, "vendeur-test"))
        self.assertEqual(product["alibaba_draft_id"], row["id"])
        self.assertEqual(product["countries"], ["GP"])
        self.assertFalse(product["visitor_visible"])
        self.assertNotIn("price", product)
        zone = {"product_id": pid, "zone_code": ZONE}
        self.assertEqual((await self.db.zone_prices.find_one(zone))["price_ht_cents"], 4000)
        self.assertEqual((await self.db.zone_stocks.find_one(zone))["quantity_available"], 25)
        await self.catalog.suspend(row["id"])
        self.assertFalse((await self.db.zone_prices.find_one(zone))["is_active"])
        self.assertEqual((await self.db.products.find_one({"id": pid}))["status"], "OUT_OF_STOCK")
        await self.catalog.publish(row["id"])
        self.assertEqual((await self.db.products.find_one({"id": pid}))["sku"], product["sku"])
        self.assertEqual(await self.db.products.count_documents({"id": pid}), 1)

    async def test_t07_expired_quote_stock_and_no_warehouse(self):
        row = await self.ready()
        expired = (now() - timedelta(minutes=1)).isoformat()
        samples = (dict(row, stock_until=expired), dict(row, stock=None), dict(row, stock=0),
                   dict(row, quote=dict(row["quote"], expires_at=expired)))
        for sample in samples:
            with self.assertRaises(HTTPException):
                usable(sample)
        with self.assertRaises(HTTPException):
            await self.catalog.quote(row["id"], quote(delivery_mode="groupage"))
        await self.catalog.revise(row, {"stock_until": expired})
        with self.assertRaises(HTTPException):
            await self.catalog.publish(row["id"])

    async def test_t07_sync_retains_text_and_suspends_changed_price(self):
        row = await self.catalog.publish((await self.ready())["id"])
        self.stock = inventory("11")
        self.product["title"] = "Updated title"
        self.assertTrue(await self.catalog.sync_one(row))
        updated = await self.catalog.one(row["id"])
        self.assertEqual(updated["title_fr"], "Boîte française")
        self.assertEqual(updated["quote"], row["quote"])
        self.assertEqual((await self.db.zone_stocks.find_one({}))["quantity_available"], 11)
        self.product["skus"][0]["cost_discount_price"] = "24.40"
        self.assertFalse(await self.catalog.sync_one(updated))
        after = await self.catalog.one(row["id"])
        self.assertIsNone(after["quote"])
        self.assertEqual(after["status"], "suspended")
        self.assertFalse((await self.db.zone_prices.find_one({}))["is_active"])

    async def test_t07_changed_supplier_requires_fresh_approval(self):
        row = await self.catalog.publish((await self.ready())["id"])
        self.product["eCompanyId"] = "another-supplier"
        self.assertFalse(await self.catalog.sync_one(row))
        after = await self.catalog.one(row["id"])
        self.assertFalse(after["compliance_ok"])
        self.assertFalse(after["online"])
        self.assertEqual(after["status"], "suspended")

    async def test_t13_interrupted_publication_cannot_become_sellable(self):
        row = await self.ready()
        await pause(self.db, self.cfg, True)
        with self.assertRaises(HTTPException):
            await self.catalog.publish(row["id"])
        self.assertEqual(await self.db.products.count_documents({"status": "ACTIVE"}), 0)
        self.assertEqual(await self.db.zone_prices.count_documents({"is_active": True}), 0)

    async def test_t11_signed_snapshot_and_missing_trade_id(self):
        service = Fulfillment(self.catalog)
        row = await self.catalog.publish((await self.ready())["id"])
        address = Address(contact="Démo", street="Voie fictive", city="Les Abymes",
                          postal_code="97139", phone="+590000000000")
        cipher = Fernet(self.cfg["token_key"])
        def seal(obj):
            return cipher.encrypt(json.dumps(obj).encode()).decode()
        line = dict(product_id=local_id(row), sku="PAC-" + row["id"].replace("-", "").upper(),
                    alibaba_product_id=PID, variant_id=SKU, quantity=1)
        common = dict(account_id=row["account_id"], vendor_id=row["vendor_id"],
                      supplier_id=row["supplier_id"], draft_id=row["id"], quote=row["quote"],
                      destination="GP 97139", delivery_mode="direct")
        snap = dict(**line, **common, address={"sealed": seal(address.model_dump()),
                                             "shipment": seal(destination(address, row["quote"]))})
        await self.db.orders.insert_one({"id": "test", "primacop": snap})
        lot = dict(**common, id="PAC-DEMO", reference="PAC-DEMO", generation=0, items=[line],
                   payment_status="paid", status="sending", order_id="test", digest=_digest(snap))
        self.gateway.call.reset_mock()
        self.gateway.call.side_effect = None
        with self.assertRaises(AlibabaError):
            await service.send(dict(lot, items=[dict(line, quantity=2)]))
        self.gateway.call.assert_not_awaited()
        self.gateway.call.return_value = {"code": "0", "value": {"trade_id": None}}
        with self.assertRaises(AlibabaError) as error:
            await service.send(lot)
        self.assertTrue(error.exception.uncertain)
        self.gateway.call.assert_awaited_once()
        path, body, method = self.gateway.call.await_args.args
        self.assertEqual((path, method), (CREATE, "POST"))
        self.assertEqual(set(body), {"channel_refer_id", "logistics_detail", "product_list"})

    async def test_t12_trade_id_numeric_required_and_parcels_without_raw_data(self):
        service = Fulfillment(self.catalog)
        lot = {"account_id": "acheteur-test", "vendor_id": "vendeur-test"}
        for value in (None, "0", "-1", "3.14159", "SIM01", "1/2"):
            with self.assertRaises(HTTPException):
                await service.tracking(dict(lot, alibaba_order_id=value))
        self.gateway.call.assert_not_awaited()
        self.gateway.call.side_effect = None
        self.gateway.call.return_value = {"tracking_list": [
            {"carrier": "Demo", "tracking_number": "1", "current_event_code": "DELIVERED", "ignored": "x"},
            {"carrier": "Demo", "tracking_number": "2", "current_event_code": "SHIPPED"}]}
        result = await service.tracking(dict(lot, alibaba_order_id="123"))
        self.gateway.call.assert_awaited_once_with(TRACK, {"trade_id": 123})
        self.assertEqual(result["status"], "partial")
        self.assertNotIn("ignored", repr(result))
