from __future__ import annotations

from uuid import UUID as UUIDType

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app import crud
from app.config import settings
from app.database import get_db
from app.models import AccessRequest, WorkflowDraft
from app.services.case_workflow import (
    submit_access_request_draft,
    submit_workflow_case,
    workflow_review_summary,
)
from app.services.workflow_support import (
    extract_document_text_with_provider,
    extract_workflow_fields,
    get_licence_info,
)
from app.schemas import (
    AccessTemplateInsightResponse,
    CaseResponse,
    LicenceInfoResponse,
    WorkflowDraftCreateRequest,
    WorkflowDraftResponse,
    WorkflowDraftSubmitResponse,
    WorkflowDraftUpdateRequest,
    WorkflowDocumentExtractionResponse,
    WorkflowOptionSetResponse,
    WorkflowReviewSummaryRequest,
    WorkflowReviewSummaryResponse,
    WorkflowType,
)


router = APIRouter(prefix="/api", tags=["workflows"])

ONBOARDING_EMPLOYEE_TYPES = ["Full-Time", "Contractor", "Intern"]
OFFBOARDING_REASONS = ["Resignation", "Termination", "Contract End", "Role Change", "Other"]


def _workflow_draft_response(db: Session, draft: WorkflowDraft) -> WorkflowDraftResponse:
    conversation_public_id = None
    if draft.conversation_id is not None:
        conversation = crud.get_conversation(db, draft.conversation_id)
        conversation_public_id = conversation.public_id if conversation is not None else None
    return WorkflowDraftResponse(
        id=str(draft.id),
        workflow_type=draft.workflow_type,
        status=draft.status,
        current_step=draft.current_step,
        user_email=draft.user_email,
        conversation_id=conversation_public_id,
        openclaw_session_id=draft.openclaw_session_id,
        payload_json=draft.payload_json or {},
        uploaded_document_name=draft.uploaded_document_name,
        uploaded_document_text=draft.uploaded_document_text,
        extracted_fields_json=draft.extracted_fields_json,
        submitted_case_number=draft.submitted_case_number,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


def _case_draft_response(db: Session, case: AccessRequest) -> WorkflowDraftResponse:
    conversation_public_id = None
    if case.conversation_id is not None:
        conversation = crud.get_conversation(db, case.conversation_id)
        conversation_public_id = conversation.public_id if conversation is not None else None

    payload = dict(case.draft_payload or {})
    draft_status = case.status if case.status in {"draft", "submitted", "abandoned"} else "submitted"
    return WorkflowDraftResponse(
        id=case.case_number,
        workflow_type=WorkflowType(case.workflow_type or WorkflowType.onboarding.value),
        status=draft_status,
        current_step=case.current_step or 1,
        user_email=case.requested_by_email,
        conversation_id=conversation_public_id,
        openclaw_session_id=case.openclaw_session_id,
        payload_json=payload,
        uploaded_document_name=payload.get("_uploaded_document_name"),
        uploaded_document_text=payload.get("_uploaded_document_text"),
        extracted_fields_json=payload.get("_extracted_fields_json"),
        submitted_case_number=case.case_number if draft_status == "submitted" else None,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


def _get_workflow_draft_or_404(db: Session, draft_id: str) -> WorkflowDraft:
    try:
        parsed = UUIDType(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Workflow draft not found") from exc
    draft = crud.get_workflow_draft(db, parsed)
    if draft is None:
        raise HTTPException(status_code=404, detail="Workflow draft not found")
    return draft


def _get_case_draft(db: Session, draft_ref: str) -> AccessRequest | None:
    case = crud.get_access_request(db, draft_ref)
    if case is not None and case.status == "draft" and case.workflow_type in {WorkflowType.onboarding.value, WorkflowType.offboarding.value}:
        return case
    return None


def _coerce_case_draft_payload(
    workflow_type: str,
    user_email: str,
    payload_json: dict | None,
) -> tuple[str, str]:
    payload = payload_json or {}
    employee_name = (
        payload.get("full_name")
        or payload.get("employee_name")
        or payload.get("personal_email")
        or payload.get("employee_email")
        or user_email.split("@")[0].replace(".", " ").title()
    )
    employee_email = (
        payload.get("employee_email")
        or payload.get("personal_email")
        or payload.get("work_email")
        or user_email
    )
    return str(employee_name), str(employee_email)


def _legacy_workflow_response_from_case(
    db: Session,
    draft_case: AccessRequest,
) -> WorkflowDraftResponse:
    return _case_draft_response(db, draft_case)


def _resolve_workflow_draft_resource(
    db: Session,
    draft_id: str,
) -> tuple[str, AccessRequest | WorkflowDraft]:
    case_draft = _get_case_draft(db, draft_id)
    if case_draft is not None:
        return "case", case_draft

    try:
        legacy = _get_workflow_draft_or_404(db, draft_id)
    except HTTPException:
        raise HTTPException(status_code=404, detail="Workflow draft not found")
    return "legacy", legacy


@router.get("/workflows/options", response_model=WorkflowOptionSetResponse)
def workflow_options(db: Session = Depends(get_db)):
    return WorkflowOptionSetResponse(
        departments=crud.workflow_departments(db),
        office_locations=crud.workflow_office_locations(db),
        employee_types=ONBOARDING_EMPLOYEE_TYPES,
        offboarding_reasons=OFFBOARDING_REASONS,
        onboarding_employee_types=ONBOARDING_EMPLOYEE_TYPES,
    )


@router.get("/workflows/licence-info", response_model=LicenceInfoResponse)
def workflow_licence_info(name: str = Query(..., min_length=1)):
    info = get_licence_info(name)
    if info is None:
        raise HTTPException(status_code=404, detail="Licence tier not found")
    return LicenceInfoResponse.model_validate(info)


@router.get("/insights/access-template", response_model=AccessTemplateInsightResponse)
def access_template_insight(
    department: str = Query(..., min_length=1),
    bu: str = Query(default=""),
    role: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    template = crud.find_access_template(db, department=department, business_unit=bu, role=role)
    if template is None:
        return AccessTemplateInsightResponse(
            role=role,
            department=department,
            business_unit=bu or "Any",
            license_apps=[],
            additional_access=[],
            security_groups=[],
            notes=None,
            cost_estimate=None,
        )

    return AccessTemplateInsightResponse(
        role=role,
        department=template.department,
        business_unit=template.business_unit,
        license_apps=[str(value) for value in template.license_apps or []],
        additional_access=[str(value) for value in template.additional_access or []],
        security_groups=[str(value) for value in template.security_groups or []],
        notes=template.notes,
        cost_estimate=float(template.cost_per_user) if template.cost_per_user is not None else None,
    )


@router.post("/workflows/extract-document", response_model=WorkflowDocumentExtractionResponse)
async def workflow_extract_document(file: UploadFile = File(...)):
    filename = file.filename or "uploaded-document"
    try:
        content = await file.read()
        extracted_text, parser_warnings, _ = await extract_document_text_with_provider(filename, content)
        extracted_fields = extract_workflow_fields(extracted_text)
        detected_apps = [str(value) for value in extracted_fields.get("extracted_apps") or [] if str(value).strip()]
        return WorkflowDocumentExtractionResponse(
            success=True,
            filename=filename,
            extracted_text=extracted_text,
            extracted_fields=extracted_fields,
            detected_apps=detected_apps,
            warnings=parser_warnings or ([] if extracted_text else ["The document was parsed, but no text could be extracted."]),
        )
    except ValueError as exc:
        return WorkflowDocumentExtractionResponse(
            success=False,
            filename=filename,
            extracted_text=None,
            extracted_fields={},
            detected_apps=[],
            warnings=[],
            error=str(exc),
        )
    except Exception as exc:  # pragma: no cover - parser safety
        return WorkflowDocumentExtractionResponse(
            success=False,
            filename=filename,
            extracted_text=None,
            extracted_fields={},
            detected_apps=[],
            warnings=[],
            error=f"Unable to extract this document right now: {exc}",
        )


@router.post("/workflows/review-summary", response_model=WorkflowReviewSummaryResponse)
def workflow_review_summary_endpoint(body: WorkflowReviewSummaryRequest):
    return workflow_review_summary(body.workflow_type.value, body.payload_json)


@router.post("/workflows/drafts", response_model=WorkflowDraftResponse)
def create_workflow_draft(body: WorkflowDraftCreateRequest, db: Session = Depends(get_db)):
    # Temporary until Entra SSO session is enforced.
    user_email = body.user_email or settings.default_operator_email
    if not user_email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    payload_json = dict(body.payload_json or {})
    if body.uploaded_document_name:
        payload_json["_uploaded_document_name"] = body.uploaded_document_name
    if body.uploaded_document_text:
        payload_json["_uploaded_document_text"] = body.uploaded_document_text
    if body.extracted_fields_json is not None:
        payload_json["_extracted_fields_json"] = body.extracted_fields_json

    employee_name, employee_email = _coerce_case_draft_payload(
        body.workflow_type.value,
        user_email,
        payload_json,
    )
    case = crud.create_access_request(
        db,
        {
            "request_type": "add_access" if body.workflow_type == WorkflowType.onboarding else "remove_access",
            "status": "draft",
            "workflow_type": body.workflow_type.value,
            "current_step": body.current_step,
            "requested_by_email": user_email,
            "requested_by_name": user_email,
            "employee_name": employee_name,
            "employee_email": employee_email,
            "employee_department": payload_json.get("department"),
            "employee_job_title": payload_json.get("job_title"),
            "conversation_id": body.conversation_id,
            "openclaw_session_id": body.openclaw_session_id,
            "draft_payload": payload_json,
            "priority": "critical" if body.workflow_type == WorkflowType.offboarding else "medium",
        },
    )
    return _legacy_workflow_response_from_case(db, case)


@router.get("/workflows/drafts", response_model=list[WorkflowDraftResponse])
def list_workflow_drafts(
    workflow_type: WorkflowType | None = None,
    user_email: str | None = None,
    db: Session = Depends(get_db),
):
    draft_cases = crud.get_access_requests(
        db,
        workflow_type=workflow_type.value if workflow_type else None,
        requester=user_email,
        status="draft",
        limit=100,
    )
    return [_legacy_workflow_response_from_case(db, draft_case) for draft_case in draft_cases]


@router.get("/workflows/drafts/{draft_id}", response_model=WorkflowDraftResponse)
def get_workflow_draft(draft_id: str, db: Session = Depends(get_db)):
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)
    if resource_type == "case":
        return _legacy_workflow_response_from_case(db, resource)
    return _workflow_draft_response(db, resource)


@router.patch("/workflows/drafts/{draft_id}", response_model=WorkflowDraftResponse)
def update_workflow_draft(
    draft_id: str,
    body: WorkflowDraftUpdateRequest,
    db: Session = Depends(get_db),
):
    update_payload = body.model_dump(exclude_unset=True)
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)

    if resource_type == "case":
        next_payload = dict(resource.draft_payload or {})
        if "payload_json" in update_payload and update_payload["payload_json"] is not None:
            next_payload = dict(update_payload["payload_json"])
        if "uploaded_document_name" in update_payload:
            next_payload["_uploaded_document_name"] = update_payload["uploaded_document_name"]
        if "uploaded_document_text" in update_payload:
            next_payload["_uploaded_document_text"] = update_payload["uploaded_document_text"]
        if "extracted_fields_json" in update_payload:
            next_payload["_extracted_fields_json"] = update_payload["extracted_fields_json"]

        case_update: dict[str, object] = {
            "draft_payload": next_payload,
        }
        if "current_step" in update_payload and update_payload["current_step"] is not None:
            case_update["current_step"] = update_payload["current_step"]
        if "conversation_id" in update_payload:
            case_update["conversation_id"] = update_payload["conversation_id"]
        if "openclaw_session_id" in update_payload:
            case_update["openclaw_session_id"] = update_payload["openclaw_session_id"]
        if "status" in update_payload and update_payload["status"] is not None:
            case_update["status"] = update_payload["status"].value

        employee_name, employee_email = _coerce_case_draft_payload(
            resource.workflow_type or WorkflowType.onboarding.value,
            resource.requested_by_email,
            next_payload,
        )
        case_update["employee_name"] = employee_name
        case_update["employee_email"] = employee_email
        case_update["employee_department"] = next_payload.get("department")
        case_update["employee_job_title"] = next_payload.get("job_title")

        updated_case = crud.update_access_request(db, resource, case_update)
        return _legacy_workflow_response_from_case(db, updated_case)

    if "status" in update_payload and update_payload["status"] is not None:
        update_payload["status"] = update_payload["status"].value
    draft = crud.update_workflow_draft(db, resource, update_payload)
    return _workflow_draft_response(db, draft)


@router.post("/workflows/drafts/{draft_id}/submit", response_model=WorkflowDraftSubmitResponse)
def submit_workflow_draft(draft_id: str, db: Session = Depends(get_db)):
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)
    if resource_type == "case":
        draft_case = resource
        if draft_case.status != "draft":
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error="Only draft workflow cases can be submitted.",
            )

        try:
            case, notification_status, notification_message = submit_access_request_draft(db, draft_case)
            return WorkflowDraftSubmitResponse(
                success=True,
                draft=_legacy_workflow_response_from_case(db, case),
                case=CaseResponse.model_validate(case),
                notification_status=notification_status,
                notification_message=notification_message,
                error=None,
            )
        except ValueError as exc:
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error=str(exc),
            )
        except Exception as exc:  # pragma: no cover - workflow submit safety
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error=f"Unable to submit this workflow right now: {exc}",
            )

    draft = resource
    if draft.status == "submitted" and draft.submitted_case_number:
        existing_case = crud.get_access_request(db, draft.submitted_case_number)
        return WorkflowDraftSubmitResponse(
            success=True,
            draft=_workflow_draft_response(db, draft),
            case=CaseResponse.model_validate(existing_case) if existing_case is not None else None,
            notification_status=None,
            notification_message=None,
            error=None,
        )

    try:
        case, notification_status, notification_message = submit_workflow_case(db, draft)
        return WorkflowDraftSubmitResponse(
            success=True,
            draft=_workflow_draft_response(db, draft),
            case=CaseResponse.model_validate(case),
            notification_status=notification_status,
            notification_message=notification_message,
            error=None,
        )
    except ValueError as exc:
        return WorkflowDraftSubmitResponse(
            success=False,
            draft=_workflow_draft_response(db, draft),
            case=None,
            notification_status=None,
            notification_message=None,
            error=str(exc),
        )
    except Exception as exc:  # pragma: no cover - workflow submit safety
        return WorkflowDraftSubmitResponse(
            success=False,
            draft=_workflow_draft_response(db, draft),
            case=None,
            notification_status=None,
            notification_message=None,
            error=f"Unable to submit this workflow right now: {exc}",
        )
