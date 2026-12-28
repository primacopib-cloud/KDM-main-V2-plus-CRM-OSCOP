"""Tarification d'une variante, pour un lot et un code postal déterminés."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP, InvalidOperation
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .settings import now, require

Money = Annotated[D, Field(ge=0, le=10000000, decimal_places=2, allow_inf_nan=False)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]
Postcode = Annotated[str, StringConstraints(pattern=r"^971[0-9]{2}$")]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Destination(Form):
    quantity: int = Field(ge=1, le=10000, strict=True)
    postal_code: Postcode


class Quote(Destination):
    delivery_mode: Literal["direct", "groupage"]
    rate: D = Field(gt=0, le=10000, decimal_places=8, allow_inf_nan=False)
    fx_source: Label
    freight: Money
    insurance: Money
    duties: Money
    octroi: Money
    handling: Money
    last_mile: Money
    other: Money
    price_type: Literal["markup", "margin"]
    percent: D = Field(ge=0, le=10000, decimal_places=4)
    min_margin: D = Field(ge=0, lt=100, decimal_places=4)
    vat_percent: D = Field(ge=0, le=100, decimal_places=4)
    incoterm: Label
    carrier: Label
    carrier_code: str = Field(default="", max_length=100)
    days: int = Field(ge=1, le=365)
    reference: Label
    warehouse: str = Field(default="", max_length=160)
    validated: bool = Field(strict=True)
    all_included: bool = Field(False, strict=True)


def cents(amount, rounding=ROUND_HALF_UP):
    return int((D(amount) * 100).quantize(D("1"), rounding=rounding))


def unit_cost(product, quantity):
    require(product.get("moq") and quantity >= product["moq"] and
            quantity % (product.get("multiple") or 1) == 0, "Quantité minimale ou multiple non respecté.")
    require((product.get("stock") or 0) >= quantity, "Stock insuffisant ou non vérifié.")
    price = product.get("price")
    if product.get("tiers"):
        choices = [t for t in product["tiers"] if t["min"] <= quantity and
                   (not t["max"] or quantity <= t["max"])]
        require(choices and choices[-1]["currency"] == product["currency"], "Palier sans tarif vérifié.")
        price = choices[-1]["price"]
    try:
        price = D(str(price))
        require(price.is_finite() and 0 < price <= 10000000, "Prix fournisseur invalide.")
    except (InvalidOperation, TypeError):
        require(False, "Prix fournisseur inconnu.")
    return price


def calculate(product, data: Quote):
    require(data.postal_code not in {"97133", "97150"}, "Territoire non couvert.")
    qty = data.quantity
    price = unit_cost(product, qty)
    require(data.validated and (data.delivery_mode == "direct" or data.warehouse),
            "Confirmez le justificatif du fret et, pour le groupage, les deux trajets.")
    require(product.get("currency") in {"USD", "EUR", "CNY"} and
            (product["currency"] != "EUR" or data.rate == 1), "Devise ou conversion non prise en charge.")
    purchase = price * qty
    costs = data.freight + data.insurance + data.duties + data.octroi + data.handling + data.last_mile + data.other
    landed = purchase * data.rate + costs
    fraction = data.percent / 100
    require(data.price_type != "margin" or fraction < 1, "Taux de marque inférieur à 100 % requis.")
    factor = 1 + fraction if data.price_type == "markup" else 1 / (1 - fraction)
    unit = cents(landed * factor / qty, ROUND_CEILING)
    subtotal = unit * qty
    margin = subtotal - cents(landed)
    require(margin * 100 >= subtotal * data.min_margin, "Seuil de marge non atteint.")
    tax = cents(D(subtotal) / 100 * data.vat_percent / 100)
    start = now()
    return dict(data.model_dump(mode="json"), currency=product["currency"], total_cents=cents(purchase),
                unit_price_cents=unit, total_eur_cents=cents(landed), margin_cents=margin,
                subtotal_ht_cents=subtotal, tax_cents=tax, total_ttc_cents=subtotal + tax,
                product_price=str(price), quoted_at=start.isoformat(),
                expires_at=(start + timedelta(hours=24)).isoformat())
