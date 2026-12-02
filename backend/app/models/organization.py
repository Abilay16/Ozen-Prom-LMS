import uuid
from datetime import datetime, timezone

from sqlalchemy import String, Boolean, DateTime, Index, Integer, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        Index("uq_organizations_asbr_company", "asbr_company_id", unique=True,
              postgresql_where=text("asbr_company_id IS NOT NULL")),
        Index("uq_organizations_login_code", func.lower(text("login_code")), unique=True,
              postgresql_where=text("login_code IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(100))
    bin: Mapped[str | None] = mapped_column(String(12))  # БИН организации
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Корпоративная установка: ПСП в справочнике ASBR и код для логинов
    # сотрудников («ngdu1» → логин ngdu1-1812).
    asbr_company_id: Mapped[int | None] = mapped_column(Integer)
    login_code: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    users: Mapped[list["User"]] = relationship("User", back_populates="organization")  # noqa
    batches: Mapped[list["TrainingBatch"]] = relationship("TrainingBatch", back_populates="organization")  # noqa
