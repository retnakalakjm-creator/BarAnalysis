"""DF-03C storage and source mapping; no production ingestion or analytical rules."""
from decimal import Decimal, InvalidOperation, localcontext
import math
from instrument_identity import transaction


def migrate_vwap(path):
    with transaction(path) as c:
        cols = {r[1] for r in c.execute('PRAGMA table_info(bars)')}
        if not cols:
            raise ValueError('bars table required')
        for name, typ in [('vwap','REAL'), ('vwap_method','TEXT'), ('vwap_status','TEXT')]:
            if name not in cols:
                c.execute(f'ALTER TABLE bars ADD COLUMN {name} {typ}')
        c.execute('INSERT OR IGNORE INTO schema_version(version) VALUES (6)')


def _decimal(token):
    if token is None or str(token).strip() in ('', '-'):
        return None
    x = Decimal(str(token).strip())
    if not x.is_finite() or x <= 0:
        raise ValueError('invalid positive number')
    return x


def map_vwap(row, product):
    """Return (value, method, status) from a normalized source row; no writes."""
    if product == 'COMBINED':
        method, keys = 'REPORTED', ('AVG_PRICE','TTL_TRD_QNTY','LOW_PRICE','HIGH_PRICE')
    elif product == 'UDIFF_CM':
        method, keys = 'CALCULATED', ('TtlTrfVal','TtlTradgVol','LwPric','HghPric')
    else:
        raise ValueError('unsupported source product')
    try:
        if product == 'UDIFF_CM' and row.get('Sgmt') != 'CM':
            raise ValueError('not CM')
        value, qty, low, high = (_decimal(row.get(k)) for k in keys)
        if qty is not None and qty != qty.to_integral_value():
            raise ValueError('fractional quantity')
        if None in (value, qty, low, high):
            return None, None, 'UNAVAILABLE'
        with localcontext() as ctx:
            ctx.prec = 50
            result = value if method == 'REPORTED' else value / qty
            # Reported price and CM turnover are rounded to paise.
            tolerance = Decimal('0.005') if method == 'REPORTED' else Decimal('0.005') / qty
            if low > high or result < low-tolerance or result > high+tolerance:
                raise ValueError('outside traded range')
            result = float(result)
            if not math.isfinite(result) or result <= 0:
                raise ValueError('invalid stored value')
        return result, method, 'VALID'
    except (InvalidOperation, ValueError, OverflowError):
        return None, method, 'INVALID'


def reconcile_vwap(existing, incoming):
    """Pure merge decision. Conflict is sticky; no provenance or DB writes here."""
    if existing[2] == 'CONFLICT' or incoming[2] == 'CONFLICT':
        return None, None, 'CONFLICT'
    if existing[2] == 'VALID' and incoming[2] == 'VALID':
        # Same-method values must agree; cross-method agreement at reported precision.
        a,b = Decimal(str(existing[0])),Decimal(str(incoming[0]))
        if (a == b if existing[1] == incoming[1] else abs(a-b) <= Decimal('0.005')):
            # A reported price is the canonical representative when the two
            # methods agree at reported precision, independent of arrival order.
            if incoming[1] == 'REPORTED' and existing[1] == 'CALCULATED':
                return incoming
            return existing
        return None, None, 'CONFLICT'
    if existing[2] == 'VALID':
        return existing
    if incoming[2] == 'VALID' or existing[2] is None:
        return incoming
    return existing
