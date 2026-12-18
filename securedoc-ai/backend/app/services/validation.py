from decimal import Decimal, InvalidOperation
from typing import Any


def _to_decimal(val: Any) -> tuple[Decimal | None, bool]:
    """Safely convert a value to Decimal; returns (None, False) if empty or (None, True) if non-numeric."""
    if val is None or val == '':
        return None, False
    try:
        d = Decimal(str(val))
        if d.is_nan() or d.is_infinite():
            return None, True
        return d, False
    except (InvalidOperation, ValueError, TypeError):
        return None, True


def validate_invoice(
    items: list[dict],
    subtotal: Decimal | float | None,
    discount: Decimal | float | None,
    tax: Decimal | float | None,
    total: Decimal | float | None,
    shipping: Decimal | float | None = Decimal('0'),
    *,
    invoice_number: str | None = None,
    supplier_name: str | None = None,
    invoice_date: str | None = None,
    currency: str | None = None,
    confidence: float | None = None,
    uncached_formulas: list[str] | None = None,
    check_required: bool = False,
) -> dict[str, Any]:
    """Validate invoice fields, numeric types, line-item math, subtotal/tax/total consistency, and return structured errors."""
    errors: list[str] = []

    sub_d, sub_bad = _to_decimal(subtotal)
    disc_d, disc_bad = _to_decimal(discount)
    tax_d, tax_bad = _to_decimal(tax)
    tot_d, tot_bad = _to_decimal(total)
    ship_d, ship_bad = _to_decimal(shipping)

    for label, is_bad, d_val in [
        ('subtotal', sub_bad, sub_d),
        ('discount', disc_bad, disc_d),
        ('tax', tax_bad, tax_d),
        ('total', tot_bad, tot_d),
        ('shipping', ship_bad, ship_d),
    ]:
        if is_bad:
            errors.append(f"Non-numeric value for {label}")
        elif d_val is not None and d_val < Decimal('0'):
            errors.append(f"Negative value ({d_val}) for {label}")

    if check_required:
        if not invoice_number or not str(invoice_number).strip():
            errors.append("Missing required field: invoice_number")
        if not supplier_name or not str(supplier_name).strip():
            errors.append("Missing required field: supplier_name")
        if not invoice_date or not str(invoice_date).strip():
            errors.append("Missing required field: invoice_date")
        if not currency or not str(currency).strip():
            errors.append("Missing required field: currency")
        if tot_d is None and not tot_bad:
            errors.append("Missing required field: total")
        if confidence is not None and float(confidence) < 65.0:
            errors.append(f"Low extraction confidence ({float(confidence):.1f}%)")
        if uncached_formulas:
            errors.append(f"Spreadsheet contains {len(uncached_formulas)} uncached formula cell(s)")

    # Validate individual line items: qty * unit_price vs item.total
    calculated = Decimal('0')
    for idx, item in enumerate(items or [], 1):
        desc = str(item.get('description') or f'Item {idx}').strip()
        qty_d, qty_bad = _to_decimal(item.get('quantity'))
        price_d, price_bad = _to_decimal(item.get('unit_price'))
        line_tot_d, line_tot_bad = _to_decimal(item.get('total'))

        if qty_bad or price_bad or line_tot_bad:
            errors.append(f"Line item '{desc}' contains non-numeric quantity/price/total")
            continue

        qty_val = qty_d if qty_d is not None else Decimal('1')
        price_val = price_d if price_d is not None else Decimal('0')
        line_tot_val = line_tot_d if line_tot_d is not None else (qty_val * price_val)

        if qty_d is not None and price_d is not None and line_tot_d is not None:
            expected_line = qty_val * price_val
            if abs(expected_line - line_tot_val) > Decimal('0.05'):
                errors.append(
                    f"Line item '{desc}' math mismatch: {qty_val} x {price_val} = {expected_line:.2f}, extracted {line_tot_val:.2f}"
                )

        calculated += line_tot_val

    # Validate sum(items) vs subtotal when both exist
    if items and sub_d is not None and abs(calculated - sub_d) > Decimal('0.05'):
        errors.append(
            f"Line items sum ({calculated:.2f}) does not match extracted subtotal ({sub_d:.2f})"
        )

    # Validate subtotal - discount + tax + shipping vs total
    base = sub_d if sub_d is not None else (calculated if items else Decimal('0'))
    expected = base - (disc_d or Decimal('0')) + (tax_d or Decimal('0')) + (ship_d or Decimal('0'))
    difference = Decimal('0')
    if tot_d is not None and (sub_d is not None or items):
        difference = expected - tot_d
        if abs(difference) > Decimal('0.05'):
            errors.append(
                f"Total mismatch: expected {expected:.2f} (base {base:.2f} + tax {(tax_d or Decimal('0')):.2f} - discount {(disc_d or Decimal('0')):.2f}), extracted {tot_d:.2f}"
            )

    is_valid = len(errors) == 0
    message = 'Validated successfully' if is_valid else errors[0]
    return {
        'items_subtotal': str(calculated),
        'expected_total': str(expected),
        'difference': str(difference),
        'valid': is_valid,
        'errors': errors,
        'message': message,
    }


def cross_verify_invoices(
    doc_a: dict[str, Any],
    inv_a: dict[str, Any],
    items_a: list[dict[str, Any]],
    doc_b: dict[str, Any],
    inv_b: dict[str, Any],
    items_b: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare two processed documents (PDF-PDF or PDF-Excel) and report all field/amount/item mismatches."""
    mismatches: list[dict[str, Any]] = []

    text_fields = [
        ('invoice_number', 'Invoice Number'),
        ('supplier_name', 'Supplier Name'),
        ('customer_name', 'Customer Name'),
        ('invoice_date', 'Invoice Date'),
        ('currency', 'Currency'),
    ]
    for key, label in text_fields:
        va = (str(inv_a.get(key) or '').strip())
        vb = (str(inv_b.get(key) or '').strip())
        if va.lower() != vb.lower():
            mismatches.append({
                'field': key,
                'label': label,
                'value_a': inv_a.get(key),
                'value_b': inv_b.get(key),
                'reason': f"{label} mismatch: '{inv_a.get(key)}' vs '{inv_b.get(key)}'",
            })

    for key, label in [('subtotal', 'Subtotal'), ('tax', 'Tax'), ('total', 'Total')]:
        da, bad_a = _to_decimal(inv_a.get(key))
        db_val, bad_b = _to_decimal(inv_b.get(key))
        if (da is None) != (db_val is None):
            mismatches.append({
                'field': key,
                'label': label,
                'value_a': inv_a.get(key),
                'value_b': inv_b.get(key),
                'reason': f"{label} missing in one document ({inv_a.get(key)} vs {inv_b.get(key)})",
            })
        elif da is not None and db_val is not None and abs(da - db_val) > Decimal('0.05'):
            mismatches.append({
                'field': key,
                'label': label,
                'value_a': float(da),
                'value_b': float(db_val),
                'difference': float(da - db_val),
                'reason': f"{label} differs by {abs(da - db_val):.2f} ({da:.2f} vs {db_val:.2f})",
            })

    # Line-item comparison
    if len(items_a) != len(items_b):
        mismatches.append({
            'field': 'items_count',
            'label': 'Line Item Count',
            'value_a': len(items_a),
            'value_b': len(items_b),
            'reason': f"Line item count differs ({len(items_a)} items vs {len(items_b)} items)",
        })

    map_a = {str(it.get('description', '')).strip().lower(): it for it in items_a}
    map_b = {str(it.get('description', '')).strip().lower(): it for it in items_b}
    for desc in sorted(set(map_a.keys()) | set(map_b.keys())):
        if desc not in map_a:
            mismatches.append({
                'field': 'line_item',
                'label': f"Missing Item in A: {map_b[desc].get('description')}",
                'value_a': None,
                'value_b': map_b[desc].get('total'),
                'reason': f"Item '{map_b[desc].get('description')}' exists in document B but not document A",
            })
        elif desc not in map_b:
            mismatches.append({
                'field': 'line_item',
                'label': f"Missing Item in B: {map_a[desc].get('description')}",
                'value_a': map_a[desc].get('total'),
                'value_b': None,
                'reason': f"Item '{map_a[desc].get('description')}' exists in document A but not document B",
            })
        else:
            ta = float(map_a[desc].get('total') or 0)
            tb = float(map_b[desc].get('total') or 0)
            qa = float(map_a[desc].get('quantity') or 0)
            qb = float(map_b[desc].get('quantity') or 0)
            if abs(ta - tb) > 0.05 or abs(qa - qb) > 0.01:
                mismatches.append({
                    'field': 'line_item',
                    'label': f"Item Mismatch: {map_a[desc].get('description')}",
                    'value_a': {'qty': qa, 'total': ta},
                    'value_b': {'qty': qb, 'total': tb},
                    'reason': f"Item '{map_a[desc].get('description')}' differs (qty {qa} vs {qb}, total {ta:.2f} vs {tb:.2f})",
                })

    return {
        'match': len(mismatches) == 0,
        'mismatch_count': len(mismatches),
        'document_a': doc_a,
        'document_b': doc_b,
        'mismatches': mismatches,
    }
