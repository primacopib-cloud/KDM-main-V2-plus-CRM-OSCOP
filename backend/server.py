from fastapi import FastAPI, Request
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from db import set_database as set_shared_database
import os
import logging
from pathlib import Path

from subscriptions import seed_subscription_plans

ROOT_DIR = Path(__file__).parent
# Load .env WITHOUT override: platform-injected vars (MONGO_URL, DB_NAME in production)
# must always win. Only Stripe keys are selectively overridden from .env because the
# preview pod injects a placeholder STRIPE_API_KEY=sk_test_emergent at pod level.
load_dotenv(ROOT_DIR / '.env')
from dotenv import dotenv_values  # noqa: E402
_env_file_values = dotenv_values(ROOT_DIR / '.env')
for _stripe_key in (
    "STRIPE_API_KEY", "STRIPE_LIVE_KEY", "STRIPE_KDMARCHE_API_KEY",
    "STRIPE_KDMARCHE_LIVE_KEY", "STRIPE_WEBHOOK_SECRETS_OSCOP",
    "STRIPE_WEBHOOK_SECRETS_KDMARCHE", "STRIPE_MODE",
):
    if _env_file_values.get(_stripe_key):
        os.environ[_stripe_key] = _env_file_values[_stripe_key]

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'b2b_ess_db')]
set_shared_database(db)

# Create the main app
app = FastAPI(title="Communityplace B2B ESS API")


@app.get("/health")
async def root_health():
    """Root health endpoint for deployment readiness probes."""
    return {"status": "ok"}

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ============== CORE ROUTES (split from this file into routes_core_*.py) ==============
from routes_core_auth import auth_core_router
from routes_core_users import users_core_router
from routes_core_admin import admin_core_router
from routes_core_notifications import notifications_core_router
from routes_core_orgs import orgs_core_router

app.include_router(auth_core_router)
app.include_router(users_core_router)
app.include_router(admin_core_router)
app.include_router(notifications_core_router)
app.include_router(orgs_core_router)

# Import and include v2 routes (applications & billing split into dedicated modules)
from routes_v2 import api_v2_router, set_database
from routes_v2_applications import applications_v2_router, set_applications_v2_database
from routes_v2_billing import billing_v2_router, set_billing_v2_database
from routes_admin_orgs import admin_orgs_router, set_admin_orgs_database
from routes_sale_model import sale_model_router, set_sale_model_database, migrate_sale_model
from routes_purchase_resale import pr_router, set_purchase_resale_database
from routes_oscop_checkout import oscop_checkout_router, set_oscop_checkout_database
from routes_service_credits import sc_router, set_service_credits_database, seed_service_catalog
from routes_logiscop_ops import logiscop_ops_router, set_logiscop_ops_database
from routes_legal_pages import legal_pages_router, set_legal_pages_database, seed_legal_pages
from routes_fogedom import fogedom_router, set_fogedom_database
from routes_staff_roles import staff_roles_router, set_staff_roles_database
from routes_investor_space import investor_router, set_investor_space_database
from routes_privilege_packs import privilege_router, set_privilege_database
from auction_helpers import set_auction_database
from routes_auctions_admin import auctions_admin_router
from routes_auctions_member import auctions_member_router
from routes_freight_calc import freight_router, set_freight_database, seed_freight_rates, seed_air_rates
set_database(db)
set_applications_v2_database(db)
set_billing_v2_database(db)
set_admin_orgs_database(db)
set_sale_model_database(db)
set_purchase_resale_database(db)
set_oscop_checkout_database(db)
set_service_credits_database(db)
set_logiscop_ops_database(db)
set_legal_pages_database(db)
set_fogedom_database(db)
set_staff_roles_database(db)
set_investor_space_database(db)
set_privilege_database(db)
set_auction_database(db)
set_freight_database(db)
app.include_router(api_v2_router)
app.include_router(applications_v2_router)
from routes_adhesion_reminders import adhesion_reminders_router, set_adhesion_reminders_database
set_adhesion_reminders_database(db)
app.include_router(adhesion_reminders_router)
app.include_router(billing_v2_router)
app.include_router(admin_orgs_router)
app.include_router(sale_model_router)
app.include_router(pr_router)
app.include_router(oscop_checkout_router)
app.include_router(sc_router)
app.include_router(logiscop_ops_router)
app.include_router(legal_pages_router)
app.include_router(fogedom_router)
app.include_router(staff_roles_router)
app.include_router(investor_router)
app.include_router(privilege_router)
app.include_router(auctions_admin_router)
app.include_router(auctions_member_router)
app.include_router(freight_router)

# Import and include catalog routes (cart & orders split into dedicated modules)
from routes_catalog import catalog_router, set_catalog_database
from routes_cart_v2 import cart_router, set_cart_database
from routes_cart_suggestions import suggestions_router, set_suggestions_database
from routes_orders_v2 import orders_router, set_orders_database
from routes_product_reviews import reviews_router, set_reviews_database
from routes_incoterm_alerts import incoterm_alerts_router, set_incoterm_alerts_database
from routes_zone_stats import zone_stats_router, set_zone_stats_database
from routes_share import share_router, set_share_database
from routes_cta_stats import cta_stats_router, set_cta_stats_database
from routes_lang_stats import lang_stats_router, set_lang_stats_database
from routes_share_preview import share_preview_router, set_share_preview_database
from routes_pass_registration import pass_registration_router, pass_admin_router, set_pass_registration_database
from routes_pass_plans import pass_plans_router, set_pass_plans_database
set_catalog_database(db)
set_cart_database(db)
set_suggestions_database(db)
set_orders_database(db)
set_reviews_database(db)
set_incoterm_alerts_database(db)
set_zone_stats_database(db)
set_share_database(db)
set_cta_stats_database(db)
set_lang_stats_database(db)
set_share_preview_database(db)
set_pass_registration_database(db)
set_pass_plans_database(db)
app.include_router(catalog_router)
app.include_router(cart_router)
app.include_router(suggestions_router)
app.include_router(orders_router)
app.include_router(reviews_router)
app.include_router(incoterm_alerts_router)
app.include_router(zone_stats_router)
app.include_router(share_router)
app.include_router(cta_stats_router)
app.include_router(lang_stats_router)
app.include_router(share_preview_router)
app.include_router(pass_registration_router)
app.include_router(pass_admin_router)
app.include_router(pass_plans_router)

# Import and include GED (Document Management) routes
from routes_ged import ged_router, set_ged_database
from routes_ged_admin import ged_admin_router
set_ged_database(db)
app.include_router(ged_router)
app.include_router(ged_admin_router)

# Import and include Export routes
from routes_export import export_router, set_export_database
set_export_database(db)
app.include_router(export_router)

# Import and include Payment routes
from routes_payment import payment_router, set_payment_database
from routes_payment_sepa import payment_sepa_router
set_payment_database(db)
app.include_router(payment_router)
app.include_router(payment_sepa_router)

# Import and include SMS Signature routes
from routes_signature import signature_router, set_signature_database
from routes_signature_admin import signature_admin_router
set_signature_database(db)
app.include_router(signature_router)
app.include_router(signature_admin_router)

# Import and include Super Admin routes (activity & advanced stats split into modules)
from routes_superadmin import superadmin_router, set_superadmin_database
from routes_superadmin_activity import superadmin_activity_router, set_superadmin_activity_database
from routes_superadmin_stats import superadmin_stats_router, set_superadmin_stats_database
set_superadmin_database(db)
set_superadmin_activity_database(db)
set_superadmin_stats_database(db)
app.include_router(superadmin_router)
app.include_router(superadmin_activity_router)
app.include_router(superadmin_stats_router)

# Import and include Preparation routes (Zone-based preparation options)
from routes_preparation import preparation_router, set_preparation_database
set_preparation_database(db)
app.include_router(preparation_router)

# Import and include Admin Zones routes (CRUD zones + options)
from routes_admin_zones import admin_zones_router, set_admin_zones_database
from routes_admin_zones_public import admin_zones_public_router
set_admin_zones_database(db)
app.include_router(admin_zones_router)
app.include_router(admin_zones_public_router)

# Import and include B2B routes (checkout + prep options)
from routes_b2b import b2b_router, set_b2b_database
set_b2b_database(db)
app.include_router(b2b_router)

# Import and include Vendor routes (admin endpoints split into routes_vendor_admin)
from routes_vendor import vendor_router, set_vendor_database
from routes_vendor_media import vendor_media_router, set_vendor_media_database
from routes_vendor_admin import vendor_admin_router, set_vendor_admin_database
set_vendor_database(db)
set_vendor_media_database(db)
set_vendor_admin_database(db)
app.include_router(vendor_router)
app.include_router(vendor_media_router)
app.include_router(vendor_admin_router)

# Import and include OPA Bundle routes
from routes_opa_bundle import opa_bundle_router, set_opa_bundle_database
set_opa_bundle_database(db)
app.include_router(opa_bundle_router)

# Import and include Catalog Admin routes
from routes_catalog_admin import catalog_admin_router, set_catalog_admin_database
set_catalog_admin_database(db)
app.include_router(catalog_admin_router)

from routes_catalog_logistics_export import logistics_export_router, set_logistics_export_database
set_logistics_export_database(db)
app.include_router(logistics_export_router)

# Import and include Invoices routes
from routes_invoices import invoices_router, set_invoices_database
set_invoices_database(db)
app.include_router(invoices_router)

# Import and include Checkout routes
from routes_checkout import checkout_router, set_checkout_database
set_checkout_database(db)
app.include_router(checkout_router)

# Import and include PDF routes
from routes_pdf import pdf_router, set_pdf_database
set_pdf_database(db)
app.include_router(pdf_router)

# Import and include WebSocket routes
from routes_websockets import websocket_router, set_websocket_database
set_websocket_database(db)
app.include_router(websocket_router)

# Import and include LOGI'SCOP routes
from routes_logiscop import logiscop_router, set_logiscop_database
set_logiscop_database(db)
app.include_router(logiscop_router)

# Import and include V1 LOGI'SCOP routes (OpenAPI v1 endpoints)
from routes_v1_logiscop import v1_logiscop_router, set_v1_logiscop_database
from routes_v1_logiscop_orders import v1_logiscop_orders_router
set_v1_logiscop_database(db)
app.include_router(v1_logiscop_router)
app.include_router(v1_logiscop_orders_router)

# Import and include Contracts routes
from routes_contracts import contracts_router, set_contracts_database
set_contracts_database(db)
app.include_router(contracts_router)

# Import and include POD (Proof of Delivery) routes
from routes_pod import pod_router, set_pod_database
from routes_pod_sign import pod_sign_router
set_pod_database(db)
app.include_router(pod_router)
app.include_router(pod_sign_router)

# Import and include ESS Route (Tournées Mutualisées) routes
from routes_ess import ess_router, set_ess_database
set_ess_database(db)
app.include_router(ess_router)

# Import and include Admin ESS Routes (CRUD policies, rules, capacity — split into 3 modules)
from routes_admin_ess import admin_ess_router, set_admin_ess_database
from routes_admin_ess_rules import admin_ess_rules_router, set_admin_ess_rules_database
from routes_admin_ess_capacity import admin_ess_capacity_router, set_admin_ess_capacity_database
set_admin_ess_database(db)
set_admin_ess_rules_database(db)
set_admin_ess_capacity_database(db)
app.include_router(admin_ess_router)
app.include_router(admin_ess_rules_router)
app.include_router(admin_ess_capacity_router)

# Import and include User Preferences Routes (shortcuts)
from routes_user_prefs import user_prefs_router, set_user_prefs_database
from routes_user_prefs_favorites import user_prefs_favorites_router
set_user_prefs_database(db)
app.include_router(user_prefs_router, prefix="/api")
app.include_router(user_prefs_favorites_router, prefix="/api")

# Import and include Notifications History Routes
from routes_notifications_history import notifications_history_router, set_notifications_history_database
set_notifications_history_database(db)
app.include_router(notifications_history_router, prefix="/api")

# Import and include Shopping Lists Routes
from routes_shopping_lists import shopping_lists_router, set_shopping_lists_database
from routes_shopping_lists_items import shopping_lists_items_router
set_shopping_lists_database(db)
app.include_router(shopping_lists_router, prefix="/api")
app.include_router(shopping_lists_items_router, prefix="/api")

# Import and include Super Admin Plans & Credits Routes
from routes_admin_plans import admin_plans_router, set_admin_plans_database
from routes_admin_plans_credits import admin_plans_credits_router
from routes_wallet_packs_admin import wallet_packs_router, set_wallet_packs_database
set_admin_plans_database(db)
set_wallet_packs_database(db)
app.include_router(admin_plans_router, prefix="/api")
app.include_router(admin_plans_credits_router, prefix="/api")
app.include_router(wallet_packs_router)
from routes_email_previews import email_previews_router, set_email_previews_database
set_email_previews_database(db)
app.include_router(email_previews_router)
from routes_compliance_report import compliance_router, set_compliance_database
set_compliance_database(db)
app.include_router(compliance_router)


# Import and include LOLODRIVE by O'SCOP routes (PASS Vie Chère, UC, Lolo Points, Events, POS)
from routes_lolodrive_oscoop import lolodrive_router, set_lolodrive_database
from routes_lolodrive_pos import lolodrive_pos_router
from routes_lolodrive_points import lolodrive_points_router
from routes_lolodrive_manager import lolodrive_manager_router
from routes_relay_reviews import relay_reviews_router, set_relay_reviews_database
from routes_lolodrive_favorites import lolodrive_favorites_router
from routes_relay_products import relay_products_router
from routes_pos_insights import pos_insights_router
from routes_pos_counter import pos_counter_router
from routes_ticket_pdf import ticket_pdf_router
from routes_counter_refund import counter_refund_router
from routes_lolodrive_taxonomy import taxonomy_router
from routes_product_extras import product_extras_router
from routes_product_lots import product_lots_router
from routes_loyalty import loyalty_router
from routes_pos_operators import pos_operators_router
from routes_lolodrive_admin import lolodrive_admin_router, ensure_lolodrive_indexes
set_lolodrive_database(db)
app.include_router(lolodrive_router)
app.include_router(lolodrive_pos_router)
app.include_router(lolodrive_points_router)
app.include_router(lolodrive_manager_router)
app.include_router(relay_reviews_router)
app.include_router(lolodrive_favorites_router)
app.include_router(relay_products_router)
app.include_router(pos_insights_router)
app.include_router(pos_counter_router)
app.include_router(ticket_pdf_router)
app.include_router(counter_refund_router)
app.include_router(taxonomy_router)
app.include_router(product_extras_router)
app.include_router(product_lots_router)
app.include_router(loyalty_router)
app.include_router(pos_operators_router)
app.include_router(lolodrive_admin_router)
from routes_lolodrive_home import lolodrive_home_router, set_lolodrive_home_database
set_lolodrive_home_database(db)
app.include_router(lolodrive_home_router)
from routes_purchase_needs import purchase_needs_router, set_purchase_needs_database
set_purchase_needs_database(db)
app.include_router(purchase_needs_router)
from routes_product_financing import financing_router, set_product_financing_database
set_product_financing_database(db)
app.include_router(financing_router)

from routes_api_subscription import api_sub_router, set_api_subscription_database
set_api_subscription_database(db)
app.include_router(api_sub_router)
from routes_vendor_listings import vendor_listings_router, set_vendor_listings_database
set_vendor_listings_database(db)
app.include_router(vendor_listings_router)

# Import and include LOLODRIVE Stripe Checkout (hosted page) for PASS/Recharge/Order
from routes_lolodrive_checkout import (
    checkout_router as lolodrive_checkout_router,
    webhook_router as lolodrive_webhook_router,
    set_checkout_database as set_lolo_checkout_db,
    setup_checkout_indexes,
)
set_lolo_checkout_db(db)
app.include_router(lolodrive_checkout_router)
app.include_router(lolodrive_webhook_router)

# Import and include CRM O'SCOP Bridge routes (contacts, organisations, opportunités, dossiers, impact)
from routes_crm_oscoop import crm_router, set_crm_database, ensure_crm_indexes
set_crm_database(db)
app.include_router(crm_router)

# Import and include Emergent OAuth (Google social login via Emergent platform)
from routes_emergent_auth import router as emergent_auth_router, set_emergent_auth_database, setup_emergent_indexes
set_emergent_auth_database(db)
app.include_router(emergent_auth_router)

# Native Google OAuth (KDMARCHE own Google Cloud project — branding KDMARCHE)
from routes_google_auth import router as google_auth_router, set_google_auth_database, setup_google_auth_indexes
set_google_auth_database(db)
app.include_router(google_auth_router)

# Stripe Reconciliation (admin-only) — aggregated payments across KDMARCHE + O'SCOP accounts
from routes_stripe_reconciliation import (
    reconciliation_router as stripe_reconciliation_router,
    set_reconciliation_database,
)
set_reconciliation_database(db)
app.include_router(stripe_reconciliation_router)
from routes_stripe_health import stripe_health_router, set_stripe_health_database
set_stripe_health_database(db)
app.include_router(stripe_health_router)

# Brevo transactional webhooks (delivered/bounced metrics)
from routes_brevo_webhook import router as brevo_webhook_router, set_brevo_webhook_database, setup_brevo_webhook_indexes
set_brevo_webhook_database(db)
app.include_router(brevo_webhook_router)

# PASS lifecycle (auto-renew, referrals)
from routes_pass_lifecycle import router as pass_lifecycle_router, set_pass_lifecycle_database, setup_pass_lifecycle_indexes
set_pass_lifecycle_database(db)
app.include_router(pass_lifecycle_router)

# PASS Stripe Subscriptions (real recurring rebill)
from routes_pass_subscription import router as pass_subscription_router, set_pass_subscription_database, setup_pass_subscription_indexes
set_pass_subscription_database(db)
app.include_router(pass_subscription_router)

# GED ESS Bridge — connector to the external GED microservice (PostgreSQL/S3/audit)
# Does NOT replace the internal Mongo GED (/api/ged); namespace /api/ged-bridge/*
from routes_ged_bridge import (
    ged_bridge_router,
    set_ged_bridge_database,
    ensure_ged_bridge_indexes,
)
set_ged_bridge_database(db)
app.include_router(ged_bridge_router)

# Finance API Bridge — connector to the external finance-api microservice (PostgreSQL/ledger)
# Namespace /api/finance-bridge/* — admin-only
from routes_finance_bridge import (
    finance_bridge_router,
    set_finance_bridge_database,
    ensure_finance_bridge_indexes,
)
set_finance_bridge_database(db)
app.include_router(finance_bridge_router)

# Socle Connecteurs unifiés (multi-apps) — /api/connectors/*
from admin_guard import set_admin_guard_database
from connectors.base import set_connectors_database, ensure_connectors_indexes
from connectors.auto_sync import set_auto_sync_database
from routes_connectors import connectors_router, set_connectors_routes_database
set_admin_guard_database(db)
set_connectors_database(db)
set_auto_sync_database(db)
set_connectors_routes_database(db)
app.include_router(connectors_router)

# Activation explicite par configuration, aucune écriture fournisseur au démarrage.
from primacop.api import attach as attach_primacop
attach_primacop(app, db)
from connectors.iabois_sync import set_iabois_sync_database
set_iabois_sync_database(db)
from connectors.iabois_quotes import set_iabois_quotes_database
from connectors.health_watch import set_health_watch_database
set_iabois_quotes_database(db)
set_health_watch_database(db)
from routes_team_roles import team_router, set_team_roles_database
set_team_roles_database(db)
app.include_router(team_router)
from routes_taxonomy import taxonomy_router, set_taxonomy_database, seed_taxonomy
set_taxonomy_database(db)
from routes_activity_ticker import activity_ticker_router, set_activity_ticker_database
set_activity_ticker_database(db)
app.include_router(activity_ticker_router)
from routes_admin_payment_links import payment_links_router, set_payment_links_database
set_payment_links_database(db)
app.include_router(payment_links_router)
app.include_router(taxonomy_router)
from routes_team_space import team_space_router, admin_buyers_router, set_team_space_database
set_team_space_database(db)
app.include_router(team_space_router)
app.include_router(admin_buyers_router)
from vendor_credits import credits_router, set_vendor_credits_database, seed_credit_pricing
set_vendor_credits_database(db)
app.include_router(credits_router)
from routes_vendor_ai import vendor_ai_router, set_vendor_ai_database
set_vendor_ai_database(db)
app.include_router(vendor_ai_router)
from routes_public_stats import public_stats_router, set_public_stats_database
set_public_stats_database(db)
app.include_router(public_stats_router)
from credit_promotions import promotions_router, public_promotions_router, set_promotions_database
set_promotions_database(db)
app.include_router(promotions_router)
app.include_router(public_promotions_router)
from routes_credit_packs import credit_packs_router, credit_analytics_router, set_credit_packs_database, seed_credit_packs
set_credit_packs_database(db)
app.include_router(credit_packs_router)
app.include_router(credit_analytics_router)
from fastapi.responses import Response as _FileResp
from fastapi import HTTPException
_uploads_dir = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(os.path.join(_uploads_dir, "products"), exist_ok=True)


@app.get("/api/uploads/{upload_path:path}")
async def serve_upload(upload_path: str, request: Request):
    """Sert les fichiers uploadés : object storage (nouveaux) avec fallback disque (anciens). Supporte les Range requests (vidéo)."""
    from upload_storage import fetch_upload, mime_for_ext
    safe = os.path.normpath(upload_path).lstrip("/")
    if safe.startswith(".."):
        raise HTTPException(status_code=404, detail="Fichier non trouvé")
    local = os.path.join(_uploads_dir, safe)
    data = None
    ctype = mime_for_ext(safe.rsplit(".", 1)[-1])
    if os.path.isfile(local):
        with open(local, "rb") as fh:
            data = fh.read()
    else:
        try:
            data, ctype = await fetch_upload(safe)
        except Exception:
            raise HTTPException(status_code=404, detail="Fichier non trouvé")
    range_header = request.headers.get("range")
    total = len(data)
    if range_header and range_header.startswith("bytes="):
        try:
            spec = range_header[6:].split(",")[0].strip()
            start_s, _, end_s = spec.partition("-")
            start = int(start_s) if start_s else max(0, total - int(end_s))
            end = min(int(end_s), total - 1) if (start_s and end_s) else total - 1
            if start > end or start >= total:
                raise ValueError
            chunk = data[start:end + 1]
            return _FileResp(content=chunk, status_code=206, media_type=ctype, headers={
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(chunk)),
            })
        except ValueError:
            return _FileResp(content=b"", status_code=416, media_type=ctype,
                             headers={"Content-Range": f"bytes */{total}"})
    return _FileResp(content=data, media_type=ctype, headers={"Accept-Ranges": "bytes"})

# Alertes favoris (restock/promo) + routes admin stock & prix
from favorites_alerts import set_favorites_alerts_database
from routes_stock_admin import stock_admin_router, set_stock_admin_database
from routes_restock_alerts import restock_alerts_router, set_restock_alerts_database
from routes_investor_plans import investor_plans_router, set_investor_plans_database
from routes_investor_banking import investor_banking_router
set_favorites_alerts_database(db)
set_stock_admin_database(db)
set_restock_alerts_database(db)
set_investor_plans_database(db)
app.include_router(stock_admin_router)
app.include_router(restock_alerts_router)
app.include_router(investor_banking_router)
app.include_router(investor_plans_router)

# Centre d'alertes favoris (préférences par produit + historique)
from routes_favorites_alerts_center import favorites_alerts_center_router, set_favorites_alerts_center_database
set_favorites_alerts_center_database(db)
app.include_router(favorites_alerts_center_router, prefix="/api")

from vendor_monthly_report import vendor_reports_router, set_vendor_reports_database
set_vendor_reports_database(db)
app.include_router(vendor_reports_router)

from routes_crediscop import crediscop_router, set_crediscop_database
from routes_ai_chat import ai_chat_router, set_ai_chat_database
app.include_router(ai_chat_router)
set_ai_chat_database(db)
from routes_demandes_admin import demandes_admin_router, set_demandes_admin_database
app.include_router(demandes_admin_router)
set_demandes_admin_database(db)
from routes_vendor_onboarding import vendor_onboarding_router, set_vendor_onboarding_database
app.include_router(vendor_onboarding_router)
set_vendor_onboarding_database(db)
from vendor_suspension import vendor_suspension_router, set_vendor_suspension_database
app.include_router(vendor_suspension_router)
set_vendor_suspension_database(db)
from vendor_emails import set_vendor_emails_database
set_vendor_emails_database(db)
from routes_member_profiles import member_profiles_router, set_member_profiles_database
app.include_router(member_profiles_router)
set_member_profiles_database(db)

from routes_admin_spaces import admin_spaces_router, set_admin_spaces_database, cooper_public_router
app.include_router(admin_spaces_router)
app.include_router(cooper_public_router)
set_admin_spaces_database(db)
from routes_accounting import accounting_router, set_accounting_database
app.include_router(accounting_router)
set_accounting_database(db)
from vendor_invoice_pdf import vendor_invoices_router, my_invoices_router, set_vendor_invoices_database
app.include_router(vendor_invoices_router)
app.include_router(my_invoices_router)
set_vendor_invoices_database(db)

from cpc_ledger import set_cpc_ledger_database, ensure_cpc_indexes
from routes_cpc import cpc_router, set_cpc_database
from routes_cpc_admin import cpc_admin_router, set_cpc_admin_database
set_cpc_ledger_database(db)
set_cpc_database(db)
set_cpc_admin_database(db)
app.include_router(cpc_router)
app.include_router(cpc_admin_router)

from consultation_audit import set_audit_database
from routes_legal_matrix import legal_matrix_router, set_legal_matrix_database
from routes_consultations import consultations_router, set_consultations_database
set_audit_database(db)
set_legal_matrix_database(db)
set_consultations_database(db)
app.include_router(legal_matrix_router)
app.include_router(consultations_router)

from routes_bids import bids_router, set_bids_database
from routes_consultation_award import award_router, set_award_database
set_bids_database(db)
set_award_database(db)
app.include_router(bids_router)
app.include_router(award_router)
from routes_consultation_templates import templates_router, set_templates_database
from routes_cpc_subscriptions import cpc_subs_router, cpc_plans_admin_router, set_cpc_subs_database
from routes_cpc_recharge import recharge_router, set_recharge_database
from consultation_notify import set_notify_database
set_templates_database(db)
set_cpc_subs_database(db)
set_recharge_database(db)
set_notify_database(db)
app.include_router(templates_router)
app.include_router(cpc_subs_router)
app.include_router(cpc_plans_admin_router)
app.include_router(recharge_router)
from routes_benchmark import benchmark_router, set_benchmark_database
set_benchmark_database(db)
app.include_router(benchmark_router)
from routes_referral import referral_router, set_referral_database
from routes_liquidity import liquidity_router, set_liquidity_database
set_referral_database(db)
set_liquidity_database(db)
app.include_router(referral_router)
app.include_router(liquidity_router)
from routes_campaigns import campaigns_router, set_campaigns_database
from routes_cpc_export import cpc_export_router, set_cpc_export_database
set_campaigns_database(db)
set_cpc_export_database(db)
app.include_router(campaigns_router)
app.include_router(cpc_export_router)
from routes_prefs import prefs_router, set_prefs_database
set_prefs_database(db)
app.include_router(prefs_router)

from routes_buyer_tools import buyer_tools_router, set_buyer_tools_database
set_buyer_tools_database(db)
app.include_router(buyer_tools_router)

from routes_admin_territories import territories_router, set_territories_database
set_territories_database(db)
app.include_router(territories_router)

from routes_showcase import showcase_router, showcase_admin_router, set_showcase_database
set_showcase_database(db)
app.include_router(showcase_router)
app.include_router(showcase_admin_router)

from routes_api_keys import api_keys_router, set_api_keys_database
set_api_keys_database(db)
app.include_router(api_keys_router)

from routes_partner_dev import partner_dev_router, set_partner_dev_database
set_partner_dev_database(db)
app.include_router(partner_dev_router)

from erp_webhooks import set_webhooks_database
set_webhooks_database(db)

from routes_public_api import public_api_router, set_public_api_database
set_public_api_database(db)
app.include_router(public_api_router)

from routes_licenses import licenses_admin_router, licenses_public_router, set_licenses_database
set_licenses_database(db)
app.include_router(licenses_admin_router)
app.include_router(licenses_public_router)

from routes_price_schedule import price_schedule_router, set_price_schedule_database
set_price_schedule_database(db)
app.include_router(price_schedule_router)

from ai_agents_settings import ai_agents_router, set_ai_agents_database
set_ai_agents_database(db)
app.include_router(ai_agents_router)

from routes_prospectia import prospectia_router, prospectia_public_router, set_prospectia_database
set_prospectia_database(db)
app.include_router(prospectia_router)
app.include_router(prospectia_public_router)
from prospectia_library import library_router, set_library_database
set_library_database(db)
app.include_router(library_router)
from social_proof import social_admin_router, social_public_router, set_social_proof_database
set_social_proof_database(db)
app.include_router(social_admin_router)
app.include_router(social_public_router)
from weekly_report import weekly_report_router, set_weekly_report_database
set_weekly_report_database(db)
app.include_router(weekly_report_router)

from routes_quote_convert import quote_convert_router
app.include_router(quote_convert_router)

from quote_target_alert import quote_target_alert_router
app.include_router(quote_target_alert_router)

from search_alerts import search_alerts_router
app.include_router(search_alerts_router)

from routes_zone_addon import zone_addon_router
app.include_router(zone_addon_router)

from convention_settings import convention_settings_router
from convention_cadre import convention_router
from attestation_nominative import attestation_router
from rcr_export import rcr_export_router
from attestation_lifecycle import lifecycle_router
from rcr_reports import rcr_reports_router
from rcr_fiscal import rcr_fiscal_router
from rcr_annual_archive import rcr_annual_archive_router
from rcr_treasury import rcr_treasury_router
from routes_treasury_consolidated import treasury_consolidated_router
from routes_ai_guide import ai_guide_router
from routes_oracle_admin import cron_router, oracle_admin_router
from oracle_memory import oracle_memory_router
from cmc_sync import cmc_router
from routes_spots import spots_router
from routes_pops_spot import pops_spot_router
from routes_partners import partners_router
from routes_charte_v33 import charte_router
from charte_v33 import seed_numeriscop_packs
from routes_profile_prefs import profile_prefs_router
from routes_logiscop_transport import logiscop_transport_router
from routes_logiscop_analytics import logiscop_analytics_router
from routes_logiscop_payments import logiscop_payments_router
from routes_logiscop_media_disputes import logiscop_media_router
app.include_router(convention_settings_router)
app.include_router(convention_router)
app.include_router(attestation_router)
app.include_router(rcr_export_router)
app.include_router(lifecycle_router)
app.include_router(rcr_reports_router)
app.include_router(rcr_fiscal_router)
app.include_router(rcr_annual_archive_router)
app.include_router(rcr_treasury_router)
app.include_router(treasury_consolidated_router)
app.include_router(ai_guide_router)
app.include_router(oracle_admin_router)
app.include_router(oracle_memory_router)
app.include_router(cmc_router)
app.include_router(spots_router)
app.include_router(pops_spot_router)
app.include_router(partners_router)
app.include_router(charte_router)
app.include_router(cron_router)
app.include_router(profile_prefs_router)
app.include_router(logiscop_transport_router)
app.include_router(logiscop_analytics_router)
app.include_router(logiscop_payments_router)
app.include_router(logiscop_media_router)
from routes_cod import cod_router, cod_admin_router, set_cod_database
set_cod_database(db)
app.include_router(cod_router)
app.include_router(cod_admin_router)
from routes_rar import rar_router, set_rar_database
set_rar_database(db)
app.include_router(rar_router)
from routes_rar_delivery import rar_delivery_router, set_rar_delivery_database
set_rar_delivery_database(db)
app.include_router(rar_delivery_router)
from routes_rar_stats import rar_stats_router, set_rar_stats_database
set_rar_stats_database(db)
app.include_router(rar_stats_router)
from ventia_service import ventia_router, set_ventia_database
set_ventia_database(db)
app.include_router(ventia_router)
from prospectia_pipeline import pipeline_router, set_pipeline_database
set_pipeline_database(db)
app.include_router(pipeline_router)
from ai_usage import ai_usage_router, set_ai_usage_database
set_ai_usage_database(db)
app.include_router(ai_usage_router)
from routes_courier import courier_admin_router, courier_router, set_courier_database
set_courier_database(db)
app.include_router(courier_admin_router)
app.include_router(courier_router)
from referral_challenge import challenge_router, challenge_public_router, set_challenge_database
set_challenge_database(db)
app.include_router(challenge_router)
app.include_router(challenge_public_router)

from routes_product_ai import product_ai_router, pricing_settings_router, set_product_ai_database
set_product_ai_database(db)
app.include_router(product_ai_router)
app.include_router(pricing_settings_router)

from routes_transportia import transportia_router, set_transportia_database
set_transportia_database(db)
app.include_router(transportia_router)

from routes_parrainia import parrainia_router, set_parrainia_database
set_parrainia_database(db)
app.include_router(parrainia_router)

from encheria_service import set_encheria_database
set_encheria_database(db)

from routes_logicoop import logicoop_router, set_logicoop_database
set_logicoop_database(db)
app.include_router(logicoop_router)

from routes_audit import audit_router, set_audit_database
set_audit_database(db)
app.include_router(audit_router)
from routes_messages import messages_router, set_messages_database
app.include_router(messages_router)
set_messages_database(db)
from routes_announcements import announcements_router, set_announcements_database
app.include_router(announcements_router)
set_announcements_database(db)
from routes_partner_conventions import partner_conventions_router, set_partner_conventions_database
app.include_router(partner_conventions_router)
set_partner_conventions_database(db)
from routes_vendor_admin_tools import vendor_admin_tools_router, set_vendor_admin_tools_database
app.include_router(vendor_admin_tools_router)
set_vendor_admin_tools_database(db)
set_crediscop_database(db)
app.include_router(crediscop_router)

from spot_diffusion import diffusion_router, set_diffusion_database
set_diffusion_database(db)
app.include_router(diffusion_router)

from routes_support import support_router, set_support_database
set_support_database(db)
app.include_router(support_router)

from routes_member_registry import registry_router, set_registry_database
set_registry_database(db)
app.include_router(registry_router)

from routes_cooper import cooper_router, set_cooper_database
set_cooper_database(db)
app.include_router(cooper_router)

from routes_partnership import partnership_router, set_partnership_database
set_partnership_database(db)
app.include_router(partnership_router)

from routes_vendor_contracts import contracts_router, set_contracts_database
set_contracts_database(db)
app.include_router(contracts_router)

from routes_financing_contract import financing_contract_router, set_financing_contract_database
set_financing_contract_database(db)
app.include_router(financing_contract_router)

from routes_annual_summary import annual_summary_router, set_annual_summary_database
set_annual_summary_database(db)
app.include_router(annual_summary_router)

from routes_legal_review import legal_review_router, set_legal_review_database
set_legal_review_database(db)
app.include_router(legal_review_router)

from routes_catalog_import import catalog_import_router, set_catalog_import_database
set_catalog_import_database(db)
app.include_router(catalog_import_router)

import routes_promo_extend
routes_promo_extend.set_database(db)
import routes_detaillant
routes_detaillant.set_detaillant_database(db)
app.include_router(routes_detaillant.detaillant_router)
app.include_router(routes_detaillant.detaillant_public_router)
app.include_router(routes_detaillant.detaillant_admin_router)
app.include_router(routes_promo_extend.promo_extend_router)

from routes_my_notifications import my_notifications_router, set_my_notifications_database
set_my_notifications_database(db)
app.include_router(my_notifications_router)

from routes_notifications import notifications_router, set_notifications_database
set_notifications_database(db)
app.include_router(notifications_router)

# Background scheduler (PASS J-3 reminders every 6h)
from scheduler import set_scheduler_database, start_scheduler, stop_scheduler
set_scheduler_database(db)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_db_client():
    """Create indexes on startup."""
    await migrate_sale_model(db)
    await seed_service_catalog(db)
    await seed_numeriscop_packs(db)
    await seed_legal_pages(db)
    await seed_freight_rates(db)
    await seed_air_rates(db)
    from seed_food_catalog import seed_food_catalog
    await seed_food_catalog(db)
    # Create unique index on email
    await db.users.create_index("email", unique=True)
    await db.users.create_index("id", unique=True)
    await db.quote_requests.create_index("id", unique=True)
    # Phase 1 & 2: Additional indexes
    await db.notifications.create_index("id", unique=True)
    await db.notifications.create_index("created_at")
    await db.organizations.create_index("id", unique=True)
    await db.organizations.create_index("siret", unique=True)
    await db.zones.create_index("id", unique=True)
    await db.zones.create_index("code", unique=True)

    # v2 Schema indexes
    await db.orgs.create_index("id", unique=True)
    await db.orgs.create_index([("registration_country", 1), ("registration_id", 1)], unique=True)
    await db.users_v2.create_index("id", unique=True)
    await db.users_v2.create_index("email", unique=True)
    await db.org_memberships.create_index("id", unique=True)
    await db.org_memberships.create_index([("org_id", 1), ("user_id", 1)], unique=True)
    await db.b2b_applications.create_index("id", unique=True)
    await db.b2b_applications.create_index("org_id")
    await db.application_documents.create_index("id", unique=True)
    await db.plans.create_index("id", unique=True)
    await db.plans.create_index("code", unique=True)
    await db.subscriptions.create_index("id", unique=True)
    await db.subscriptions.create_index("org_id")
    await db.billing_invoices.create_index("id", unique=True)
    await db.wallets.create_index("org_id", unique=True)
    await db.wallet_ledger.create_index("id", unique=True)
    await db.wallet_ledger.create_index([("org_id", 1), ("correlation_id", 1)], unique=True)
    await db.zones_v2.create_index("id", unique=True)
    await db.zones_v2.create_index("code", unique=True)
    await db.org_zone_entitlements.create_index("id", unique=True)
    await db.org_zone_entitlements.create_index([("org_id", 1), ("zone_id", 1)], unique=True)
    await db.partner_accounts.create_index("id", unique=True)
    await db.partner_accounts.create_index([("org_id", 1), ("partner", 1)], unique=True)
    await db.audit_log.create_index("id", unique=True)
    await db.audit_log.create_index([("org_id", 1), ("created_at", -1)])
    await db.outbox_events.create_index("id", unique=True)

    # Catalog indexes
    await db.categories.create_index("id", unique=True)
    await db.categories.create_index("code", unique=True)
    await db.products.create_index("id", unique=True)
    await db.products.create_index("sku", unique=True)
    await db.products.create_index("category_id")
    await db.products.create_index([("name", "text"), ("description", "text")])
    await db.zone_prices.create_index("id", unique=True)
    await db.zone_prices.create_index([("product_id", 1), ("zone_code", 1)], unique=True)
    await db.zone_stocks.create_index("id", unique=True)
    await db.zone_stocks.create_index([("product_id", 1), ("zone_code", 1)], unique=True)
    await db.pickup_locations.create_index("id", unique=True)
    await db.pickup_locations.create_index("zone_code")
    await db.carts.create_index("id", unique=True)
    await db.carts.create_index([("org_id", 1), ("zone_code", 1), ("status", 1)])
    await db.orders.create_index("id", unique=True)
    await db.orders.create_index("order_number", unique=True)
    await db.orders.create_index("org_id")

    # Preparation options indexes
    await db.zone_preparation_options.create_index("id", unique=True)
    await db.zone_preparation_options.create_index([("zone_code", 1), ("preparation_type", 1)])
    await db.zone_preparation_options.create_index([("zone_code", 1), ("code", 1)])

    # OPA cache index
    await db.kdm_opa_cache.create_index("cache_key", unique=True)

    # Vendor indexes
    await db.vendors.create_index("id", unique=True)
    await db.vendors.create_index("email", unique=True)
    await db.vendors.create_index("siret", unique=True)
    await db.vendor_products.create_index("id", unique=True)
    await db.vendor_products.create_index([("vendor_id", 1), ("sku", 1)], unique=True)

    # Super Admin: subscription plans, options, credits
    await db.subscription_plans.create_index("id", unique=True)
    await db.subscription_plans.create_index("slug", unique=True)
    await db.plan_options.create_index("id", unique=True)
    await db.credit_history.create_index("id", unique=True)
    await db.credit_history.create_index([("user_id", 1), ("created_at", -1)])

    # LOLODRIVE by O'SCOP indexes
    try:
        await ensure_lolodrive_indexes(db)
        logger.info("LOLODRIVE indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create LOLODRIVE indexes: {e}")

    # Stripe Checkout indexes (payment_transactions)
    try:
        await setup_checkout_indexes(db)
        logger.info("LOLODRIVE Checkout indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create LOLODRIVE Checkout indexes: {e}")

    # CRM O'SCOP Bridge indexes
    try:
        await ensure_crm_indexes(db)
        logger.info("CRM O'SCOP indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create CRM O'SCOP indexes: {e}")

    # Emergent OAuth indexes + start background scheduler
    try:
        await setup_emergent_indexes(db)
        logger.info("Emergent OAuth indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create Emergent OAuth indexes: {e}")
    try:
        await setup_google_auth_indexes(db)
        logger.info("Native Google OAuth indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create Google OAuth indexes: {e}")
    try:
        await setup_brevo_webhook_indexes(db)
        logger.info("Brevo webhook indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create Brevo webhook indexes: {e}")
    try:
        await setup_pass_lifecycle_indexes(db)
        logger.info("PASS lifecycle indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create PASS lifecycle indexes: {e}")
    try:
        await setup_pass_subscription_indexes(db)
        logger.info("PASS subscription indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create PASS subscription indexes: {e}")
    try:
        await ensure_ged_bridge_indexes(db)
        logger.info("GED ESS Bridge indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create GED bridge indexes: {e}")
    try:
        await ensure_finance_bridge_indexes(db)
        logger.info("Finance API Bridge indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create Finance bridge indexes: {e}")
    try:
        await ensure_connectors_indexes(db)
        logger.info("Connectors indexes ensured")
    except Exception as e:
        logger.warning(f"Could not create connectors indexes: {e}")
    try:
        start_scheduler()
    except Exception as e:
        logger.warning(f"Could not start scheduler: {e}")
    try:
        await seed_taxonomy()
    except Exception as e:
        logger.warning(f"Could not seed taxonomy: {e}")
    try:
        await seed_credit_pricing()
    except Exception as e:
        logger.warning(f"Could not seed credit pricing: {e}")
    try:
        await seed_credit_packs()
    except Exception as e:
        logger.warning(f"Could not seed credit packs: {e}")

    # Seed default subscription plans if missing
    try:
        seeded = await seed_subscription_plans(db)
        from routes_member_profiles import seed_member_profiles
        await seed_member_profiles(db)
        if seeded:
            logger.info(f"Seeded {seeded} default subscription plan(s)")
    except Exception as e:
        logger.warning(f"Could not seed default subscription plans: {e}")

    await ensure_cpc_indexes()
    logger.info("Database indexes created (v1 + v2 + catalog + preparation + vendor + OPA + admin_plans)")


@app.on_event("shutdown")
async def shutdown_db_client():
    try:
        stop_scheduler()
    except Exception:
        pass
    client.close()
