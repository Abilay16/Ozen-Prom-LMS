from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://ozen_user:password@localhost:5432/ozen_lms"

    # JWT
    SECRET_KEY: str = "change_me_very_secret_key_at_least_32_chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # CORS — comma-separated string in .env
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:80"

    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    # Storage
    STORAGE_BACKEND: str = "local"
    STORAGE_LOCAL_PATH: str = "/app/storage"
    MAX_UPLOAD_SIZE_MB: int = 50
    # Course materials (video/PDF/presentations) allow bigger files — keep in
    # sync with `client_max_body_size` in docker/nginx/nginx.prod.conf.
    MAX_MATERIAL_SIZE_MB: int = 500

    # App
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # ─── Брендинг установки ──────────────────────────────────────────────
    # По умолчанию — ozenlms.kz (учебный центр «Озен-Пром»). Корпоративная
    # установка переопределяет их в своём .env. Отдаются фронту через
    # GET /api/v1/public/config, поэтому сюда — только то, что не секретно.
    ORG_SHORT_NAME: str = "Озен-Пром"
    # Знак в шапке кабинетов и на странице входа.
    ORG_BRAND: str = "Özen-Prom"
    ORG_NAME: str = 'ТОО "Озен-Пром"'
    # Полные наименования для шапки сертификата (на двух языках);
    # «|» — перенос строки.
    ORG_FULL_NAME_KZ: str = "“Озен-Пром”|жауапкершілігі шектеулі|серіктестігі"
    ORG_FULL_NAME_RU: str = "Товарищество с ограниченной|ответственностью|“Озен-Пром”"
    # «Наименование учебной организации/центра» в удостоверении ПромБез.
    ORG_TRAINING_CENTER: str = "Озен-Пром ЛМС"
    ORG_TAGLINE: str ="Учебный центр по охране труда и промышленной безопасности"
    ORG_CITY: str = "Жанаозен"
    # Кто подписывает сертификат (печатается под линией подписи).
    CERT_SIGNER_TITLE: str = "Оқу орнының басшысы/Руководитель учебного центра"
    CERT_SIGNER_NAME: str = "Аяпбергенов А.А"
    # Адрес, который печатается под QR и в подвале удостоверений.
    PUBLIC_BASE_URL: str = "https://ozenlms.kz"
    # Логотип (необязательно): путь от корня сайта, напр. /public/branding/logo.png
    ORG_LOGO_URL: str = ""
    # Публичный сайт учебного центра (главная, «О нас»). В корпоративной
    # установке не нужен — с главной сразу на вход.
    PUBLIC_SITE_ENABLED: bool = True
    # Импорт: незнакомую организацию из Excel создавать автоматически (ozenlms —
    # клиентов много и они новые) или отправлять строку на проверку
    # (корпоративная установка — фиксированный справочник ПСП).
    ORG_AUTO_CREATE: bool = True
    # Пробный тест в кабинете: без записи результатов и трат попыток.
    PRACTICE_TESTS_ENABLED: bool = False

    # ─── Бланки протоколов ───────────────────────────────────────────────
    # 'ru' — русские бланки ozenlms. 'kz_corp' — казахские бланки
    # корпоративного учебного центра (формы Ф-165-…, с логотипом в шапке).
    PROTOCOL_STYLE: str = "ru"
    # Для казахских бланков:
    ORG_NAME_KZ: str = ""             # «Өзенмұнайгаз» АҚ
    ORG_SHORT_NAME_KZ: str = ""       # АҚ "ӨМГ" — колонка «Ұйым атауы»
    ORG_TRAINING_CENTER_KZ: str = ""  # Корпоративтік оқу орталығы
    ORG_CITY_KZ: str = ""             # Жаңаөзен қ.
    # Широкий логотип для шапки документов (ORG_LOGO_URL — квадратный знак).
    ORG_DOC_LOGO_URL: str = ""

    # ─── Сотрудники из ASBR (корпоративная установка) ─────────────────────
    # Пусто — интеграция выключена (ozenlms). Ключ только в .env сервера.
    ASBR_API_URL: str = ""            # https://asbr.omg.kmg.kz/api/v1/mobile
    ASBR_API_KEY: str = ""
    # Какие организации ASBR загружать: «id=код=название», через запятую.
    # Код — начало логина сотрудника (ngdu1-1812). Название и код потом
    # можно поменять на странице «Сотрудники ӨМГ», здесь — только для первого
    # создания организации. Подрядчики, ТОО и КУЦ сюда не входят.
    ASBR_COMPANIES: str = (
        "2=omg=АО «ОзенМунайГаз»,8=ngdu1=НГДУ-1,17=ngdu2=НГДУ-2,18=ngdu3=НГДУ-3,19=ngdu4=НГДУ-4,"
        "12=uat=УАТ,31=ubr=УБР,3=uos1=УОС-1,7=uos2=УОС-2,13=uos3=УОС-3,16=uos5=УОС-5,"
        "20=upnipo=УПНиПО,32=uptoiko=УПТОиКО,11=urnoitk=УРНОиТК,14=utt=УТТ,24=uhie=УХиЭ,21=uen=УЭН"
    )
    # Ежедневная синхронизация: час по местному времени (UTC+5).
    ASBR_SYNC_HOUR: int = 3

    @property
    def asbr_enabled(self) -> bool:
        return bool(self.ASBR_API_URL and self.ASBR_API_KEY)

    def asbr_companies(self) -> dict[int, tuple[str, str]]:
        out = {}
        for part in self.ASBR_COMPANIES.split(","):
            bits = [b.strip() for b in part.split("=", 2)]
            if len(bits) == 3 and bits[0].isdigit():
                out[int(bits[0])] = (bits[1].lower(), bits[2])
        return out

    def public_config(self) -> dict:
        return {
            "org_short_name": self.ORG_SHORT_NAME,
            "org_brand": self.ORG_BRAND,
            "org_name": self.ORG_NAME,
            "org_full_name_kz": self.ORG_FULL_NAME_KZ,
            "org_full_name_ru": self.ORG_FULL_NAME_RU,
            "org_training_center": self.ORG_TRAINING_CENTER,
            "org_tagline": self.ORG_TAGLINE,
            "org_city": self.ORG_CITY,
            "cert_signer_title": self.CERT_SIGNER_TITLE,
            "cert_signer_name": self.CERT_SIGNER_NAME,
            "public_base_url": self.PUBLIC_BASE_URL.rstrip("/"),
            "org_logo_url": self.ORG_LOGO_URL,
            "public_site_enabled": self.PUBLIC_SITE_ENABLED,
            "practice_tests_enabled": self.PRACTICE_TESTS_ENABLED,
            "org_auto_create": self.ORG_AUTO_CREATE,
            "protocol_style": self.PROTOCOL_STYLE,
            "org_name_kz": self.ORG_NAME_KZ,
            "org_short_name_kz": self.ORG_SHORT_NAME_KZ,
            "org_training_center_kz": self.ORG_TRAINING_CENTER_KZ,
            "org_city_kz": self.ORG_CITY_KZ,
            "org_doc_logo_url": self.ORG_DOC_LOGO_URL,
            "asbr_enabled": self.asbr_enabled,
        }


settings = Settings()

_DEFAULT_SECRET_KEY = "change_me_very_secret_key_at_least_32_chars"
if settings.ENVIRONMENT == "production" and settings.SECRET_KEY == _DEFAULT_SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is still the default placeholder value while ENVIRONMENT=production. "
        "Set a real, secret SECRET_KEY in your .env before starting the app — "
        "otherwise anyone can forge admin JWT tokens."
    )
