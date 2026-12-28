"""
KDMARCHE × O'SCOP - Catalogue API Routes
Products, categories, pricing, cart, orders with ABAC gating
"""

from fastapi import APIRouter, HTTPException, Depends, status, Request, Query
from typing import List, Optional
from datetime import datetime
import uuid
import logging

from schema_catalog import (
    # Enums
    ProductStatus, PriceType, OrderStatus, CartStatus,
    # Categories
    CategoryCreate, CategoryResponse, CategoryInDB,
    # Products
    ProductCreate, ProductResponse, ProductInDB,
    # Pricing
    ZonePriceCreate, ZonePriceResponse, ZonePriceInDB,
    # Stock
    ZoneStockInDB,
    # Cart
    CartItemCreate, CartItemResponse, CartResponse, CartInDB,
    # Orders
    OrderCreate, OrderResponse, OrderInDB, OrderItemResponse,
    # Pickup
    PickupLocationResponse, PickupLocationInDB,
    # Defaults
    DEFAULT_CATEGORIES, DEFAULT_PICKUP_LOCATIONS, SAMPLE_PRODUCTS,
)
from schema_v2 import (
    OrgStatus, SubscriptionStatus, PartnerProvisionStatus,
    CustomerRole, LedgerDirection, LedgerStatus,
    AuditLogEntry, LedgerEntryInDB,
)
from abac_policy import ABACPolicyEngine, PolicyInput, PolicySubject, PolicyResource, PolicyData
from charte_v33 import lot3_eligible, LOT3_DISCOUNT_PCT

logger = logging.getLogger(__name__)

# Router
catalog_router = APIRouter(prefix="/api/v2/catalog")

# Database reference
db = None

def set_catalog_database(database):
    global db
    db = database


# ============== DEPENDENCIES ==============

async def get_current_user_catalog(request: Request):
    """Get current user from token"""
    from auth import decode_token, extract_user_id_from_request
    
    user_id = extract_user_id_from_request(request)
    
    if not user_id:
        raise HTTPException(status_code=401, detail="Token invalide")
    
    user = await db.users.find_one({"id": user_id})
    if not user:
        raise HTTPException(status_code=401, detail="Utilisateur non trouvé")
    
    return user


async def get_current_user_catalog_optional(request: Request):
    """User if authenticated, None for visitors (public catalog browsing)"""
    from auth import extract_user_id_from_request
    try:
        user_id = extract_user_id_from_request(request)
        if not user_id:
            return None
        return await db.users.find_one({"id": user_id})
    except Exception:
        return None


async def ensure_member_active(org_id: str):
    """Bloque catalogue/panier/commandes si le membre est suspendu ou radié du registre."""
    entry = await db.member_registry.find_one({"org_id": org_id}, {"_id": 0, "status": 1})
    if entry and entry.get("status") in ("SUSPENDED", "RADIE"):
        label = "suspendue" if entry["status"] == "SUSPENDED" else "radiée"
        raise HTTPException(
            status_code=403,
            detail=f"Accès bloqué : votre adhésion coopérative est {label}. Contactez le support (/contact).",
        )


async def get_user_org_context(user: dict):
    """Get user's org, subscription, and access context for ABAC"""
    # Get membership
    membership = await db.org_memberships.find_one({"user_id": user["id"]})
    if not membership:
        return None, None, None, None, []
    
    org_id = membership["org_id"]
    await ensure_member_active(org_id)
    
    # Get org
    org = await db.orgs.find_one({"id": org_id})
    if not org:
        return None, None, None, None, []
    
    # Get subscription
    subscription = await db.subscriptions.find_one({
        "org_id": org_id,
        "status": {"$in": [SubscriptionStatus.ACTIVE.value]}
    })
    
    # Get partner account
    partner = await db.partner_accounts.find_one({
        "org_id": org_id,
        "partner": "KDMARCHE"
    })
    
    # Get entitled zones
    entitlements = await db.org_zone_entitlements.find({
        "org_id": org_id,
        "status": "ACTIVE"
    }).to_list(100)
    
    # Get zone IDs
    zone_ids = [e["zone_id"] for e in entitlements]
    
    # Map to zone codes
    zones = await db.zones_v2.find({"id": {"$in": zone_ids}}).to_list(100)
    zone_codes = [z["code"] for z in zones]
    
    return org, subscription, partner, membership, zone_codes


async def check_price_access(user: dict, zone_code: str) -> bool:
    """Check if user can see prices for a zone"""
    org, subscription, partner, membership, entitled_zones = await get_user_org_context(user)
    
    if not org or not subscription or not partner:
        return False
    
    # ABAC check
    if org.get("status") != OrgStatus.APPROVED.value:
        return False
    
    if subscription.get("status") != SubscriptionStatus.ACTIVE.value:
        return False
    
    if partner.get("status") != PartnerProvisionStatus.ACCESS_ENABLED.value:
        return False
    
    if zone_code not in entitled_zones:
        return False
    
    return True


async def get_selected_zone(user: dict) -> Optional[str]:
    """Get user's currently selected zone"""
    membership = await db.org_memberships.find_one({"user_id": user["id"]})
    if not membership:
        return None
    
    prefs = await db.org_runtime_preferences.find_one({"org_id": membership["org_id"]})
    if not prefs or not prefs.get("selected_zone_id"):
        return None
    
    zone = await db.zones_v2.find_one({"id": prefs["selected_zone_id"]})
    return zone["code"] if zone else None


# ============== CATEGORIES ==============

@catalog_router.get("/categories", response_model=List[CategoryResponse])
async def list_categories():
    """List all active categories"""
    categories = await db.categories.find({"is_active": True}).sort("sort_order", 1).to_list(100)
    
    # Initialize if empty
    if not categories:
        for cat_data in DEFAULT_CATEGORIES:
            cat = CategoryInDB(**cat_data)
            await db.categories.insert_one(cat.dict())
        categories = await db.categories.find({"is_active": True}).sort("sort_order", 1).to_list(100)
    
    return [CategoryResponse(**c) for c in categories]


@catalog_router.get("/categories/{category_id}", response_model=CategoryResponse)
async def get_category(category_id: str):
    """Get category by ID"""
    category = await db.categories.find_one({"id": category_id, "is_active": True})
    if not category:
        raise HTTPException(status_code=404, detail="Catégorie non trouvée")
    return CategoryResponse(**category)


@catalog_router.post("/categories", response_model=CategoryResponse)
async def create_category(
    cat_data: CategoryCreate,
    current_user: dict = Depends(get_current_user_catalog),
):
    """Create category (admin only)"""
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin requis")
    
    category = CategoryInDB(**cat_data.dict())
    await db.categories.insert_one(category.dict())
    
    return CategoryResponse(**category.dict())


# ============== PRODUCTS ==============

@catalog_router.get("/my-zones")
async def my_zones(current_user: dict = Depends(get_current_user_catalog)):
    """Zones autorisées par l'abonnement de l'utilisateur (pour verrouiller le sélecteur)."""
    _, _, _, _, entitled = await get_user_org_context(current_user)
    selected = await get_selected_zone(current_user)
    return {"entitled": entitled, "selected": selected,
            "is_admin": bool(current_user.get("is_admin"))}


@catalog_router.get("/products", response_model=List[ProductResponse])
async def list_products(
    current_user: Optional[dict] = Depends(get_current_user_catalog_optional),
    category_id: Optional[str] = None,
    search: Optional[str] = None,
    tags: Optional[str] = None,
    zone_code: Optional[str] = None,
    incoterm: Optional[str] = None,
    delivery_type: Optional[str] = None,
    availability_zone: Optional[str] = None,
    min_rating: Optional[float] = None,
    sort: Optional[str] = None,
    skip: int = 0,
    limit: int = 50,
):
    """List products with ABAC-controlled pricing (visitors see products without prices)"""
    # "ALL" = tous les territoires (pas de filtre zone) ; le tarif reste calculé sur la zone serveur du membre
    show_all = (zone_code or "").upper() == "ALL"
    country_filter = None
    if show_all:
        zone_code = (await get_selected_zone(current_user)) if current_user else None
    else:
        # Zone demandée par l'UI, sinon zone sélectionnée côté serveur
        zone_code = zone_code or (await get_selected_zone(current_user) if current_user else None)
        if zone_code and not await db.zones_v2.find_one({"code": zone_code}, {"_id": 1}):
            # Pays du monde (hors zones Outre-mer) : filtre par pays affectés aux produits
            country_filter = zone_code.upper()
            zone_code = (await get_selected_zone(current_user)) if current_user else None
    
    # Check price access (entitlement de la zone demandée obligatoire)
    price_visible = False
    if zone_code and current_user:
        if current_user.get("is_admin"):
            price_visible = True
        else:
            price_visible = await check_price_access(current_user, zone_code)


    
    # Build query
    query = {"status": ProductStatus.ACTIVE.value}
    if not current_user:
        # Visiteurs : seule la vitrine choisie par le superadmin est visible
        query["visitor_visible"] = True
    
    if category_id:
        query["category_id"] = category_id
    
    if search:
        rx = {"$regex": search, "$options": "i"}
        query["$or"] = [
            {"name": rx}, {"sku": rx}, {"description": rx}, {"short_description": rx},
            {"translations.en.name": rx}, {"translations.en.description": rx},
            {"translations.en.short_description": rx},
            {"translations.es.name": rx}, {"translations.es.description": rx},
            {"translations.es.short_description": rx},
        ]
        try:
            from search_alerts import record_user_search
            if current_user:
                await record_user_search(db, current_user, search)
        except Exception:
            pass
    
    if tags:
        tag_list = [t.strip() for t in tags.split(",")]
        query["tags"] = {"$in": tag_list}

    # Filtre incoterm : ancien champ par zone OU champ plat logistics.incoterm.
    # Non strict : les produits sans aucune donnée incoterm restent affichés.
    if incoterm:
        incoterm = incoterm.upper()
        incoterm_or = [{"logistics.incoterm": incoterm}]
        if zone_code and not show_all:
            incoterm_or.append({f"incoterms.{zone_code}": incoterm})
        else:
            zone_codes = [z["code"] async for z in db.zones_v2.find({}, {"code": 1})]
            incoterm_or.extend({f"incoterms.{z}": incoterm} for z in zone_codes)
        incoterm_or.append({
            "logistics.incoterm": {"$in": [None, ""]},
            "incoterms": {"$in": [None, {}]},
        })
        query.setdefault("$and", []).append({"$or": incoterm_or})

    # Filtre type de livraison (non strict : produits sans type renseigné conservés)
    if delivery_type:
        query.setdefault("$and", []).append({"$or": [
            {"logistics.delivery_type": delivery_type},
            {"logistics.delivery_type": {"$in": [None, ""]}},
        ]})

    # Filtre zone de disponibilité fiche (non strict)
    if availability_zone:
        query.setdefault("$and", []).append({"$or": [
            {"logistics.available_zones": availability_zone.upper()},
            {"logistics.available_zones": {"$in": [None, []]}},
        ]})
    
    # Filtre note minimale (avis adhérents)
    if min_rating is not None:
        query["rating_avg"] = {"$gte": min_rating}

    # Verrou Charte v3.3 : les offres réservées aux PRO/GROSSISTE/AMBASSADEUR sont masquées
    # aux membres ESSENTIEL (solde UCC ou flux 90 j insuffisant).
    if current_user and not current_user.get("is_admin"):
        try:
            from charte_v33 import compute_tier, TIER_ESSENTIEL
            if await compute_tier(db, current_user["id"]) == TIER_ESSENTIEL:
                query.setdefault("$and", []).append({"$or": [
                    {"pro_only": {"$ne": True}}, {"pro_only": {"$exists": False}}]})
        except Exception:
            pass

    # Rupture catalogue : masque les produits dont toutes les zones suivies sont à 0
    tracked_ids = await db.zone_stocks.distinct("product_id")
    if tracked_ids:
        in_stock_ids = set(await db.zone_stocks.distinct("product_id", {"quantity_available": {"$gt": 0}}))
        out_ids = [pid for pid in tracked_ids if pid not in in_stock_ids]
        if out_ids:
            query.setdefault("$and", []).append({"id": {"$nin": out_ids}})

    # Fin de promotion : masque les produits dont tous les prix sont des promos expirées
    now_dt = datetime.utcnow()
    valid_price_filter = {"is_active": True,
                          "$or": [{"promo_end": None}, {"promo_end": {"$gte": now_dt}}]}
    priced_ids = await db.zone_prices.distinct("product_id")
    if priced_ids:
        valid_ids = set(await db.zone_prices.distinct("product_id", valid_price_filter))
        expired_ids = [pid for pid in priced_ids if pid not in valid_ids]
        if expired_ids:
            query.setdefault("$and", []).append({"id": {"$nin": expired_ids}})

    # Disponibilité par zone : uniquement les produits avec un prix actif dans la zone demandée
    if country_filter:
        query["countries"] = country_filter
    elif zone_code and not show_all:
        zone_product_ids = await db.zone_prices.distinct(
            "product_id", {"zone_code": zone_code, "is_active": True,
                           "$or": [{"promo_end": None}, {"promo_end": {"$gte": datetime.utcnow()}}]})
        query["id"] = {"$in": zone_product_ids}

    def _build_cursor():
        c = db.products.find(query)
        if sort == "rating":
            c = c.sort([("rating_avg", -1), ("rating_count", -1)])
        return c

    products = await _build_cursor().skip(skip).limit(limit).to_list(limit)
    
    # Initialize sample products only if the whole catalog is empty
    if not products and await db.products.count_documents({"status": ProductStatus.ACTIVE.value}) == 0:
        await _init_sample_products()
        products = await _build_cursor().skip(skip).limit(limit).to_list(limit)
    
    # Build response with pricing
    categories_cache = {c["id"]: c async for c in db.categories.find({})}
    result = []
    for p in products:
        product_resp = await _build_product_response(p, zone_code, price_visible, categories_cache)
        result.append(product_resp)
    
    return result


@catalog_router.get("/suggest")
async def suggest_products(
    q: str,
    lang: str = "fr",
    current_user: Optional[dict] = Depends(get_current_user_catalog_optional),
):
    """Suggestions de recherche multilingues (nom du produit dans la langue de l'utilisateur)."""
    term = (q or "").strip()
    if len(term) < 2:
        return {"suggestions": []}
    rx = {"$regex": term, "$options": "i"}
    query = {"status": ProductStatus.ACTIVE.value, "$or": [
        {"name": rx}, {"sku": rx}, {"description": rx},
        {"translations.en.name": rx}, {"translations.en.description": rx},
        {"translations.es.name": rx}, {"translations.es.description": rx},
    ]}
    prods = await db.products.find(query, {"_id": 0, "id": 1, "name": 1, "translations": 1}).limit(8).to_list(8)
    lg = (lang or "fr")[:2].lower()
    suggestions = []
    for p in prods:
        tr = (p.get("translations") or {}).get(lg) or {}
        suggestions.append({"id": p["id"], "label": tr.get("name") or p.get("name", "")})
    return {"suggestions": suggestions}


@catalog_router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: str,
    current_user: Optional[dict] = Depends(get_current_user_catalog_optional),
    zone_code: Optional[str] = None,
):
    """Get product details with ABAC-controlled pricing"""
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Produit non trouvé")
    
    zone_code = zone_code or (await get_selected_zone(current_user) if current_user else None)
    price_visible = False
    if zone_code and current_user:
        if current_user.get("is_admin"):
            price_visible = True
        else:
            price_visible = await check_price_access(current_user, zone_code)
    
    return await _build_product_response(product, zone_code, price_visible)


async def _build_product_response(product: dict, zone_code: str, price_visible: bool, categories_cache: dict = None) -> ProductResponse:
    """Build product response with optional pricing"""
    # Get category name
    if categories_cache is not None:
        category = categories_cache.get(product["category_id"])
    else:
        category = await db.categories.find_one({"id": product["category_id"]})
    category_name = category["name"] if category else None
    
    # Galerie photos (jusqu'à 3) — normalise dicts {url} et fallback image_url
    raw_imgs = product.get("images") or []
    gallery = [i.get("url") if isinstance(i, dict) else i for i in raw_imgs]
    gallery = [i for i in gallery if i]
    if product.get("image_url") and product["image_url"] not in gallery:
        gallery.insert(0, product["image_url"])

    cb_only = False
    supplier_verified = False
    if product.get("supplier_id"):
        cb_only = bool(await db.vendors.find_one(
            {"id": product["supplier_id"], "cb_only_payment": True}, {"_id": 0, "id": 1}))
        supplier_verified = bool(await db.supplier_applications.find_one(
            {"status": "VALIDE", "$or": [{"id": product["supplier_id"]},
                                          {"ref": product["supplier_id"]},
                                          {"user_id": product["supplier_id"]}]}, {"_id": 0, "id": 1}))

    resp = ProductResponse(
        primacop_delivery=bool(product.get("alibaba_draft_id")),
        id=product["id"],
        sku=product["sku"],
        name=product["name"],
        description=product.get("description"),
        category_id=product["category_id"],
        category_name=category_name,
        unit=product["unit"],
        unit_quantity=product["unit_quantity"],
        min_order_qty=product["min_order_qty"],
        max_order_qty=product.get("max_order_qty"),
        image_url=product.get("image_url"),
        image_lot3=bool(product.get("image_lot3")),
        supplier_discount_pct=float(product.get("supplier_discount_pct") or 0),
        pro_only=bool(product.get("pro_only")),
        lot3_eligible=lot3_eligible(product),
        lot3_discount_pct=(LOT3_DISCOUNT_PCT if lot3_eligible(product) else 0),
        images=gallery or None,
        video_url=product.get("video_url"),
        video_urls=product.get("video_urls"),
        tags=product.get("tags", []),
        countries=product.get("countries") or [],
        translations=product.get("translations"),
        status=product["status"],
        price_visible=price_visible,
        in_stock=True,
        incoterms=product.get("incoterms") or None,
        delivery_type=(product.get("logistics") or {}).get("delivery_type") or None,
        incoterm=(product.get("logistics") or {}).get("incoterm") or None,
        available_zones=(product.get("logistics") or {}).get("available_zones") or [],
        rating_avg=product.get("rating_avg"),
        rating_count=product.get("rating_count") or 0,
        sale_model=product.get("sale_model", "PARTNER_DIRECT_SALE"),
        seller_name=product.get("seller_name"),
        financing_eligible=product.get("financing_eligible"),
        cb_only_payment=cb_only,
        supplier_verified=supplier_verified,
        oscop_price_ht_cents=product.get("oscop_price_ht_cents"),
        oscop_logistics_price_ht_cents=product.get("oscop_logistics_price_ht_cents"),
        oscop_vat_rate=product.get("oscop_vat_rate"),
        oscop_logistics_available=product.get("oscop_logistics_available"),
    )
    
    # Add pricing if authorized
    if price_visible and zone_code:
        zone_price = await db.zone_prices.find_one({
            "product_id": product["id"],
            "zone_code": zone_code,
            "is_active": True,
        })
        
        if zone_price:
            resp.price_ht_cents = zone_price["price_ht_cents"]
            resp.price_type = zone_price["price_type"]
            resp.original_price_ht_cents = zone_price.get("original_price_ht_cents")
            
            if resp.original_price_ht_cents and resp.original_price_ht_cents > resp.price_ht_cents:
                resp.savings_percent = round(
                    (1 - resp.price_ht_cents / resp.original_price_ht_cents) * 100, 1
                )
            promo_end = zone_price.get("promo_end")
            if promo_end:
                end_dt = promo_end if isinstance(promo_end, datetime) else None
                if end_dt and end_dt > datetime.utcnow():
                    resp.promo_ends_at = end_dt.isoformat()
                    resp.promo_days_left = max(1, -(-(end_dt - datetime.utcnow()).total_seconds() // 86400).__int__())
        
        # Check stock
        stock = await db.zone_stocks.find_one({
            "product_id": product["id"],
            "zone_code": zone_code,
        })
        if stock:
            resp.in_stock = stock["quantity_available"] > stock["quantity_reserved"]
            resp.stock_quantity = stock["quantity_available"] - stock["quantity_reserved"]

    # Règlement à Réception Pro — paramètres produit
    resp.rar_eligible = bool(product.get("rar_eligible"))
    resp.rar_zones = product.get("rar_zones") or []
    for _f in ("rar_min_ceiling_cents", "rar_delay", "rar_trigger", "rar_logistics_fees", "rar_customs", "rar_delivery_mode"):
        setattr(resp, _f, product.get(_f))

    # Prix d'appel vitrine : meilleur prix actif (zone demandée sinon toutes zones)
    if resp.price_ht_cents is None:
        resp.price_visible = False
        tq = {"product_id": product["id"], "is_active": True}
        if zone_code:
            tq["zone_code"] = zone_code
        teaser = await db.zone_prices.find(tq, {"_id": 0, "price_ht_cents": 1}).sort("price_ht_cents", 1).to_list(1)
        if not teaser and zone_code:
            teaser = await db.zone_prices.find({"product_id": product["id"], "is_active": True},
                                               {"_id": 0, "price_ht_cents": 1}).sort("price_ht_cents", 1).to_list(1)
        if teaser:
            resp.teaser_price_ht_cents = teaser[0]["price_ht_cents"]
    
    return resp


async def _init_sample_products():
    """Initialize sample products for demo"""
    # Get categories
    categories = await db.categories.find().to_list(100)
    cat_map = {c["code"]: c["id"] for c in categories}
    
    for p_data in SAMPLE_PRODUCTS:
        cat_id = cat_map.get(p_data["category_code"])
        if not cat_id:
            continue
        
        # Create product
        product = ProductInDB(
            sku=p_data["sku"],
            name=p_data["name"],
            category_id=cat_id,
            unit=p_data["unit"],
            unit_quantity=p_data["unit_quantity"],
            min_order_qty=p_data["min_order_qty"],
            tags=p_data["tags"],
        )
        await db.products.insert_one(product.dict())
        
        # Create zone prices
        for zone_code, price in p_data["prices"].items():
            zone_price = ZonePriceInDB(
                product_id=product.id,
                zone_code=zone_code,
                price_ht_cents=price,
                original_price_ht_cents=p_data.get("original_price"),
            )
            await db.zone_prices.insert_one(zone_price.dict())
        
        # Create zone stocks
        for zone_code in p_data["prices"].keys():
            stock = ZoneStockInDB(
                product_id=product.id,
                zone_code=zone_code,
                quantity_available=100,
            )
            await db.zone_stocks.insert_one(stock.dict())
    
    logger.info("Sample products initialized")


# ============== PICKUP LOCATIONS ==============

@catalog_router.get("/pickup-locations", response_model=List[PickupLocationResponse])
async def list_pickup_locations(
    zone_code: Optional[str] = None,
    current_user: Optional[dict] = Depends(get_current_user_catalog_optional),
):
    """List pickup locations"""
    query = {"is_active": True}
    if zone_code:
        query["zone_code"] = zone_code
    
    locations = await db.pickup_locations.find(query).to_list(100)
    
    # Initialize if empty
    if not locations:
        for loc_data in DEFAULT_PICKUP_LOCATIONS:
            loc = PickupLocationInDB(**loc_data)
            await db.pickup_locations.insert_one(loc.dict())
        locations = await db.pickup_locations.find(query).to_list(100)
    
    return [PickupLocationResponse(**loc) for loc in locations]



