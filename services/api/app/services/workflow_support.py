from __future__ import annotations

import asyncio
import html
import io
import json
import mimetypes
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

import httpx

from app.config import settings


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "licence_inclusions.json"
KNOWN_APPS = [
    "Salesforce",
    "GitHub Enterprise",
    "Jira Cloud",
    "Slack",
    "Adobe Creative Cloud",
    "Zoom",
    "SAP",
    "AWS",
    "Microsoft Teams",
    "SharePoint",
    "OneDrive",
    "Workday",
    "NetSuite",
    "Confluence",
    "Microsoft 365 E3",
    "Microsoft 365 E5",
]


@lru_cache
def load_licence_inclusions() -> dict[str, dict]:
    with CONFIG_PATH.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return {str(name): details for name, details in payload.items()}


def get_licence_info(name: str) -> dict | None:
    name_lower = name.strip().lower()
    for license_name, details in load_licence_inclusions().items():
        if license_name.lower() == name_lower:
            return {"name": license_name, **details}
    return None


def _normalize_requested_access(items: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        value = re.sub(r"\s+", " ", str(item or "")).strip()
        if not value:
            continue
        key = value.lower()
        if key in seen:
            continue
        cleaned.append(value)
        seen.add(key)
    return cleaned


def summarize_access_package(items: list[str]) -> dict[str, object]:
    selected = _normalize_requested_access(items)
    warnings: list[str] = []
    included_access: dict[str, list[str]] = {}
    estimated_monthly_cost = 0.0

    for item in selected:
        info = get_licence_info(item)
        if not info:
            continue
        estimated_monthly_cost += float(info.get("cost_per_user_month") or 0)
        includes = [str(value) for value in info.get("includes") or [] if str(value).strip()]
        included_access[item] = includes
        lower_selected = {value.lower() for value in selected}
        for included in includes:
            if included.lower() in lower_selected:
                warnings.append(f"{included} is already included in {item}.")

    return {
        "normalized_access": selected,
        "included_access": included_access,
        "warnings": list(dict.fromkeys(warnings)),
        "estimated_monthly_cost": round(estimated_monthly_cost, 2),
    }


def _guess_document_content_type(filename: str) -> str:
    content_type, _ = mimetypes.guess_type(filename)
    return content_type or "application/octet-stream"


def _normalize_document_text(text: str) -> str:
    cleaned = (text or "").replace("\r", "\n")
    lines = cleaned.splitlines()
    normalized: list[str] = []
    index = 0

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if "|" in stripped and index + 1 < len(lines):
            header_cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            separator = lines[index + 1].strip()
            is_table = bool(re.fullmatch(r"\|?[\s:\-|\t]+\|?", separator))

            if is_table:
                table_rows: list[list[str]] = []
                row_index = index
                while row_index < len(lines) and "|" in lines[row_index]:
                    row_text = lines[row_index].strip()
                    if row_index != index + 1:
                        cells = [cell.strip() for cell in row_text.strip("|").split("|")]
                        table_rows.append(cells)
                    row_index += 1

                if len(header_cells) >= 2 and table_rows:
                    first_header = header_cells[0].lower()
                    second_header = header_cells[1].lower()
                    if first_header in {"field", "label", "key"} and second_header in {"value", "details", "content"}:
                        for row in table_rows[1:]:
                            if len(row) >= 2 and row[0] and row[1]:
                                normalized.append(f"{row[0]}: {row[1]}")
                        index = row_index
                        continue

        normalized.append(line)
        index += 1

    return "\n".join(normalized).strip()


def _extract_table_field_pairs(text: str) -> dict[str, str]:
    pairs: dict[str, str] = {}

    html_rows = re.findall(
        r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*</tr>",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for raw_key, raw_value in html_rows:
        key = re.sub(r"<[^>]+>", " ", html.unescape(raw_key))
        value = re.sub(r"<[^>]+>", " ", html.unescape(raw_value))
        key = re.sub(r"\s+", " ", key).strip().lower()
        value = re.sub(r"\s+", " ", value).strip()
        if key and value:
            pairs[key] = value

    normalized_lines = _normalize_document_text(text).splitlines()
    for line in normalized_lines:
        if ":" not in line:
            continue
        left, right = line.split(":", 1)
        key = left.strip().lower()
        value = right.strip()
        if key and value and key not in pairs:
            pairs[key] = value

    return pairs


def extract_document_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore
        except Exception as exc:
            raise ValueError("PDF extraction dependency is not installed. Add pypdf to enable PDF uploads.") from exc
        reader = PdfReader(io.BytesIO(content))
        raw_text = "\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
        return _normalize_document_text(raw_text)
    if suffix == ".docx":
        try:
            from docx import Document  # type: ignore

            document = Document(io.BytesIO(content))
            raw_text = "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
            return _normalize_document_text(raw_text)
        except Exception:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                xml_bytes = archive.read("word/document.xml")
            root = ElementTree.fromstring(xml_bytes)
            text_parts = [node.text for node in root.iter() if node.text]
            raw_text = "\n".join(text_parts).strip()
            return _normalize_document_text(raw_text)
    if suffix == ".txt":
        return _normalize_document_text(content.decode("utf-8", errors="ignore").strip())
    raise ValueError("Unsupported file format. Use PDF, DOCX, or TXT.")


async def _extract_document_text_with_azure(filename: str, content: bytes) -> str:
    endpoint = (settings.azure_document_intelligence_endpoint or "").rstrip("/")
    key = settings.azure_document_intelligence_key
    model_id = settings.azure_document_intelligence_model_id
    api_version = settings.azure_document_intelligence_api_version

    if not endpoint or not key:
        raise ValueError("Azure Document Intelligence is not configured.")

    analyze_url = (
        f"{endpoint}/documentintelligence/documentModels/{model_id}:analyze"
        f"?api-version={api_version}&outputContentFormat=markdown"
    )
    headers = {
        "Ocp-Apim-Subscription-Key": key,
        "Content-Type": _guess_document_content_type(filename),
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(analyze_url, headers=headers, content=content)
        response.raise_for_status()

        operation_location = response.headers.get("Operation-Location")
        if not operation_location:
            raise ValueError("Azure Document Intelligence did not return an operation URL.")

        for _ in range(20):
            poll_response = await client.get(
                operation_location,
                headers={"Ocp-Apim-Subscription-Key": key},
            )
            poll_response.raise_for_status()
            payload = poll_response.json()
            status = str(payload.get("status") or "").lower()

            if status == "succeeded":
                analyze_result = payload.get("analyzeResult") or {}
                text = analyze_result.get("content") or ""
                if not text:
                    text = "\n".join(
                        str(item.get("content") or "").strip()
                        for item in analyze_result.get("paragraphs") or []
                        if str(item.get("content") or "").strip()
                    ).strip()
                return _normalize_document_text(text)

            if status in {"failed", "error", "cancelled"}:
                error = payload.get("error") or {}
                message = error.get("message") or "Azure Document Intelligence failed to analyze the document."
                raise ValueError(str(message))

            retry_after = poll_response.headers.get("Retry-After")
            wait_seconds = 1.5
            if retry_after:
                try:
                    wait_seconds = max(float(retry_after), 0.5)
                except ValueError:
                    wait_seconds = 1.5
            await asyncio.sleep(wait_seconds)

    raise ValueError("Azure Document Intelligence timed out while analyzing the document.")


async def extract_document_text_with_provider(filename: str, content: bytes) -> tuple[str, list[str], str]:
    provider = (settings.workflow_document_parser_provider or "local").strip().lower()
    wants_azure = provider in {"azure", "azure-doc-intelligence", "document-intelligence", "auto"}
    has_azure = bool(settings.azure_document_intelligence_endpoint and settings.azure_document_intelligence_key)

    if wants_azure and has_azure:
        try:
            return (
                await _extract_document_text_with_azure(filename, content),
                ["Parsed with Azure Document Intelligence."],
                "azure",
            )
        except Exception as exc:
            local_text = extract_document_text(filename, content)
            return (
                local_text,
                [f"Azure parser unavailable, used local fallback instead: {exc}"],
                "local",
            )

    return extract_document_text(filename, content), [], "local"


def extract_workflow_fields(text: str) -> dict[str, object]:
    extracted: dict[str, object] = {}
    cleaned = re.sub(r"\r", "\n", text or "")
    field_pairs = _extract_table_field_pairs(cleaned)

    pair_aliases = {
        "full_name": ["full name", "employee", "candidate", "new hire", "name"],
        "personal_email": ["email (personal)", "personal email", "email"],
        "work_email": ["work email (to be provisioned)", "work email"],
        "job_title": ["job title", "title", "position", "role"],
        "department": ["department", "team"],
        "business_unit": ["business unit"],
        "manager": ["manager", "reports to", "reporting manager"],
        "manager_email": ["manager email"],
        "start_date": ["start date", "joining date", "date of joining"],
        "employee_type": ["employment type", "employee type", "worker type"],
        "office_location": ["office location", "office", "location"],
        "phone": ["phone", "mobile", "contact number"],
    }

    for target_field, aliases in pair_aliases.items():
        for alias in aliases:
            value = field_pairs.get(alias)
            if value:
                extracted[target_field] = value
                break

    if "employee_type" in extracted:
        raw_type = str(extracted["employee_type"]).strip().lower()
        extracted["employee_type"] = {
            "full-time": "Full-Time",
            "full time": "Full-Time",
            "fte": "Full-Time",
            "contractor": "Contractor",
            "intern": "Intern",
        }.get(raw_type, str(extracted["employee_type"]).strip().title())

    field_patterns = {
        "full_name": [
            r"(?im)^(?:employee|candidate|new hire|name)\s*[:\-]\s*([A-Z][A-Za-z' -]{2,})$",
        ],
        "job_title": [
            r"(?im)^(?:job title|title|position|role)\s*[:\-]\s*([^\n]{2,120})$",
        ],
        "department": [
            r"(?im)^(?:department|team)\s*[:\-]\s*([^\n]{2,120})$",
        ],
        "business_unit": [
            r"(?im)^(?:business unit)\s*[:\-]\s*([^\n]{2,120})$",
        ],
        "manager_email": [
            r"(?im)^(?:manager email)\s*[:\-]\s*([\w.\-+]+@[\w.\-]+\.\w{2,})$",
        ],
        "manager": [
            r"(?im)^(?:manager|reports to|reporting manager)\s*[:\-]\s*([^\n]{2,120})$",
        ],
        "office_location": [
            r"(?im)^(?:office|location|office location)\s*[:\-]\s*([^\n]{2,120})$",
        ],
        "personal_email": [
            r"(?im)^(?:personal email|email)\s*[:\-]\s*([\w.\-+]+@[\w.\-]+\.\w{2,})$",
        ],
        "phone": [
            r"(?im)^(?:phone|mobile|contact number)\s*[:\-]\s*([+\d][\d\s\-()]{6,})$",
        ],
    }

    for field, patterns in field_patterns.items():
        if extracted.get(field):
            continue
        for pattern in patterns:
            match = re.search(pattern, cleaned)
            if match:
                extracted[field] = re.sub(r"\s+", " ", match.group(1)).strip()
                break

    date_match = re.search(
        r"(?im)^(?:start date|joining date|date of joining)\s*[:\-]\s*([^\n]{4,40})$",
        cleaned,
    )
    if date_match and not extracted.get("start_date"):
        extracted["start_date"] = date_match.group(1).strip()

    if not extracted.get("employee_type"):
        employee_type_match = re.search(
            r"(?im)^(?:employment type|employee type|worker type)\s*[:\-]\s*(full[- ]?time|fte|contractor|intern)\b",
            cleaned,
        )
        if employee_type_match:
            raw_type = employee_type_match.group(1).strip().lower()
            normalized = {
                "full-time": "Full-Time",
                "full time": "Full-Time",
                "fte": "Full-Time",
                "contractor": "Contractor",
                "intern": "Intern",
            }.get(raw_type, employee_type_match.group(1).strip().title())
            extracted["employee_type"] = normalized

    list_sections = {
        "requested_access": [
            "License Applications",
            "Additional System Access",
        ],
        "security_groups": [
            "Security Groups",
        ],
    }

    def collect_bullets(section_names: list[str]) -> list[str]:
        section_pattern = "|".join(re.escape(name) for name in section_names)
        match = re.search(
            rf"(?is)(?:^|\n)##\s*(?:{section_pattern})\s*(.*?)(?=\n##\s+|\Z)",
            cleaned,
        )
        if not match:
            return []
        block = match.group(1)
        values = re.findall(r"[·•]\s+([^\n]+)", block)
        cleaned_values = [re.sub(r"\s+", " ", html.unescape(value)).strip() for value in values]
        return [value for value in cleaned_values if value]

    for field_name, section_names in list_sections.items():
        items = collect_bullets(section_names)
        if items:
            extracted[field_name] = items

    detected_apps = []
    lowered_text = cleaned.lower()
    for app in KNOWN_APPS:
        if app.lower() in lowered_text:
            detected_apps.append(app)

    if detected_apps:
        extracted["extracted_apps"] = detected_apps

    return extracted
