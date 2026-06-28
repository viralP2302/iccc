from __future__ import annotations

from app.config import settings
from app.database import SessionLocal
from app.services.access_review_service import AccessReviewActor, seed_demo_campaign


def main() -> None:
    if not settings.demo_mode:
        print("DEMO_MODE is not true; access review seed skipped.")
        return
    if not settings.default_operator_email:
        raise ValueError("DEFAULT_OPERATOR_EMAIL is required")

    actor = AccessReviewActor(
        email=settings.default_operator_email,
        name=" ".join(part.capitalize() for part in settings.default_operator_email.split("@", 1)[0].replace("-", ".").replace("_", ".").split(".") if part),
        role="it_admin",
    )
    db = SessionLocal()
    try:
        campaign = seed_demo_campaign(db, actor)
        print(f"Access review demo campaign ready: {campaign.id}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
