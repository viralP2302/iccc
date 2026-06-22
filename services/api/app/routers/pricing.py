from __future__ import annotations

import csv
from datetime import datetime
from io import StringIO
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import graph_client
from app.database import get_db
from app.models import PricingCatalog

router = APIRouter(prefix="/admin/pricing", tags=["admin-pricing"])

SOURCE_TYPES = {"microsoft_sku", "service_plan", "enterprise_app", "group_based_access", "standalone_app"}
PRICING_SOURCES = {"finance_approved", "estimated", "unknown"}
CONFIDENCES = {"high", "medium", "low"}
TEMPLATE_COLUMNS = [
    "source_type",
    "source_id",
    "source_name",
    "display_name",
    "monthly_cost",
    "currency",
    "pricing_source",
    "confidence",
    "effective_from",
    "effective_to",
    "notes",
]


class PricingCatalogRow(BaseModel):
    id: UUID | None = None
    source_type: str
    source_id: str | None = None
    source_name: str
    display_name: str
    monthly_cost: float | None = None
    currency: str = "USD"
    pricing_source: str = "unknown"
    confidence: str = "low"
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    is_active: bool = True
    notes: str | None = None

    model_config = {"from_attributes": True}


def _parse_optional_datetime(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _normalize_row(raw: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    source_type = str(raw.get("source_type") or "").strip()
    source_name = str(raw.get("source_name") or "").strip()
    if source_type not in SOURCE_TYPES:
        return None, f"Invalid source_type: {source_type}"
    if not source_name and not raw.get("source_id"):
        return None, "source_name or source_id is required"

    pricing_source = str(raw.get("pricing_source") or "unknown").strip()
    confidence = str(raw.get("confidence") or "low").strip()
    if pricing_source not in PRICING_SOURCES:
        return None, f"Invalid pricing_source: {pricing_source}"
    if confidence not in CONFIDENCES:
        return None, f"Invalid confidence: {confidence}"

    raw_cost = raw.get("monthly_cost")
    monthly_cost = None
    if raw_cost not in {None, ""}:
        try:
            monthly_cost = float(raw_cost)
        except Exception:
            return None, f"Invalid monthly_cost: {raw_cost}"

    try:
        effective_from = _parse_optional_datetime(raw.get("effective_from"))
        effective_to = _parse_optional_datetime(raw.get("effective_to"))
    except Exception as exc:
        return None, f"Invalid effective date: {exc}"

    return {
        "source_type": source_type,
        "source_id": str(raw.get("source_id") or "").strip() or None,
        "source_name": source_name or str(raw.get("source_id") or "").strip(),
        "display_name": str(raw.get("display_name") or source_name or raw.get("source_id") or "").strip(),
        "monthly_cost": monthly_cost,
        "currency": str(raw.get("currency") or "USD").strip() or "USD",
        "pricing_source": pricing_source,
        "confidence": confidence,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "is_active": True,
        "notes": str(raw.get("notes") or "").strip() or None,
    }, None


def _upsert_pricing_row(db: Session, data: dict[str, Any]) -> str:
    query = db.query(PricingCatalog).filter(PricingCatalog.source_type == data["source_type"])
    if data.get("source_id"):
        query = query.filter(PricingCatalog.source_id == data["source_id"])
    else:
        query = query.filter(PricingCatalog.source_id.is_(None), PricingCatalog.source_name == data["source_name"])
    existing = query.first()
    if existing:
        for key, value in data.items():
            setattr(existing, key, value)
        existing.updated_at = datetime.utcnow()
        return "updated"
    db.add(PricingCatalog(**data))
    return "inserted"


@router.get("", response_model=list[PricingCatalogRow])
def list_pricing(db: Session = Depends(get_db)):
    return db.query(PricingCatalog).filter(PricingCatalog.is_active.is_(True)).order_by(PricingCatalog.source_type, PricingCatalog.display_name).all()


@router.get("/template", response_class=PlainTextResponse)
def pricing_template():
    return ",".join(TEMPLATE_COLUMNS) + "\n"


@router.post("/import")
async def import_pricing(request: Request, file: UploadFile | None = File(default=None), db: Session = Depends(get_db)):
    rows: list[dict[str, Any]] = []
    if file is not None:
        text = (await file.read()).decode("utf-8-sig", errors="replace")
        rows = [dict(row) for row in csv.DictReader(StringIO(text))]
    else:
        payload = await request.json()
        if not isinstance(payload, list):
            raise HTTPException(status_code=400, detail="JSON body must be a list of pricing rows.")
        rows = [dict(item) for item in payload]

    counts = {"inserted": 0, "updated": 0, "skipped": 0, "errors": []}
    for index, row in enumerate(rows, start=1):
        data, error = _normalize_row(row)
        if error or data is None:
            counts["skipped"] += 1
            counts["errors"].append({"row": index, "error": error})
            continue
        outcome = _upsert_pricing_row(db, data)
        counts[outcome] += 1
    db.commit()
    return counts


@router.get("/unmapped")
def unmapped_pricing(db: Session = Depends(get_db)):
    active = db.query(PricingCatalog).filter(PricingCatalog.is_active.is_(True)).all()
    priced_keys = {
        (row.source_type, (row.source_id or "").lower(), row.source_name.lower())
        for row in active
    }

    def is_priced(source_type: str, source_id: str | None, source_name: str | None) -> bool:
        source_id_key = (source_id or "").lower()
        source_name_key = (source_name or "").lower()
        return any(
            row_type == source_type
            and ((source_id_key and row_id == source_id_key) or (source_name_key and row_name == source_name_key))
            for row_type, row_id, row_name in priced_keys
        )

    skus = []
    apps = []
    warnings: list[str] = []
    try:
        for sku in graph_client.get_subscribed_skus():
            if not is_priced("microsoft_sku", sku.get("sku_id"), sku.get("sku_part_number")):
                skus.append(sku)
    except Exception as exc:
        warnings.append(f"Unable to load subscribed SKUs: {exc}")
    try:
        for app in graph_client.get_service_principals(limit=250):
            if not is_priced("enterprise_app", app.get("id"), app.get("display_name")):
                apps.append(app)
    except Exception as exc:
        warnings.append(f"Unable to load enterprise apps: {exc}")
    return {"microsoft_skus": skus, "enterprise_apps": apps, "group_based_access": [], "warnings": warnings}
