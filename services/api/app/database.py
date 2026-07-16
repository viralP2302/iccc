from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


# Pool sized for concurrent load: a long-running topology sync holds one
# connection for minutes (dozens of paced Azure calls) while the UI polls
# several query-heavy endpoints every ~5s. The SQLAlchemy defaults (pool_size=5,
# max_overflow=10) exhaust under that pattern and requests 500 at pool.connect.
# 20 + 40 overflow = up to 60 connections, well under Postgres' default max of
# 100. pool_recycle avoids stale server-side connections; pool_pre_ping verifies
# a connection is alive before handing it out.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=20,
    max_overflow=40,
    pool_timeout=30,
    pool_recycle=1800,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def verify_database_connection() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
