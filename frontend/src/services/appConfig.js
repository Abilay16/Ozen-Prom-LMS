import { reactive } from 'vue'

/**
 * Брендинг и включённые функции этой установки (ozenlms.kz или корпоративная).
 * Берутся с сервера (GET /api/v1/public/config) до монтирования приложения.
 * Значения по умолчанию — ozenlms.kz: если запрос не прошёл, сайт выглядит
 * как раньше.
 */
export const appConfig = reactive({
  org_short_name: 'Озен-Пром',
  org_brand: 'Özen-Prom',
  org_name: 'ТОО "Озен-Пром"',
  // «|» — перенос строки в шапке сертификата
  org_full_name_kz: '“Озен-Пром”|жауапкершілігі шектеулі|серіктестігі',
  org_full_name_ru: 'Товарищество с ограниченной|ответственностью|“Озен-Пром”',
  org_training_center: 'Озен-Пром ЛМС',
  org_tagline:'Учебный центр по охране труда и промышленной безопасности',
  org_city: 'Жанаозен',
  cert_signer_title: 'Оқу орнының басшысы/Руководитель учебного центра',
  cert_signer_name: 'Аяпбергенов А.А',
  public_base_url: 'https://ozenlms.kz',
  org_logo_url: '',
  public_site_enabled: true,
  practice_tests_enabled: false,
  // false — организации (ПСП) только из справочника, без автосоздания из Excel
  org_auto_create: true,
  // 'ru' — бланки протоколов ozenlms; 'kz_corp' — казахские корпоративные
  protocol_style: 'ru',
  org_name_kz: '',
  org_short_name_kz: '',
  org_training_center_kz: '',
  org_city_kz: '',
  org_doc_logo_url: '',
  // Корпоративная установка: сотрудники ӨМГ из ASBR
  asbr_enabled: false,
  // Включённые виды обучения [{ code, name, short }] — для страницы входа
  training_types: [],
})

export async function loadAppConfig() {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 4000)
  try {
    const res = await fetch('/api/v1/public/config', { signal: ctrl.signal })
    if (res.ok) Object.assign(appConfig, await res.json())
  } catch {
    // Сеть/сервер недоступны — остаёмся на значениях по умолчанию.
  } finally {
    clearTimeout(timer)
  }
  document.title = `${appConfig.org_short_name} | ${appConfig.public_site_enabled ? 'Учебный центр' : 'Обучение и аттестация'}`
}

/** Адрес сайта без схемы — так он печатается в документах: ozenlms.kz */
export function publicHost() {
  return appConfig.public_base_url.replace(/^https?:\/\//, '').replace(/\/$/, '')
}

/** Ссылка проверки документа для QR и подписи под ним. */
export function verifyUrl(certId) {
  return `${publicHost()}/verify/${certId ?? ''}`
}
