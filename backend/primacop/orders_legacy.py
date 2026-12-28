"""Garde des parcours historiques EXW, sans dépendance au client Alibaba."""
from fastapi import HTTPException


DIRECT = "Utilisez le parcours de livraison PRIMACOP avec son devis validé, dans une commande séparée."


def dedicated(product):
    return bool(product and (product.get("alibaba_draft_id")
                             or str(product.get("id", "")).startswith("pac-")))


def guard_product(product):
    if dedicated(product):
        raise HTTPException(409, DIRECT)


async def guard_cart(db, cart):
    """Un panier enregistré ou reconstitué ne peut court-circuiter le contrôle de livraison."""
    identifiers = [line.get("product_id") for line in cart.get("items", [])]
    if any(str(pid).startswith("pac-") for pid in identifiers) or await db.products.find_one(
            {"id": {"$in": identifiers}, "alibaba_draft_id": {"$exists": True, "$nin": [None, ""]}},
            {"_id": 1}):
        raise HTTPException(409, DIRECT)


def guard_generic_order(order):
    if order.get("primacop"):
        raise HTTPException(409, "Cette commande est gérée dans le parcours PRIMACOP. Contactez KDMARCHÉ.")
