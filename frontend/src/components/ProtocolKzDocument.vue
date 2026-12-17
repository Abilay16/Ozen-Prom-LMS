<template>
  <!-- Казахский бланк протокола корпоративного учебного центра.
       Состав комиссии и подписи — из протокола на сайте (комиссия назначается там). -->
  <div class="kz-doc">
    <!-- Шапка формы: логотип · название курса · учебный центр -->
    <table class="head">
      <colgroup><col style="width: 30%"><col style="width: 44%"><col style="width: 26%"></colgroup>
      <tr>
        <td class="head-logo">
          <img v-if="logo" :src="logo" :alt="appConfig.org_name_kz || appConfig.org_name" />
        </td>
        <td class="head-course">{{ form.course }}</td>
        <td class="head-center">{{ tcKz }}</td>
      </tr>
    </table>

    <div v-if="form.appendix" class="appendix">
      <p v-for="(line, i) in form.appendix" :key="i">{{ line }}</p>
    </div>

    <!-- Заголовок -->
    <template v-if="form.kind === 'ptm'">
      <h1 class="title">{{ form.title }}<br>№ {{ p.protocol_number }} хаттамасы</h1>
      <p class="org-line">{{ orgTc }}</p>
      <p class="caption">(ұйымның толық атауы)</p>
    </template>
    <template v-else-if="form.kind === 'prombez'">
      <p class="title">{{ orgTc }}</p>
      <h1 class="title">№ {{ p.protocol_number }} ХАТТАМА</h1>
      <p class="title">{{ orgFullKz }}</p>
      <p class="caption">заңды немесе жеке тұлғаның атауы</p>
      <p class="title">Комиссияның қауіпті өндірістік объектілерде жұмыс атқаратын жұмыскерлердің
        өнеркәсіптік қауіпсіздік бойынша білімін тексеру жөніндегі отырысы.</p>
    </template>
    <template v-else>
      <p class="title">{{ form.kind === 'go' ? tcKz : orgTc }}</p>
      <h1 class="title">{{ form.title }} № {{ p.protocol_number }} хаттамасы</h1>
    </template>

    <!-- Дата и город (у ПТМ дата — в тексте об экзамене) -->
    <div v-if="form.kind !== 'ptm'" class="date-line">
      <span>«{{ exam.day }}» {{ exam.month }} {{ exam.year }}ж.</span>
      <span>{{ appConfig.org_city_kz }}</span>
    </div>

    <!-- Комиссия -->
    <div class="commission">
      <template v-if="form.kind === 'ptm'">
        <p>{{ orgTc }}ның {{ order.year }} жылдың {{ order.day }} {{ orderMonthDative }} №{{ p.order_number || '____' }}
          бұйрығына (өкіміне) сәйкес біліктілік комиссиясы мынадай құрамда:</p>
        <p v-if="chair">{{ chairWord }} : {{ initials(chair.full_name) }}<span v-if="chair.position_title"> – {{ chair.position_title }}</span></p>
        <p v-if="members.length">Мүшелері:</p>
        <p v-for="m in members" :key="m.id">{{ initials(m.full_name) }}<span v-if="m.position_title"> – {{ m.position_title }}</span>;</p>
      </template>
      <template v-else>
        <p>{{ form.kind === 'biot' ? 'Мына құрамдағы комиссия:' : 'Комиссия құрамы:' }}</p>
        <template v-if="chair">
          <!-- ГО: «Төрайымы:» отдельной строкой, ниже «должность: - ФИО» -->
          <template v-if="form.chairOwnLine">
            <p>{{ chairWord }}:</p>
            <p>{{ withPosition(chair, form.chairSep) }}</p>
          </template>
          <p v-else>{{ chairWord }}: {{ withPosition(chair, form.chairSep) }}</p>
        </template>
        <p v-if="members.length || form.unionRep">Комиссия мүшелері:</p>
        <p v-for="m in members" :key="m.id" class="member">{{ withPosition(m, form.memberSep) }}</p>
        <p v-if="form.unionRep" class="member">Кәсіподақ өкілі</p>
      </template>
    </div>

    <!-- Основание -->
    <template v-if="form.kind === 'ptm'">
      <p class="basis strong">{{ exam.year }} ж. "{{ exam.day }}" {{ exam.month }} өрт-техникалық минимумы көлемінде өрт
        қауіпсіздігі бойынша емтихан қабылдап, мынадай нәтижелерді анықтады:</p>
    </template>
    <template v-else-if="form.kind === 'prombez'">
      <p class="basis small">Қазақстан Республикасының "Азаматтық қорғау туралы" Заңының 79-бабы негізінде
        {{ order.year }} жылғы «{{ order.day }}» {{ order.month }} №{{ p.order_number || '____' }} бұйрыққа сәйкес құрылған
        комиссия {{ orgNameKz }} қызметкерлерінің білімін тестілеу әдісі арқылы келесі Қазақстан Республикасының
        заңдарында және нормативтік құқықтық актілерінде белгіленген өнеркәсіптік қауіпсіздік талаптары бойынша білімі
        тексерілді: {{ actsText }}.</p>
    </template>
    <template v-else>
      <p class="basis">{{ order.year }} жылғы "{{ order.day }}" {{ order.month }} № {{ p.order_number ? kzOrdinal(p.order_number) : '____' }}
        бұйрықтың негiзiнде емтихан қабылдап, мынаны анықтады:</p>
      <p class="basis check">бiлiмiн тексеру түрi <span class="fill">{{ checkTypeKz }}</span></p>
      <p class="caption check-caption">(мерзімді, қайталама)</p>
    </template>

    <!-- Участники -->
    <table class="kz-grid">
      <colgroup><col v-for="c in form.cols" :key="c.key" :style="{ width: c.w + '%' }"></colgroup>
      <thead>
        <tr>
          <template v-for="c in form.cols" :key="c.key">
            <th v-if="c.label !== undefined" :colspan="c.span || 1">{{ c.label }}</th>
          </template>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(part, i) in p.participants" :key="part.id">
          <td v-for="c in form.cols" :key="c.key" :class="{ center: c.key !== 'name' && c.key !== 'position', small: c.key === 'reason' }">
            {{ cell(c.key, part, i) }}
          </td>
        </tr>
      </tbody>
    </table>

    <!-- Подписи -->
    <div class="signatures">
      <div v-for="(m, i) in signers" :key="'s' + m.id" class="sig-row">
        <span class="sig-label">{{ i === 0 && chair ? `Комиссия ${chairWordGen}${form.chairSigColon === false ? '' : ':'}` : (i === (chair ? 1 : 0) ? 'Комиссия мүшелерi:' : '') }}</span>
        <span class="sig-place">
          <span v-if="m.signer_cert_serial" class="eds">
            <b>ҚҰЖАТҚА ЭЦҚ-МЕН ҚОЛ ҚОЙЫЛДЫ</b><br>
            Сериясы: {{ m.signer_cert_serial }}<br>
            Иесі: {{ m.signer_cert_owner }}<br>
            <template v-if="m.signer_cert_valid_from && m.signer_cert_valid_to">Мерзімі: {{ fmtDate(m.signer_cert_valid_from) }} — {{ fmtDate(m.signer_cert_valid_to) }}<br></template>
            <template v-if="m.signed_at">Қол қойылды: {{ fmtDateTime(m.signed_at) }}</template>
          </span>
          <span v-else class="sig-line"></span>
        </span>
        <span class="sig-name">{{ initials(m.full_name) }}</span>
      </div>
      <div v-if="form.unionRep" class="sig-row">
        <span class="sig-label">{{ members.length ? '' : 'Комиссия мүшелерi:' }}</span>
        <span class="sig-place"><span class="sig-line"></span></span>
        <span class="sig-name">Кәсіподақ өкілі</span>
      </div>
    </div>

    <!-- Дата под печатью — дата экзамена (у ПТМ — «2026ж. "17" қараша») -->
    <p v-if="form.kind === 'ptm'" class="stamp-place">М.О.&nbsp;&nbsp;&nbsp;&nbsp;{{ exam.year }}ж.&nbsp;&nbsp;"{{ exam.day }}" {{ exam.month }}</p>
    <p v-else class="stamp-place">М.О.&nbsp;&nbsp;&nbsp;&nbsp;«{{ exam.day }}» {{ exam.month }} {{ exam.year }} ж.</p>

    <!-- Подвал формы -->
    <div class="form-footer">
      <span>{{ form.formCode }}</span>
      <span>{{ form.edition || 'Басылым №2' }}</span>
      <span>2024ж. бастап қолданыста</span>
      <span>1 беттің 1 беті</span>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { appConfig } from '@/services/appConfig'
import { CHECK_TYPE_KZ, PTM_REASON, initials, isFemale, kzDate, kzForm, kzOrdinal } from '@/utils/protocolKz'

const props = defineProps({ p: { type: Object, required: true } })

const form = computed(() => kzForm(props.p))
const logo = computed(() => appConfig.org_doc_logo_url || appConfig.org_logo_url)
const tcKz = computed(() => appConfig.org_training_center_kz || appConfig.org_training_center)
const orgNameKz = computed(() => appConfig.org_name_kz || appConfig.org_name)
const orgTc = computed(() => `${orgNameKz.value} ${tcKz.value}`.trim())
// В бланке ПромБез — с заглавных: «Өзенмұнайгаз» Акционерлік Қоғамы (в удостоверении — строчными).
const orgFullKz = computed(() => (appConfig.org_full_name_kz || '').replace(/\|/g, ' ')
  .replace(/(^|\s)(\p{Ll})/gu, (_, sp, ch) => sp + ch.toLocaleUpperCase('kk')))

const exam = computed(() => kzDate(props.p.exam_date))
const order = computed(() => kzDate(props.p.order_date))
// «05 қаңтардағы» — у ПТМ дата приказа в местном падеже.
const orderMonthDative = computed(() => props.p.order_date ? `${order.value.month}дағы` : '______________')
const checkTypeKz = computed(() => CHECK_TYPE_KZ[props.p.check_type] || '______________')

const chair = computed(() => props.p.commission_members.find(m => m.role === 'chair') || null)
const members = computed(() => props.p.commission_members.filter(m => m.role !== 'chair'))
const signers = computed(() => (chair.value ? [chair.value] : []).concat(members.value))
const chairWord = computed(() => (chair.value && isFemale(chair.value.full_name) ? 'Төрайымы' : 'Төраға'))
const chairWordGen = computed(() => (chair.value && isFemale(chair.value.full_name) ? 'төрайымы' : 'төрағасы'))

/** «должность{sep}Фамилия И.О.» — разделитель по бланку (« - » у БиОТ ИТР, «: » у остальных). */
function withPosition(m, sep) {
  return m.position_title ? `${m.position_title}${sep}${initials(m.full_name)}` : initials(m.full_name)
}

const actsText = computed(() => {
  const own = (props.p.regulatory_docs || '').split('\n').map(s => s.trim()).filter(Boolean)
  return (own.length ? own : form.value.acts || []).join('; ')
})

function cell(key, part, i) {
  switch (key) {
    case 'n': return i + 1
    case 'name': return part.full_name
    case 'org': return appConfig.org_short_name_kz || appConfig.org_short_name
    case 'position': return part.position || ''
    case 'psp': return part.organization_name || ''
    case 'education': return part.education || ''
    case 'reason': return props.p.legal_basis || PTM_REASON
    case 'result': return form.value.results[part.result] || ''
    default: return ''
  }
}

function fmtDate(dt) {
  return new Date(dt).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' })
}
function fmtDateTime(dt) {
  return new Date(dt).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}
</script>

<style scoped>
.kz-doc {
  font-family: 'Times New Roman', Times, serif;
  font-size: 11pt;
  line-height: 1.3;
  color: #000;
}
.kz-doc p { margin: 0; }

.head { width: 100%; border-collapse: collapse; table-layout: fixed; margin-bottom: 10pt; }
.head td { border: 1px solid #000; padding: 4pt 6pt; vertical-align: middle; font-size: 9.5pt; }
.head-logo { text-align: center; }
.head-logo img { max-width: 100%; max-height: 42pt; object-fit: contain; }
.head-course { text-align: center; }
.head-center { text-align: center; }

.appendix { margin: 0 0 8pt 58%; font-size: 9pt; }
.appendix p:last-child { text-align: right; }

.title { text-align: center; font-weight: bold; font-size: 12pt; margin-top: 2pt; text-wrap: balance; }
h1.title { margin-top: 4pt; }
.org-line { text-align: center; font-weight: bold; font-size: 12pt; margin-top: 8pt; }
.caption { text-align: center; font-size: 8.5pt; }

.date-line { display: flex; justify-content: space-between; font-weight: bold; margin: 12pt 0 8pt; }

.commission { margin-bottom: 6pt; }
.commission p { margin-top: 2pt; }
.commission .member { padding-left: 1.5em; }

.basis { margin-top: 6pt; text-align: justify; text-indent: 2em; }
.basis.strong { font-weight: bold; text-indent: 0; }
.basis.small { font-size: 9pt; }
.basis.check { text-indent: 2em; }
.fill { display: inline-block; min-width: 12em; text-align: center; border-bottom: 1px solid #000; padding: 0 1em; }
.check-caption { text-align: left; padding-left: 11em; }

.kz-grid { width: 100%; border-collapse: collapse; table-layout: fixed; margin: 10pt 0 16pt; font-size: 10pt; }
.kz-grid th, .kz-grid td { border: 1px solid #000; padding: 3pt 4pt; vertical-align: middle; overflow-wrap: anywhere; }
.kz-grid th { font-weight: bold; text-align: center; font-size: 9.5pt; }
.kz-grid td.center { text-align: center; }
.kz-grid td.small { font-size: 8pt; }
.kz-grid tr { break-inside: avoid; }

.signatures { margin-top: 8pt; font-weight: bold; }
.sig-row { display: grid; grid-template-columns: 34% 34% 1fr; align-items: end; gap: 8pt; margin-top: 10pt; break-inside: avoid; }
.sig-label { text-align: right; }
.sig-line { display: block; border-bottom: 1px solid #000; height: 18pt; }
.eds { display: block; border: 1.5px solid #16a34a; border-radius: 4px; padding: 3pt 6pt; color: #15803d; font-weight: normal; font-size: 7.5pt; line-height: 1.35; }
.eds b { font-size: 7.5pt; }

.stamp-place { margin-top: 18pt; font-weight: bold; }

.form-footer { display: flex; justify-content: space-between; margin-top: 24pt; padding-top: 4pt; border-top: 1px solid #000; font-size: 8.5pt; }
</style>
