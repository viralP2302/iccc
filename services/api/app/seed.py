from __future__ import annotations

from datetime import datetime, timedelta

from app.config import settings
from app.database import SessionLocal
from app.models import AccessRequest, AuditLog, User


def run_seed() -> None:
    if not settings.demo_mode:
        print("DEMO_MODE is not true; seed skipped.")
        return

    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            users = [
                User(
                    display_name="John Smith",
                    email="john.smith@example.com",
                    department="Sales",
                    job_title="Account Executive",
                    office_location="Dubai",
                    phone="+971-555-0101",
                ),
                User(
                    display_name="Priya Nair",
                    email="priya.nair@example.com",
                    department="Engineering",
                    job_title="Platform Engineer",
                    office_location="Bengaluru",
                    phone="+91-555-0202",
                ),
                User(
                    display_name="Marco Silva",
                    email="marco.silva@example.com",
                    department="Finance",
                    job_title="Finance Manager",
                    office_location="Lisbon",
                    phone="+351-555-0303",
                ),
            ]
            db.add_all(users)
            db.commit()

        if db.query(AccessRequest).count() == 0:
            now = datetime.utcnow()
            requests = [
                AccessRequest(
                    case_number="EASYO-141",
                    request_type="add_access",
                    status="pending",
                    priority="high",
                    employee_email="john.smith@example.com",
                    employee_name="John Smith",
                    employee_department="Sales",
                    employee_job_title="Account Executive",
                    application="Salesforce",
                    permission_level="Read",
                    business_justification="Quarter-end renewal calls require customer account visibility.",
                    requested_by_email="viral.patel@example.com",
                    requested_by_name="Viral Patel",
                    assigned_to_name="Alice Chen",
                    assigned_to_email="alice.chen@example.com",
                    sla_due_at=now + timedelta(hours=21),
                    created_at=now - timedelta(hours=2),
                    updated_at=now - timedelta(hours=2),
                ),
                AccessRequest(
                    case_number="EASYO-142",
                    request_type="add_access",
                    status="in_review",
                    priority="medium",
                    employee_email="priya.nair@example.com",
                    employee_name="Priya Nair",
                    employee_department="Engineering",
                    employee_job_title="Platform Engineer",
                    application="GitHub Enterprise",
                    permission_level="Write",
                    business_justification="Supporting identity automation sprint.",
                    requested_by_email="viral.patel@example.com",
                    requested_by_name="Viral Patel",
                    assigned_to_name="David Kim",
                    assigned_to_email="david.kim@example.com",
                    sla_due_at=now + timedelta(hours=36),
                    created_at=now - timedelta(hours=3),
                    updated_at=now - timedelta(hours=1),
                ),
                AccessRequest(
                    case_number="EASYO-143",
                    request_type="add_access",
                    status="approved",
                    priority="low",
                    employee_email="marco.silva@example.com",
                    employee_name="Marco Silva",
                    employee_department="Finance",
                    employee_job_title="Finance Manager",
                    application="NetSuite",
                    permission_level="Approver",
                    business_justification="Finance approver role for Q2 close.",
                    requested_by_email="viral.patel@example.com",
                    requested_by_name="Viral Patel",
                    assigned_to_name="Sofia Rivera",
                    assigned_to_email="sofia.rivera@example.com",
                    approved_by_email="alice.chen@example.com",
                    created_at=now - timedelta(hours=5),
                    updated_at=now - timedelta(hours=1),
                    completed_at=now - timedelta(hours=1),
                ),
                AccessRequest(
                    case_number="EASYO-144",
                    request_type="remove_access",
                    status="rejected",
                    priority="medium",
                    employee_email="aisha.khan@example.com",
                    employee_name="Aisha Khan",
                    employee_department="People Ops",
                    employee_job_title="HR Partner",
                    application="Workday",
                    permission_level="HR Partner",
                    business_justification="Role change - no longer needs HR partner access.",
                    requested_by_email="viral.patel@example.com",
                    requested_by_name="Viral Patel",
                    assigned_to_name="Alice Chen",
                    assigned_to_email="alice.chen@example.com",
                    rejection_reason="Needs manager sign-off before removal can be processed.",
                    created_at=now - timedelta(hours=6),
                    updated_at=now - timedelta(hours=4),
                    completed_at=now - timedelta(hours=4),
                ),
                AccessRequest(
                    case_number="EASYO-145",
                    request_type="add_access",
                    status="pending",
                    priority="high",
                    employee_email="sophie.laurent@example.com",
                    employee_name="Sophie Laurent",
                    employee_department="Marketing",
                    employee_job_title="Designer",
                    application="Adobe Creative Cloud",
                    permission_level="Standard",
                    business_justification="Campaign design for Q3 launch.",
                    requested_by_email="viral.patel@example.com",
                    requested_by_name="Viral Patel",
                    assigned_to_name="Mia Wong",
                    assigned_to_email="mia.wong@example.com",
                    sla_due_at=now + timedelta(hours=8),
                    created_at=now - timedelta(hours=16),
                    updated_at=now - timedelta(hours=16),
                    sla_breached=True,
                ),
            ]
            db.add_all(requests)
            db.commit()

        if db.query(AuditLog).count() == 0:
            now = datetime.utcnow()
            logs = [
                AuditLog(
                    actor_email="viral.patel@example.com",
                    actor_name="Viral Patel",
                    action="request_created",
                    resource="EASYO-141",
                    details="Add access: Salesforce Read for John Smith",
                    ip_address="192.168.1.101",
                    timestamp=now - timedelta(hours=2),
                ),
                AuditLog(
                    actor_email="alice.chen@example.com",
                    actor_name="Alice Chen",
                    action="approved",
                    resource="EASYO-143",
                    details="NetSuite Approver access granted",
                    ip_address="192.168.1.45",
                    timestamp=now - timedelta(hours=1),
                ),
                AuditLog(
                    actor_email="viral.patel@example.com",
                    actor_name="Viral Patel",
                    action="request_created",
                    resource="EASYO-142",
                    details="Add access: GitHub Write for Priya Nair",
                    ip_address="192.168.1.101",
                    timestamp=now - timedelta(hours=3),
                ),
                AuditLog(
                    actor_email="alice.chen@example.com",
                    actor_name="Alice Chen",
                    action="rejected",
                    resource="EASYO-144",
                    details="Workday HR Partner removal rejected - needs manager sign-off",
                    ip_address="192.168.1.45",
                    timestamp=now - timedelta(hours=4),
                ),
                AuditLog(
                    actor_email="viral.patel@example.com",
                    actor_name="Viral Patel",
                    action="login",
                    resource="IAM Dashboard",
                    details="Admin login",
                    ip_address="192.168.1.101",
                    timestamp=now - timedelta(hours=5),
                ),
            ]
            db.add_all(logs)
            db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
    print("Seed complete.")

