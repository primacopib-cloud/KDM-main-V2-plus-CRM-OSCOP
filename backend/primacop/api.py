"""Routes de gestion et raccordement au serveur existant."""
import asyncio
import logging
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.routing import APIRoute
from pydantic import Field

from .catalog import Catalog, safe_edit
from .fulfillment import Fulfillment
from .gateway import Gateway, AlibabaError
from .orders import Orders
from .orders_payment import record_payment
from .pricing import Destination, Form, Quote
from .products import INFO, STOCK, SEARCH, FREIGHT, LIST, SHIP, TRACK, CREATE, Edit, Import
from .settings import config, audit, stamp, issues, operational, pause, origin, require, active_vendor

COOKIE = "__Host-primacop"
ADMIN = "/api/admin/alibaba"


class OrderRequest(Form):
    order_id: str = Field(pattern=r"^[a-zA-Z0-9._-]{1,100}$")


class Confirmation(Form):
    reference: str = Field(min_length=1, max_length=100)


class Switch(Form):
    paused: bool = Field(strict=True)


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request):
            try:
                response = await original(request)
            except AlibabaError as exc:
                response = JSONResponse({"detail": exc.message, "code": exc.code}, status_code=502)
            except RequestValidationError as exc:
                fields = ", ".join(str(err["loc"][-1])[:40] for err in exc.errors()[:5] if err["loc"])
                response = JSONResponse({"detail": f"Vérifiez les champs demandés ({fields})."}, status_code=422)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            return response
        return handler


class _MaskParams(logging.Filter):
    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(x.split("?")[0] if isinstance(x, str) and "/api/alibaba/callback" in x
                                else x for x in record.args)
        return True


def protect(request, cfg):
    if request.method != "GET":
        require(request.headers.get("X-Requested-With") == "XMLHttpRequest", "Requête non autorisée.", 403)
        if cfg["mode"] != "simulation":
            require(request.headers.get("origin") == origin(cfg), "Origine non autorisée.", 403)
        elif request.headers.get("sec-fetch-site") == "cross-site":
            require(False, "Requête intersite interdite.", 403)


async def diagnostic(catalog):
    if catalog.demo:
        return [{"path": p, "status": "Simulation", "at": stamp(), "message": "Aucun appel externe"}
                for p in (LIST, INFO, STOCK, FREIGHT, SHIP, SEARCH, CREATE, TRACK)]
    checks = []

    class Observer:
        async def call(self, path, params, method="GET"):
            status, message = "Vérifiée", "Réponse valide"
            try:
                return await catalog.gateway.call(path, params, method)
            except AlibabaError as exc:
                status, message = ("Refusée" if exc.code == "permission" else "Erreur"), exc.message
                raise
            finally:
                checks.append({"path": path, "status": status, "at": stamp(), "message": message})

    from .products import Sourcing
    source = Sourcing(Observer(), False)
    try:
        # Un appel de liste puis une seule fiche et son stock, sans engagement.
        result = await source.gateway.call(LIST, {"query_req": {
            "size": 5, "index": 0, "product_type": "crossborder"}})
        ids = result["result"]["result_data"]
        if not ids:
            checks[-1].update(message="Liste vide. Aucune desserte confirmée.")
        else:
            await source.variants(str(ids[0]))
    except AlibabaError:
        pass
    return checks + [{"path": p, "status": "Non testée", "message": "", "at": stamp()}
                     for p in (LIST, INFO, STOCK, FREIGHT, SHIP, SEARCH, CREATE, TRACK)
                     if p not in [c["path"] for c in checks]]


def attach(app, db):
    from auth import get_current_user_id
    from .customer import customer_routes
    from .jobs import worker, sync_catalog

    cfg = config()
    gateway = Gateway(db, cfg)
    catalog = Catalog(db, cfg, gateway)
    fulfillment = Fulfillment(catalog)
    orders = Orders(db, cfg, fulfillment)
    logging.getLogger("uvicorn.access").addFilter(_MaskParams())
    router = APIRouter(prefix=ADMIN, route_class=PrivateRoute)
    public = APIRouter(route_class=PrivateRoute)
    customer_routes(public, db, cfg, fulfillment, orders)

    async def admin(request: Request, user_id: str = Depends(get_current_user_id)):
        protect(request, cfg)
        from .settings import trusted_auth
        trusted_auth(cfg)
        user = await db.users.find_one({"id": user_id}, {"role": 1, "is_active": 1})
        require(user and str(user.get("role")).upper() in {"SUPER_ADMIN", "OSCOP_SUPER_ADMIN"}
                and user.get("is_active", True) and user_id in cfg["admin_ids"],
                "Accès réservé aux super administrateurs habilités par PRIMACOP.", 403)
        return user_id

    async def ready(actor=Depends(admin)):
        await operational(db, cfg)
        return actor

    @router.get("/status")
    async def status(actor=Depends(admin)):
        details = issues(cfg)
        state = await db.primacop_controls.find_one({"_id": cfg["mode"]}) or {}
        link = {"connected": bool(cfg["enabled"]), "account": "Démonstration"} if catalog.demo else await gateway.status()
        if link.get("diagnostic"):
            details.append(link["diagnostic"])
        if cfg["mode"] == "production":
            try:
                await active_vendor(db, cfg)
            except HTTPException as exc:
                details.append(exc.detail)
        return {**link, "enabled": cfg["enabled"], "mode": cfg["mode"], "issues": details,
                "paused": state.get("paused", False), "last_sync": state.get("last_sync"), "checks": state.get("checks", []),
                "publish": cfg["publish"], "redirect_uri": cfg["redirect_uri"],
                "order_create": cfg["order_create"] and cfg["transfers"] and cfg["order_verified"] and cfg["publish"]}

    @router.post("/connect")
    async def connect(response: Response, actor=Depends(ready)):
        require(not catalog.demo, "Démonstration hors ligne.")
        flow = await gateway.start(actor)
        response.set_cookie(COOKIE, flow["binding"], httponly=True, secure=True, samesite="lax", max_age=600, path="/")
        await audit(db, cfg, actor, "Début de liaison")
        return {"url": flow["url"]}

    @public.get("/api/alibaba/callback")
    async def callback(request: Request, code: str = "", state: str = ""):
        require(cfg["enabled"] and not catalog.demo and 0 < len(code) < 4096 and 0 < len(state) < 500
                and request.cookies.get(COOKIE) and request.url.hostname == urlsplit(cfg["redirect_uri"]).hostname,
                "Transaction OAuth absente ou invalide.", 400)
        await operational(db, cfg)
        try:
            result = await gateway.callback(code, state, request.cookies[COOKIE])
            flag = "pending" if result.get("pending") else "connected"
        except AlibabaError:
            flag = "error"
        await audit(db, cfg, "Alibaba", "Retour OAuth", status=flag)
        reply = RedirectResponse("/super-admin?tab=alibaba&oauth=" + flag, status_code=303)
        reply.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return reply

    @router.post("/confirm-account")
    async def confirm_account(actor=Depends(ready)):
        require(not catalog.demo, "Démonstration hors ligne.")
        await gateway.confirm(actor)
        await audit(db, cfg, actor, "Compte confirmé")
        return {"ok": True}

    @router.post("/disconnect")
    async def disconnect(actor=Depends(admin)):
        require(cfg["enabled"] and not catalog.demo, "Aucune liaison réelle.")
        await pause(db, cfg, True)
        await gateway.disconnect(actor)
        await audit(db, cfg, actor, "Déconnexion locale")
        return {"ok": True}

    @router.post("/pause")
    async def suspend_module(payload: Switch, actor=Depends(admin)):
        require(cfg["enabled"], "Module désactivé.")
        result = await pause(db, cfg, payload.paused)
        await audit(db, cfg, actor, "Suspension" if payload.paused else "Reprise")
        return result

    @router.post("/diagnose")
    async def diagnose(actor=Depends(ready)):
        checks = await diagnostic(catalog)
        await db.primacop_controls.update_one({"_id": cfg["mode"]}, {"$set": {"checks": checks}}, upsert=True)
        await audit(db, cfg, actor, "Diagnostic des permissions")
        return {"checks": checks}

    @router.get("/search")
    async def search(q: str = Query("", max_length=140), index: int = Query(0, ge=0, le=500), actor=Depends(ready)):
        return await catalog.source.search(q, index)

    @router.post("/import")
    async def batch(payload: Import, actor=Depends(ready)):
        result = await catalog.load(payload.items)
        await audit(db, cfg, actor, "Importation privée", len(payload.items))
        return result

    @router.get("/drafts")
    async def drafts(actor=Depends(admin)):
        require(cfg["enabled"], "Module désactivé.")
        return await catalog.all()

    @router.patch("/drafts/{key}")
    async def edit(key: str, payload: Edit, actor=Depends(ready)):
        row = await catalog.revise(await catalog.one(key), safe_edit(payload))
        await audit(db, cfg, actor, "Révision", key)
        return row

    @router.post("/drafts/{key}/quote")
    async def quote(key: str, payload: Quote, actor=Depends(ready)):
        row = await catalog.quote(key, payload)
        await audit(db, cfg, actor, "Tarification", key)
        return row

    @router.post("/drafts/{key}/freight")
    async def freight(key: str, payload: Destination, actor=Depends(ready)):
        return await fulfillment.estimate(await catalog.one(key), payload)

    @router.post("/drafts/{key}/publish")
    async def publish(key: str, actor=Depends(ready)):
        row = await catalog.publish(key)
        await audit(db, cfg, actor, "Publication privée" if catalog.demo else "Publication", key)
        return row

    @router.post("/drafts/{key}/suspend")
    async def suspend(key: str, actor=Depends(ready)):
        row = await catalog.suspend(key)
        await audit(db, cfg, actor, "Retrait de la vente", key)
        return row

    @router.post("/sync")
    async def synchronize(actor=Depends(ready)):
        return await sync_catalog(catalog, actor)

    @router.get("/events")
    async def events(actor=Depends(admin)):
        return {"items": await db.primacop_history.find({"mode": cfg["mode"]}, {"_id": 0}).sort("at", -1).to_list(150)}

    @router.get("/orders")
    async def lots(actor=Depends(admin)):
        return {"items": await orders.list_orders()}

    @router.post("/orders/simulate")
    async def simulation(actor=Depends(ready)):
        return {"items": await orders.simulate(actor)}

    @router.post("/orders/prepare")
    async def prepare(payload: OrderRequest, actor=Depends(ready)):
        await operational(db, cfg, purchase=True)
        return {"items": await orders.prepare(payload.order_id, actor)}

    @router.post("/orders/{lot_id}/confirm")
    async def confirm(lot_id: str, payload: Confirmation, actor=Depends(ready)):
        require(payload.reference == lot_id, "Recopiez la référence du lot.", 422)
        await operational(db, cfg, purchase=True)
        await audit(db, cfg, actor, "Demande de transmission", lot_id)
        result = await orders.confirm(lot_id, actor)
        await audit(db, cfg, actor, "Résultat de transmission", lot_id, result["status"])
        return result

    @router.post("/orders/{lot_id}/track")
    async def track(lot_id: str, actor=Depends(admin)):
        return await orders.track(lot_id, actor)

    @router.post("/orders/{lot_id}/reconcile")
    async def reconcile(lot_id: str, actor=Depends(admin)):
        return await orders.reconcile(lot_id, actor)

    @public.post("/api/alibaba/stripe-webhook")
    async def stripe_hook(request: Request):
        require(cfg["enabled"] and cfg["mode"] == "production", "Indisponible.", 404)
        return await record_payment(db, await request.body(), request.headers.get("stripe-signature", ""))

    app.include_router(router)
    app.include_router(public)
    if cfg["enabled"] and not catalog.demo:
        @app.on_event("startup")
        async def schedule():
            app.state.primacop_worker = asyncio.create_task(worker(catalog, orders))

        @app.on_event("shutdown")
        async def stop():
            task = app.state.primacop_worker
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
