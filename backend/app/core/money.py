"""Decimal-safe monetary and tax calculation helpers (never uses float arithmetic)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MONEY_QUANT = Decimal("0.0001")
DISPLAY_QUANT = Decimal("0.01")
ZERO = Decimal("0.0000")
HUNDRED = Decimal("100")


def to_decimal(value: Decimal | int | str | None, *, default: Decimal = ZERO) -> Decimal:
    """Convert strict numeric input (never accepting float directly without stringifying)."""
    if value is None:
        return default
    if isinstance(value, float):
        raise ValueError("Floating-point values are forbidden for monetary calculations.")
    if isinstance(value, Decimal):
        return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    try:
        return Decimal(str(value).strip()).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal value: {value!r}") from exc


def round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal, *, places: int = 2) -> str:
    q = DISPLAY_QUANT if places == 2 else MONEY_QUANT
    return str(value.quantize(q, rounding=ROUND_HALF_UP))


@dataclass(frozen=True, slots=True)
class LineCalculation:
    quantity: Decimal
    unit_price: Decimal
    gross_amount: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    line_total: Decimal


def calculate_line(
    *,
    quantity: Decimal,
    unit_price: Decimal,
    discount_amount: Decimal = ZERO,
    tax_rate: Decimal = ZERO,
    tax_inclusive: bool = False,
) -> LineCalculation:
    """Compute exact decimal totals for either tax-exclusive or tax-inclusive pricing."""
    qty = round_money(quantity)
    price = round_money(unit_price)
    disc = round_money(discount_amount)
    rate = round_money(tax_rate)

    if qty <= ZERO:
        raise ValueError("Line quantity must be greater than zero.")
    if price < ZERO:
        raise ValueError("Unit price cannot be negative.")
    if disc < ZERO:
        raise ValueError("Discount amount cannot be negative.")
    if rate < ZERO or rate > HUNDRED:
        raise ValueError("Tax rate must be between 0 and 100.")

    gross = round_money(qty * price)
    if disc > gross:
        raise ValueError("Discount amount cannot exceed gross line amount.")

    net_after_discount = round_money(gross - disc)
    if rate == ZERO:
        return LineCalculation(
            quantity=qty,
            unit_price=price,
            gross_amount=gross,
            discount_amount=disc,
            taxable_amount=net_after_discount,
            tax_rate=rate,
            tax_amount=ZERO,
            line_total=net_after_discount,
        )

    if tax_inclusive:
        divisor = Decimal("1") + (rate / HUNDRED)
        taxable = round_money(net_after_discount / divisor)
        tax = round_money(net_after_discount - taxable)
        total = net_after_discount
    else:
        taxable = net_after_discount
        tax = round_money(taxable * (rate / HUNDRED))
        total = round_money(taxable + tax)

    return LineCalculation(
        quantity=qty,
        unit_price=price,
        gross_amount=gross,
        discount_amount=disc,
        taxable_amount=taxable,
        tax_rate=rate,
        tax_amount=tax,
        line_total=total,
    )


def compute_weighted_average_cost(
    *,
    existing_qty: Decimal,
    existing_avg_cost: Decimal,
    incoming_qty: Decimal,
    incoming_unit_cost: Decimal,
) -> Decimal:
    """Weighted-average unit cost after a positive receipt (floors negative base qty at 0)."""
    base_qty = existing_qty if existing_qty > ZERO else ZERO
    total_qty = base_qty + incoming_qty
    if total_qty <= ZERO:
        return round_money(incoming_unit_cost)
    total_value = (base_qty * existing_avg_cost) + (incoming_qty * incoming_unit_cost)
    return round_money(total_value / total_qty)
