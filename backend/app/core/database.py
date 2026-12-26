import uuid
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    echo=settings.db_echo,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    future=True,
)


def set_tenant_context(db: Session, organization_id: uuid.UUID | None) -> None:
    """Set transaction-scoped PostgreSQL RLS tenant context.

    Uses `set_config(..., is_local => true)` so the setting automatically resets
    at the end of the current transaction and cannot leak across pooled connections.
    """
    value = str(organization_id) if organization_id else ""
    db.execute(text("SELECT set_config('app.current_org_id', :org_id, true)"), {"org_id": value})


def clear_tenant_context(db: Session) -> None:
    db.execute(text("SELECT set_config('app.current_org_id', '', true)"))


@event.listens_for(Session, "after_transaction_end")
def _reset_session_info(session: Session, transaction: object) -> None:
    if not session.in_transaction():
        session.info.pop("organization_id", None)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
