"""Expense limits, claim listing, and claim submission tools."""

from __future__ import annotations

import datetime
from typing import Any

from core import _delete, _get, _post, _strip_html, _upload_attachments, mcp

EXPENSE_TYPES = {
    1: "Medical",
    2: "Food",
    3: "Travel",
    4: "Fee",
    5: "Fitness",
    7: "Miscellaneous",
    8: "Internet",
    9: "Chair",
    10: "Gift",
    11: "Work From Home",
}

EXPENSE_STATUSES = {
    1: "pending",
    2: "in_progress",
    3: "reimbursed",
    4: "disapproved",
    5: "draft",
}

MEDICAL_CLAIMED_FOR = {
    1: "Self",
    2: "Parent",
    3: "Spouse",
    4: "Children",
}

MEDICAL_PURPOSES = {
    1: "OPD",
    2: "Hospitalization",
    3: "Glasses",
    4: "Medical Equipment",
}

# Service details are scoped to a medical_purpose:
#   OPD (1): 1, 2, 3, 4, 5, 8
#   Hospitalization (2): 6, 7
MEDICAL_SERVICE_DETAILS = {
    1: "Prescribed Chronic Diseases Medicine",
    2: "Dental Procedure",
    3: "ENT",
    4: "Skin Treatment",
    5: "Therapy Session",
    6: "Maternity",
    7: "Surgery & Procedure",
    8: "Other",
}

FOOD_PURPOSES = {
    1: "Quarterly Lunch",
    2: "Late Sitting",
    3: "Client Sponsored Lunch",
}

TRAVEL_PURPOSES = {
    1: "Recreational Trip",
    2: "Official Trip",
    3: "Miscellaneous",
}

FEE_PURPOSES = {
    1: "Training/Online Course",
    2: "Certification",
    3: "Exam",
}

GIFT_PURPOSES = {
    1: "Work Anniversary",
    2: "Birthday",
}

DETAIL_ENUMS = {
    "medical_claimed_for": MEDICAL_CLAIMED_FOR,
    "medical_purpose": MEDICAL_PURPOSES,
    "medical_service_detail": MEDICAL_SERVICE_DETAILS,
    "travel_purpose": TRAVEL_PURPOSES,
    "food_purpose": FOOD_PURPOSES,
    "fee_purpose": FEE_PURPOSES,
    "gift_purpose": GIFT_PURPOSES,
}

EXPENSE_DETAIL_KEYS = (
    "travel_purpose",
    "food_purpose",
    "fee_purpose",
    "gift_purpose",
    "number_of_children",
    "medical_claimed_for",
    "medical_service_detail",
    "medical_purpose",
    "person_training",
)


def _expand_details(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in EXPENSE_DETAIL_KEYS:
        value = raw.get(key)
        if value is None:
            continue
        out[key] = value
        enum = DETAIL_ENUMS.get(key)
        if enum is not None and value in enum:
            out[f"{key}_name"] = enum[value]
    return out


@mcp.tool()
def get_expense_limits(year: int | None = None) -> dict[str, Any]:
    """Get the user's expense limits and amounts availed for a calendar year.

    Args:
        year: Calendar year (e.g., 2026). Defaults to the current year.

    Returns a list of `{expense_type, entitled_limit, availed, remaining,
    is_open, is_once_lifetime}`. When `is_open=True` and `entitled_limit=0`,
    the category has no preset cap. `remaining` is computed only when
    `entitled_limit > 0`.
    """
    if year is None:
        year = datetime.date.today().year
    raw = _get(f"/api/v1/expenses/limits-and-availed/?year={year}")
    items = []
    for it in raw:
        availed = it.get("availed") or 0
        limit = it.get("entitled_limit") or 0
        remaining = (limit - availed) if limit and limit > 0 else None
        etype = it.get("expense_type")
        items.append({
            "expense_type": etype,
            "expense_type_name": EXPENSE_TYPES.get(etype),
            "entitled_limit": it.get("entitled_limit"),
            "availed": it.get("availed"),
            "remaining": remaining,
            "is_open": it.get("is_open"),
            "is_once_lifetime": it.get("is_once_lifetime"),
        })
    return {"year": year, "limits": items}


@mcp.tool()
def get_expenses(
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """List the authenticated user's expense claims in a date range.

    Args:
        from_date: Start date "YYYY-MM-DD". Defaults to Jan 1 of current year.
        to_date: End date "YYYY-MM-DD". Defaults to Dec 31 of current year.
        limit: Page size. Default 20.
        offset: Pagination offset. Default 0.

    Returns:
        - `count`: status bucket totals (pending, in_progress, reimbursed,
          disapproved, draft, total).
        - `expenses`: cleaned claim list with HTML stripped from `comments`.
          Type-specific fields (medical_*, gift_purpose, etc.) are grouped
          under `details` and included only when non-null.
          Status codes observed: 1 = pending, 2 = in_progress, 3 = reimbursed.
        - `next_offset`: next-page offset if more results exist, else None.
    """
    if from_date is None or to_date is None:
        year = datetime.date.today().year
        from_date = from_date or f"{year}-01-01"
        to_date = to_date or f"{year}-12-31"
    raw = _get(
        "/api/v1/expenses/person_expense/"
        f"?from_date={from_date}&to_date={to_date}&limit={limit}&offset={offset}"
    )

    expenses = []
    for r in raw.get("results", []):
        details = _expand_details(r)
        etype = r.get("expense_type")
        status = r.get("status")
        item: dict[str, Any] = {
            "id": r.get("id"),
            "title": r.get("title"),
            "description": r.get("description"),
            "expense_type": etype,
            "expense_type_name": EXPENSE_TYPES.get(etype),
            "expense_date": r.get("expense_date"),
            "applied_date": r.get("expense_applied_date"),
            "completion_date": r.get("completion_date"),
            "expense_month": r.get("expense_month"),
            "status": status,
            "status_name": EXPENSE_STATUSES.get(status),
            "amount_claimed": r.get("amount_claimed"),
            "amount_paid": r.get("amount_paid"),
            "comments": _strip_html(r.get("comments")),
            "rejection_reason": r.get("rejection_reason"),
        }
        if details:
            item["details"] = details
        expenses.append(item)

    next_offset = offset + limit if raw.get("next") else None

    return {
        "count": raw.get("count"),
        "expenses": expenses,
        "next_offset": next_offset,
    }


@mcp.tool()
def get_expense(expense_id: int) -> dict[str, Any]:
    """Get full details of a single expense claim.

    Compared to `get_expenses` list entries, this also returns:
        - `attachments`: receipts/proofs as `{id, name, url}` (S3 signed URLs).
        - `limits`: type-specific sub-limits (e.g., for medical:
          opd, hospitalization, glasses, medical_equipment).
        - `training_name`, `training_amount`: populated only for training
          expenses (omitted when null).

    Status codes observed: 1 = pending, 2 = in_progress, 3 = reimbursed.
    """
    raw = _get(f"/api/v1/expenses/person_expense/{expense_id}/")
    details = _expand_details(raw)
    etype = raw.get("expense_type")
    status = raw.get("status")

    item: dict[str, Any] = {
        "id": raw.get("id"),
        "title": raw.get("title"),
        "description": raw.get("description"),
        "expense_type": etype,
        "expense_type_name": EXPENSE_TYPES.get(etype),
        "expense_date": raw.get("expense_date"),
        "expense_month": raw.get("expense_month"),
        "completion_date": raw.get("completion_date"),
        "status": status,
        "status_name": EXPENSE_STATUSES.get(status),
        "amount_claimed": raw.get("amount_claimed"),
        "amount_paid": raw.get("amount_paid"),
        "comments": _strip_html(raw.get("comments")),
        "rejection_reason": raw.get("rejection_reason"),
        "attachments": [
            {"id": a.get("id"), "name": a.get("name"), "url": a.get("attachment")}
            for a in (raw.get("attachments") or [])
        ],
        "limits": raw.get("limits"),
        "people": raw.get("people") or [],
    }
    if raw.get("training_name") is not None:
        item["training_name"] = raw.get("training_name")
    if raw.get("training_amount") is not None:
        item["training_amount"] = raw.get("training_amount")
    if details:
        item["details"] = details
    return item


@mcp.tool()
def upload_attachment(paths: list[str]) -> list[dict[str, Any]]:
    """Upload local files as temporary attachments (e.g., expense receipts).

    The returned dicts can be passed into `apply_expense` as `attachments`.
    Alternatively, pass file paths to `apply_expense` directly via
    `attachment_paths` to upload and submit in one call.

    Args:
        paths: Absolute local file paths (images, PDFs, etc.).

    Returns:
        List of `{attachment, file_path, name}` dicts, one per file.
        `attachment` is a temporary signed S3 URL; `file_path` is the
        S3 key the server uses to attach the file to the claim.
    """
    return _upload_attachments(paths)


@mcp.tool()
def apply_expense(
    expense_type: int,
    amount_claimed: int,
    attachment_paths: list[str] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    comments: str = "",
    status: int = 1,
    expense_month: str | None = None,
    medical_claimed_for: int | None = None,
    medical_purpose: int | None = None,
    medical_service_detail: int | None = None,
    gift_purpose: int | None = None,
    food_purpose: int | None = None,
    travel_purpose: int | None = None,
    fee_purpose: int | None = None,
    number_of_children: int | None = None,
    person_training: int | None = None,
) -> dict[str, Any]:
    """Submit a new expense claim. Returns `{expense_id}` on success.

    Args:
        expense_type: 1=Medical, 2=Food, 3=Travel, 4=Fee, 5=Fitness,
            7=Miscellaneous, 8=Internet, 9=Chair, 10=Gift, 11=Work From Home.
        amount_claimed: PKR amount claimed.
        attachment_paths: Local file paths to upload as receipts. Convenience
            shortcut; equivalent to calling `upload_attachment` first.
            If a SINGLE expense has more than 10 image attachments, first
            combine them into collages (multiple images tiled into one image)
            so that 10 or fewer files are uploaded for that expense. This
            limit is per-expense: do NOT start collaging just because many
            attachments were provided across several expenses — only collage
            when one expense on its own exceeds 10 images. Non-image files
            (e.g. PDFs) are not collaged.
        attachments: Pre-uploaded attachment dicts (from `upload_attachment`).
            If both `attachment_paths` and `attachments` are given, both are
            sent.
        comments: Free-text comment. Auto-wrapped in `<p>...</p>` if plain text.
        status: 1 = submit (default), 5 = save as draft.
        expense_month: "YYYY-MM-DD" (last day of the month).
            Required for Internet (8) and Work From Home (11).

        Type-specific fields (set only the ones that apply to the type):
        medical_claimed_for: 1=Self, 2=Parent, 3=Spouse, 4=Children.
            Required for Medical (1).
        medical_purpose: 1=OPD, 2=Hospitalization, 3=Glasses,
            4=Medical Equipment. Required for Medical (1).
        medical_service_detail: 1=Prescribed Chronic Diseases Medicine,
            2=Dental Procedure, 3=ENT, 4=Skin Treatment, 5=Therapy Session,
            6=Maternity, 7=Surgery & Procedure, 8=Other. Required for Medical.
            Note: details 1-5,8 are scoped to purpose=OPD; 6-7 to
            purpose=Hospitalization.
        gift_purpose: 1=Work Anniversary, 2=Birthday. Required for Gift (10).
        food_purpose: 1=Quarterly Lunch, 2=Late Sitting,
            3=Client Sponsored Lunch. Required for Food (2).
        travel_purpose: 1=Recreational Trip, 2=Official Trip,
            3=Miscellaneous. Required for Travel (3).
        fee_purpose: 1=Training/Online Course, 2=Certification, 3=Exam.
            Required for Fee (4).
    """
    if comments and "<" not in comments:
        comments = f"<p>{comments}</p>"

    merged: list[dict[str, Any]] = []
    if attachment_paths:
        merged.extend(_upload_attachments(attachment_paths))
    if attachments:
        merged.extend(attachments)

    payload: dict[str, Any] = {
        "expense_type": expense_type,
        "amount_claimed": amount_claimed,
        "status": status,
        "comments": comments,
        "attachments": merged,
    }
    for key, value in (
        ("expense_month", expense_month),
        ("medical_claimed_for", medical_claimed_for),
        ("medical_purpose", medical_purpose),
        ("medical_service_detail", medical_service_detail),
        ("gift_purpose", gift_purpose),
        ("food_purpose", food_purpose),
        ("travel_purpose", travel_purpose),
        ("fee_purpose", fee_purpose),
        ("number_of_children", number_of_children),
        ("person_training", person_training),
    ):
        if value is not None:
            payload[key] = value

    return _post("/api/v1/expenses/person_expense/", payload)


@mcp.tool()
def delete_expense(expense_id: int) -> dict[str, Any]:
    """Delete an expense claim.

    Args:
        expense_id: Claim id (from `get_expenses` -> `expenses[].id`, or
            returned by `apply_expense` as `expense_id`).
    """
    return _delete(f"/api/v1/expenses/person_expense/{expense_id}/")
