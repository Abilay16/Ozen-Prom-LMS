"""
Import row processor v2.

Flow:
  batch.discipline_ids (selected by admin)  find courses per discipline
  Excel: ФИО, Должность, Организация  (no disciplines column needed)
  For each row:
    1. Get or create Organization by name
    2. Duplicate check (normalized_full_name + org_id)
    3. Create user (login/password)
    4. For each discipline  find course by target_positions match
    5. Create UserCourseAssignment
    6. Log ImportRow
Returns summary + credentials list.
"""
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.batch import TrainingBatch
from app.models.import_row import ImportRow, ImportRowStatus
from app.models.assignment import UserCourseAssignment, AssignmentStatus
from app.models.discipline import Discipline
from app.services.imports.parser import ImportParserService
from app.services.users.factory import UserFactoryService
from app.services.users.matching import find_existing_user, get_or_create_org, clean_personnel_number
from app.core.config import settings
from app.services.positions.normalizer import normalize_position, find_course_for_position


class ImportRowProcessor:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _find_course_for_position(self, discipline_id: UUID, norm_position: str):
        return await find_course_for_position(self.db, discipline_id, norm_position,
                                              getattr(self, "staff_category", None))

    async def process_batch(self, batch: TrainingBatch) -> dict:
        self.staff_category = batch.staff_category
        parser = ImportParserService()
        preview = parser.parse_preview(batch.excel_file_path)
        if "parse_error" in preview:
            return {"error": preview["parse_error"]}

        user_factory = UserFactoryService(self.db)

        batch_disciplines: list[Discipline] = []
        for did_str in (batch.discipline_ids or []):
            r = await self.db.execute(select(Discipline).where(Discipline.id == did_str))
            d = r.scalar_one_or_none()
            if d:
                batch_disciplines.append(d)

        credentials: list[dict] = []
        problems: list[dict] = []  # что методисту нужно доделать руками
        created_count = duplicate_count = error_count = manual_count = 0

        for row in preview["rows"]:
            if row["status"] == "error":
                self.db.add(ImportRow(
                    batch_id=batch.id, row_number=row["row_number"],
                    raw_data=row["raw"], status=ImportRowStatus.error,
                    error_message="; ".join(row["warnings"]),
                ))
                problems.append({"row": row["row_number"], "full_name": row.get("full_name") or "",
                                 "reason": "; ".join(row["warnings"])})
                error_count += 1
                continue

            full_name = row["full_name"]
            position_raw = row["position"]
            org_name = row.get("organization", "").strip()
            pn = clean_personnel_number(row.get("personnel_number"))
            norm_name = UserFactoryService.normalize_full_name(full_name)
            norm_position = normalize_position(position_raw)

            # Организация строки, а если её нет — организация самого потока.
            org = await get_or_create_org(self.db, org_name, allow_create=settings.ORG_AUTO_CREATE)
            org_id = org.id if org else batch.organization_id

            # Корпоративная установка: ПСП только из справочника. Незнакомое
            # или пустое ПСП — строка на проверку, аккаунт не создаём (иначе
            # опечатка в названии плодит «новые организации» и двойников).
            if not settings.ORG_AUTO_CREATE and not org_id:
                reason = (f"ПСП «{org_name}» нет в справочнике организаций" if org_name
                          else "Не указано ПСП")
                self.db.add(ImportRow(
                    batch_id=batch.id, row_number=row["row_number"], raw_data=row["raw"],
                    status=ImportRowStatus.manual_review,
                    error_message=f"{reason} — добавьте сотрудника вручную или исправьте файл",
                ))
                problems.append({"row": row["row_number"], "full_name": full_name,
                                 "reason": f"{reason} — сотрудник не добавлен"})
                manual_count += 1
                continue

            existing = await find_existing_user(self.db, norm_name, org_id, pn)

            if existing:
                note = "Уже есть в системе — прежний логин"
                if existing.normalized_full_name != norm_name:
                    note += f"; в файле ФИО «{full_name}», в системе «{existing.full_name}» (совпал табельный №)"
                self.db.add(ImportRow(
                    batch_id=batch.id, row_number=row["row_number"],
                    raw_data=row["raw"], status=ImportRowStatus.duplicate,
                    error_message=note, user_id=existing.id,
                ))
                duplicate_count += 1
                # Повторное обучение: человеку нужен его логин — показываем
                # в общем списке (пароль прежний, если его не меняли).
                credentials.append({
                    "num": len(credentials) + 1,
                    "full_name": existing.full_name,
                    "organization": org_name or "",
                    "position": existing.position_raw or position_raw,
                    "login": existing.login,
                    "password": existing.plain_password or "прежний",
                    "courses": "",
                    "existing": True,
                })
                for disc in batch_disciplines:
                    course = await self._find_course_for_position(disc.id, norm_position)
                    if course:
                        already = (await self.db.execute(
                            select(UserCourseAssignment).where(
                                UserCourseAssignment.user_id == existing.id,
                                UserCourseAssignment.course_id == course.id,
                                UserCourseAssignment.batch_id == batch.id,
                            ).limit(1)
                        )).scalar_one_or_none()
                        if not already:
                            self.db.add(UserCourseAssignment(
                                user_id=existing.id, course_id=course.id,
                                discipline_id=disc.id, batch_id=batch.id,
                                status=AssignmentStatus.assigned,
                            ))
                continue

            user, plain_password = await user_factory.create_user(
                full_name=full_name, organization_id=org_id,
                position_raw=position_raw, batch_id=batch.id,
                personnel_number=pn,
            )
            user.plain_password = plain_password

            assigned_courses = []
            no_course_discs = []
            for disc in batch_disciplines:
                course = await self._find_course_for_position(disc.id, norm_position)
                if course:
                    self.db.add(UserCourseAssignment(
                        user_id=user.id, course_id=course.id,
                        discipline_id=disc.id, batch_id=batch.id,
                        status=AssignmentStatus.assigned,
                    ))
                    assigned_courses.append(f"{disc.name}: {course.name}")
                else:
                    no_course_discs.append(disc.name)

            credentials.append({
                "num": len(credentials) + 1,
                "full_name": full_name,
                "organization": org_name or "",
                "position": position_raw,
                "login": user.login,
                "password": plain_password,
                "courses": ", ".join(assigned_courses) or "",
            })

            row_status = ImportRowStatus.ok if assigned_courses else ImportRowStatus.manual_review
            if not assigned_courses:
                manual_count += 1
                problems.append({"row": row["row_number"], "full_name": full_name,
                                 "reason": f"Нет курса для должности «{position_raw or '—'}»"})
            else:
                created_count += 1

            self.db.add(ImportRow(
                batch_id=batch.id, row_number=row["row_number"],
                raw_data=row["raw"],
                normalized_data={"full_name": full_name, "position": position_raw,
                                 "organization": org_name, "assigned": assigned_courses,
                                 "no_course": no_course_discs, "password": plain_password},
                status=row_status,
                error_message=f"Нет курса: {', '.join(no_course_discs)}" if no_course_discs else None,
                user_id=user.id,
            ))

        await self.db.flush()
        return {
            "summary": {
                "created": created_count, "duplicates": duplicate_count,
                "errors": error_count, "manual_review": manual_count,
                "total": len(preview["rows"]),
            },
            "credentials": credentials,
            "problems": problems,
            "disciplines_used": [d.name for d in batch_disciplines],
        }

