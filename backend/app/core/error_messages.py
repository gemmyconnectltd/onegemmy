"""Turns technical failures (request validation, database constraints) into messages a person can act on.

Every message names the field, says what is wrong and, where it helps, what a valid value looks like. Nothing here reveals
another record's data, internal table names or SQL: constraint details are reduced to the field names involved.
"""
import re
from typing import Any

# Columns that scope a record to its business; never named to the user (they did not type them).
_SCOPE_COLUMNS = {"tenant_id", "branch_id", "business_id", "company_id", "id"}

# Words a field name does not spell well on its own.
_LABELS = {
    "sku": "SKU", "vat": "VAT", "tin": "TIN", "uom": "Unit", "url": "Link", "id": "ID", "po": "PO", "qty": "Quantity",
    "email": "Email", "phone": "Phone number", "dob": "Date of birth", "bom": "Recipe",
}

_GENERIC_LOCS = {"body", "query", "path", "header", "cookie"}


def field_label(name: str) -> str:
    """`selling_price` -> "Selling price", `supplier_id` -> "Supplier", `sku` -> "SKU"."""
    raw = str(name)
    if raw in _LABELS:
        return _LABELS[raw]
    if raw.endswith("_ids"):
        raw = raw[:-4] + "s"
    elif raw.endswith("_id") and raw != "_id":
        raw = raw[:-3]
    words = [w for w in re.split(r"[_\s]+|(?<=[a-z])(?=[A-Z])", raw) if w]
    if not words:
        return "This field"
    out = []
    for i, w in enumerate(words):
        mapped = _LABELS.get(w.lower(), w.lower())
        out.append(mapped if i == 0 or mapped.isupper() else mapped.lower())
    text = " ".join(out)
    return text[0].upper() + text[1:]


def _path(loc: tuple | list) -> tuple[str, str]:
    """The field key (`lines.0.quantity`) and a human label ("Line 1: Quantity") for a pydantic error location."""
    parts = [p for p in loc if p not in _GENERIC_LOCS]
    # Union / tagged models add the type name to the location (e.g. "function-after[...]"); drop those.
    parts = [p for p in parts if not (isinstance(p, str) and ("[" in p or p.startswith("function-")))]
    if not parts:
        return "__all__", "This form"
    key = ".".join(str(p) for p in parts)
    label_bits: list[str] = []
    for i, p in enumerate(parts):
        if isinstance(p, int):
            container = parts[i - 1] if i else "item"
            noun = field_label(str(container)).rstrip("s") or "Item"
            label_bits[-1:] = [f"{noun} {p + 1}"]
        else:
            label_bits.append(field_label(p))
    label = ": ".join(label_bits) if len(label_bits) > 1 else label_bits[0]
    return key, label


def _fmt_number(v: Any) -> str:
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else str(v)
    except (TypeError, ValueError):
        return str(v)


def validation_message(err: dict) -> tuple[str, str]:
    """One pydantic error -> (field key, sentence)."""
    key, label = _path(err.get("loc") or ())
    kind = err.get("type", "")
    ctx = err.get("ctx") or {}
    msg = str(err.get("msg") or "")
    name = str((err.get("loc") or [""])[-1])
    is_ref = name.endswith(("_id", "_ids"))
    lower = label[0].lower() + label[1:] if label else label

    if kind == "missing":
        if key == "__all__":
            text = "Some required details are missing. Fill in the form and try again."
        elif name.endswith("_ids"):
            text = f"Select at least one {lower.rstrip('s')}."
        else:
            text = f"Select a {lower}." if is_ref else f"{label} is required."
    elif kind == "string_too_short":
        n = ctx.get("min_length", 1)
        text = f"{label} is required." if n == 1 else f"{label} must be at least {n} characters."
    elif kind == "string_too_long":
        text = f"{label} must be {ctx.get('max_length')} characters or fewer."
    elif kind == "too_short":
        n = ctx.get("min_length", 1)
        text = f"Add at least one {lower.rstrip('s')}." if n == 1 else f"{label} needs at least {n} entries."
    elif kind == "too_long":
        text = f"{label} can have at most {ctx.get('max_length')} entries."
    elif kind == "greater_than":
        gt = _fmt_number(ctx.get("gt"))
        text = f"{label} must be greater than zero." if gt == "0" else f"{label} must be greater than {gt}."
    elif kind == "greater_than_equal":
        ge = _fmt_number(ctx.get("ge"))
        text = f"{label} cannot be negative." if ge == "0" else f"{label} must be {ge} or more."
    elif kind == "less_than":
        text = f"{label} must be less than {_fmt_number(ctx.get('lt'))}."
    elif kind == "less_than_equal":
        text = f"{label} must be {_fmt_number(ctx.get('le'))} or less."
    elif kind in {"int_parsing", "int_type", "int_from_float"}:
        text = f"{label} must be a whole number."
    elif kind in {"float_parsing", "float_type", "decimal_parsing", "decimal_type", "finite_number"}:
        text = f"{label} must be a number."
    elif kind == "decimal_max_places":
        text = f"{label} can have at most {ctx.get('decimal_places')} decimal places."
    elif kind in {"decimal_max_digits", "decimal_whole_digits"}:
        text = f"{label} is too large."
    elif kind in {"bool_parsing", "bool_type"}:
        text = f"{label} must be yes or no."
    elif kind.startswith("datetime") or kind == "date_from_datetime_inexact":
        text = f"{label} must be a valid date and time."
    elif kind.startswith("date"):
        text = f"{label} must be a valid date, such as 2026-01-31."
    elif kind.startswith("time"):
        text = f"{label} must be a valid time, such as 14:30."
    elif kind in {"uuid_parsing", "uuid_type", "uuid_version"}:
        text = f"Select a valid {lower}." if is_ref else f"{label} is not a valid reference."
    elif kind in {"enum", "literal_error"}:
        expected = ctx.get("expected")
        text = f"{label} must be one of: {expected}." if expected else f"Choose a valid {lower}."
    elif kind == "string_pattern_mismatch":
        text = f"{label} is not in the expected format."
    elif kind in {"url_parsing", "url_type", "url_scheme"}:
        text = f"{label} must be a full web address, such as https://example.com."
    elif kind in {"model_type", "model_attributes_type", "dict_type"} and key == "__all__":
        text = "The form could not be read. Refresh the page and try again."
    elif kind in {"model_type", "model_attributes_type", "dict_type", "list_type"}:
        text = f"{label} is not in the expected format."
    elif kind == "json_invalid":
        key, text = "__all__", "The form could not be read. Refresh the page and try again."
    elif kind == "extra_forbidden":
        text = f"{label} is not accepted here."
    elif kind == "value_error":
        detail = re.sub(r"^Value error,\s*", "", msg).strip()
        if "valid email" in detail.lower():
            text = "Enter a valid email address, such as name@example.com."
        else:
            text = detail[0].upper() + detail[1:] if detail else f"{label} is not valid."
            if not text.endswith((".", "!", "?")):
                text += "."
    elif kind == "assertion_error":
        detail = re.sub(r"^Assertion failed,\s*", "", msg).strip()
        text = detail or f"{label} is not valid."
    else:
        text = f"{label}: {msg[0].lower() + msg[1:] if msg else 'not valid'}."
    return key, text


def summarise_validation(errors: list[dict]) -> tuple[str, dict[str, list[str]], list[dict]]:
    """All of a request's validation errors -> (summary sentence, field -> messages, a flat list for older clients)."""
    fields: dict[str, list[str]] = {}
    flat: list[dict] = []
    for err in errors:
        key, text = validation_message(err)
        if text not in fields.setdefault(key, []):
            fields[key].append(text)
            flat.append({"field": key, "message": text, "type": err.get("type")})
    messages = [m["message"] for m in flat]
    if not messages:
        return "Please check the form and try again.", fields, flat
    if len(messages) == 1:
        return messages[0], fields, flat
    shown = " ".join(messages[:4])
    more = f" (and {len(messages) - 4} more)" if len(messages) > 4 else ""
    return f"Please correct {len(messages)} fields. {shown}{more}", fields, flat


# ---- database constraints -------------------------------------------------------------------------------------------

_KEY_COLUMNS = re.compile(r"Key \(([^)]*)\)")


def _pg_error(exc: Exception) -> tuple[str | None, str, str | None]:
    """(sqlstate, detail text, constraint name) from a SQLAlchemy IntegrityError over asyncpg or psycopg."""
    orig = getattr(exc, "orig", None)
    candidates = [orig, getattr(orig, "__cause__", None)]
    state = detail = constraint = None
    for c in candidates:
        if c is None:
            continue
        state = state or getattr(c, "sqlstate", None) or getattr(c, "pgcode", None)
        detail = detail or getattr(c, "detail", None)
        constraint = constraint or getattr(c, "constraint_name", None)
        diag = getattr(c, "diag", None)
        if diag is not None:
            detail = detail or getattr(diag, "message_detail", None)
            constraint = constraint or getattr(diag, "constraint_name", None)
    text = str(detail or orig or exc)
    if state is None:
        low = text.lower()
        state = "23505" if "duplicate key" in low or "unique" in low else "23503" if "foreign key" in low else None
    return state, text, constraint


def _columns(text: str, constraint: str | None) -> list[str]:
    m = _KEY_COLUMNS.search(text)
    cols = [c.strip().strip('"') for c in m.group(1).split(",")] if m else []
    cols = [c for c in cols if c and c not in _SCOPE_COLUMNS and "(" not in c]
    return cols


def integrity_message(exc: Exception) -> tuple[int, str, str, dict[str, list[str]] | None]:
    """A database constraint failure -> (HTTP status, code, sentence, field errors). Values from the database are never echoed."""
    state, text, constraint = _pg_error(exc)
    cols = _columns(text, constraint)
    if state == "23505":
        if cols:
            label = " and ".join(field_label(c) for c in cols)
            lower = label if label.isupper() else label[0].lower() + label[1:]
            msg = f"Another record in your business already uses this {lower}. Enter a different {lower}."
            return 409, "DUPLICATE", msg, {c: [f"This {lower} is already in use."] for c in cols}
        return 409, "DUPLICATE", "This record already exists. Change the details that must be unique and try again.", None
    if state == "23503":
        if "is still referenced" in text or "still referenced" in text:
            return 409, "IN_USE", "This record is used by other records, so it can't be changed or removed this way.", None
        if cols:
            label = field_label(cols[0])
            lower = label[0].lower() + label[1:]
            return 422, "INVALID_REFERENCE", f"The selected {lower} could not be found. It may have been removed; select another one.", {cols[0]: [f"Select another {lower}."]}
        return 422, "INVALID_REFERENCE", "One of the selected records could not be found. It may have been removed; refresh and try again.", None
    if state == "23502":
        m = re.search(r'column "([^"]+)"', text)
        if m:
            label = field_label(m.group(1))
            return 422, "VALIDATION_ERROR", f"{label} is required.", {m.group(1): [f"{label} is required."]}
        return 422, "VALIDATION_ERROR", "A required value is missing.", None
    if state == "23514":
        return 422, "VALIDATION_ERROR", "One of the values is outside what is allowed. Check the amounts and quantities and try again.", None
    return 409, "CONFLICT", "This change conflicts with existing data. Refresh and try again.", None
