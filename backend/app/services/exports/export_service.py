from uuid import UUID
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.assignment import UserCourseAssignment
from app.models.attempt import AttemptStatus
from app.models.user import User


HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")


def _style_header(ws, headers: list[str]):
    ws.append(headers)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 50)


class ExportService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def export_logins_passwords(self, batch_id: UUID, organization_id: UUID | None = None) -> Workbook:
        wb = Workbook()
        ws = wb.active
        ws.title = "Доступы"
        _style_header(ws, ["№", "ФИО", "Таб. №", "Логин", "Пароль", "Организация", "Отдел", "Должность",
                           "Курсы в потоке"])

        # Состав потока — по назначениям: и загруженные из Excel, и добавленные
        # вручную, и пришедшие повторно (раньше брались только строки
        # Excel-импорта — без ручных и с пустым паролем у повторных).
        result = await self.db.execute(
            select(UserCourseAssignment)
            .options(
                selectinload(UserCourseAssignment.user).selectinload(User.organization),
                selectinload(UserCourseAssignment.course),
                selectinload(UserCourseAssignment.discipline),
            )
            .where(UserCourseAssignment.batch_id == batch_id)
        )
        people: dict = {}
        for a in result.scalars().all():
            if a.user is None or (organization_id and a.user.organization_id != organization_id):
                continue
            entry = people.setdefault(a.user.id, {"user": a.user, "courses": []})
            if a.course:
                entry["courses"].append(f"{a.discipline.name}: {a.course.name}" if a.discipline else a.course.name)

        def sort_key(e):
            u = e["user"]
            return ((u.organization.name if u.organization else "").lower(), u.full_name.lower())

        for i, e in enumerate(sorted(people.values(), key=sort_key), 1):
            u = e["user"]
            ws.append([
                i,
                u.full_name,
                u.personnel_number or "",
                u.login,
                u.plain_password or "прежний",
                u.organization.name if u.organization else "",
                u.department or "",
                u.position_raw or "",
                ", ".join(sorted(e["courses"])),
            ])

        return wb

    async def export_all_results(self) -> Workbook:
        return await self._build_results_workbook(batch_id=None)

    async def export_batch_results(self, batch_id: UUID) -> Workbook:
        return await self._build_results_workbook(batch_id=batch_id)

    async def _build_results_workbook(self, batch_id: UUID | None) -> Workbook:
        wb = Workbook()
        ws = wb.active
        ws.title = "Результаты"
        _style_header(ws, [
            "№", "ФИО", "Логин", "Организация", "Должность",
            "Дисциплина", "Курс", "Статус",
            "Лучший результат (%)", "Сдал?", "Дата завершения"
        ])

        STATUS_RU = {
            "assigned": "Назначен",
            "in_progress": "В процессе",
            "passed": "Сдан",
            "failed": "Не сдан",
        }

        q = (
            select(UserCourseAssignment)
            .options(
                selectinload(UserCourseAssignment.user).selectinload(User.organization),
                selectinload(UserCourseAssignment.course),
                selectinload(UserCourseAssignment.discipline),
                selectinload(UserCourseAssignment.attempts),
            )
            .order_by(UserCourseAssignment.assigned_at)
        )
        if batch_id:
            q = q.where(UserCourseAssignment.batch_id == batch_id)

        result = await self.db.execute(q)
        assignments = result.scalars().all()

        for i, a in enumerate(assignments, 1):
            u = a.user
            best_attempt = None
            if a.attempts:
                completed = [x for x in a.attempts if x.status == AttemptStatus.completed]
                if completed:
                    best_attempt = max(completed, key=lambda x: x.score_percent or 0)

            status_str = a.status.value if hasattr(a.status, "value") else str(a.status)
            ws.append([
                i,
                u.full_name if u else "",
                u.login if u else "",
                u.organization.name if (u and u.organization) else "",
                u.position_raw if u else "",
                a.discipline.name if a.discipline else "",
                a.course.name if a.course else "",
                STATUS_RU.get(status_str, status_str),
                best_attempt.score_percent if best_attempt else "",
                "Да" if (best_attempt and best_attempt.passed) else ("Нет" if best_attempt else ""),
                a.completed_at.strftime("%d.%m.%Y") if a.completed_at else "",
            ])

        return wb
