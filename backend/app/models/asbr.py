"""Справочник сотрудников ӨМГ из ASBR — корпоративная установка.

ASBR (система учёта питания) — единственный источник, где кадровые изменения
(приём, перевод, увольнение) появляются сразу: их вносят диспетчеры. Мы только
читаем его API и держим здесь зеркало работающих по выбранным ПСП.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _now():
    return datetime.now(timezone.utc)


class AsbrEmployee(Base):
    __tablename__ = "asbr_employees"
    __table_args__ = (
        Index("ix_asbr_employees_name", "normalized_name"),
        Index("ix_asbr_employees_org", "organization_id", "is_active"),
    )

    # EmployeeID в ASBR. Не вечный: при переводе запись удаляют и заводят новую.
    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    employee_number: Mapped[str | None] = mapped_column(String(32))
    company_id: Mapped[int] = mapped_column(Integer, nullable=False)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"))
    position_name: Mapped[str | None] = mapped_column(String(255))
    department_name: Mapped[str | None] = mapped_column(String(255))
    # False — пропал из списка работающих (уволен, переведён, удалён).
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    gone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    organization = relationship("Organization")


class AsbrSyncRun(Base):
    __tablename__ = "asbr_sync_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)   # auto | manual
    status: Mapped[str] = mapped_column(String(16), nullable=False)    # running | ok | failed
    stats: Mapped[dict | None] = mapped_column(JSONB)
    report: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
