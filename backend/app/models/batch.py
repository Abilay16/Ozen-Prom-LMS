import uuid
from datetime import datetime, timezone
from enum import Enum

from datetime import date

from sqlalchemy import String, DateTime, Date, Integer, ForeignKey, Text, Enum as SAEnum, JSON, Sequence
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class BatchStatus(str, Enum):
    draft = "draft"
    processing = "processing"
    completed = "completed"
    archived = "archived"


class TrainingBatch(Base):
    __tablename__ = "training_batches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Сквозной номер потока — то, по чему поток однозначно находится
    # (названия повторяются). Показывается как «П-0042».
    number: Mapped[int] = mapped_column(
        Integer, Sequence("training_batch_number_seq"), unique=True, nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date)
    exam_date: Mapped[date | None] = mapped_column(Date)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[BatchStatus] = mapped_column(
        SAEnum(BatchStatus), default=BatchStatus.draft
    )
    excel_file_path: Mapped[str | None] = mapped_column(String(512))
    notes: Mapped[str | None] = mapped_column(Text)
    # Категория слушателей: 'itr' | 'workers' | NULL. Задаёт, курсы какой
    # категории назначаются, и подставляется в протокол.
    staff_category: Mapped[str | None] = mapped_column(String(16))
    # List of discipline UUID strings selected for this batch
    discipline_ids: Mapped[list | None] = mapped_column(JSON, default=list)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def code(self) -> str:
        return f"П-{self.number:04d}" if self.number else ""

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="batches")  # noqa
    import_rows: Mapped[list["ImportRow"]] = relationship("ImportRow", back_populates="batch", passive_deletes=True)  # noqa
    assignments: Mapped[list["UserCourseAssignment"]] = relationship("UserCourseAssignment", back_populates="batch", passive_deletes=True)  # noqa
