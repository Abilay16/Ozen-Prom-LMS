<template>
  <div>
    <div class="mb-5">
      <h1 class="text-2xl font-bold">Продление удостоверений</h1>
      <p class="text-sm text-gray-500 mt-1 max-w-2xl">
        Сотрудники, у которых удостоверение скоро истекает или уже истекло (по последнему удостоверению каждого вида).
        <template v-if="canEdit">Отметьте нужных и создайте из них поток.</template>
      </p>
    </div>

    <!-- Фильтры -->
    <div class="flex flex-wrap gap-3 mb-4">
      <select v-model.number="filters.within_days" @change="load" class="input-field max-w-[13rem]" aria-label="Срок">
        <option :value="30">Истекает за 30 дней</option>
        <option :value="60">Истекает за 60 дней</option>
        <option :value="90">Истекает за 90 дней</option>
        <option :value="180">Истекает за полгода</option>
        <option :value="0">Только истёкшие</option>
      </select>
      <select v-model="filters.training_type_id" @change="load" class="input-field max-w-[14rem]" aria-label="Вид обучения">
        <option value="">Все виды обучения</option>
        <option v-for="t in trainingTypes" :key="t.id" :value="t.id">{{ t.name_short }} — {{ t.name_ru }}</option>
      </select>
      <select v-if="!isOrgViewer" v-model="filters.organization_name" class="input-field max-w-[16rem]" aria-label="Организация">
        <option value="">{{ appConfig.org_auto_create ? 'Все организации' : 'Все ПСП' }}</option>
        <option v-for="s in data?.by_organization || []" :key="s.organization_name" :value="s.organization_name">{{ s.organization_name }}</option>
      </select>
      <label class="flex items-center gap-2 text-sm text-gray-600 cursor-pointer">
        <input v-model="hideEnrolled" type="checkbox" /> Скрыть уже направленных
      </label>
    </div>

    <RowsSkeleton v-if="loading" />

    <template v-else-if="data">
      <!-- Сводка по ПСП -->
      <div v-if="data.by_organization.length > 1 && !isOrgViewer" class="summary mb-4">
        <button v-for="s in data.by_organization" :key="s.organization_name" type="button"
          class="summary__item" :class="{ 'is-active': filters.organization_name === s.organization_name }"
          @click="filters.organization_name = filters.organization_name === s.organization_name ? '' : s.organization_name">
          <span class="summary__name">{{ s.organization_name }}</span>
          <span class="summary__nums">
            <span v-if="s.expired" class="num num--bad" title="Истекло">{{ s.expired }}</span>
            <span v-if="s.soon" class="num num--warn" title="Скоро истекает">{{ s.soon }}</span>
            <span v-if="s.enrolled" class="num num--ok" title="Уже направлены">{{ s.enrolled }}</span>
          </span>
        </button>
      </div>

      <div v-if="!rows.length" class="text-center py-16 text-gray-400">
        <CalendarCheck class="w-10 h-10 mx-auto mb-2" aria-hidden="true" />
        <div>{{ data.items.length ? 'Все из списка уже направлены на обучение.' : 'В выбранный срок ни у кого удостоверение не истекает.' }}</div>
      </div>

      <div v-else class="card overflow-x-auto p-0">
        <table class="w-full text-sm">
          <thead class="bg-brand-dark text-white">
            <tr>
              <th v-if="canEdit" class="px-3 py-3 w-10">
                <input type="checkbox" :checked="allSelected" :indeterminate.prop="someSelected" @change="toggleAll" aria-label="Выбрать всех" />
              </th>
              <th class="text-left px-3 py-3">Сотрудник</th>
              <th class="text-left px-3 py-3 hidden md:table-cell">{{ appConfig.org_auto_create ? 'Организация' : 'ПСП' }}</th>
              <th class="text-left px-3 py-3">Вид</th>
              <th class="text-left px-3 py-3">Действует до</th>
              <th class="text-left px-3 py-3 hidden lg:table-cell">Удостоверение</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.certificate_id" class="border-b hover:bg-gray-50"
              :class="{ 'bg-blue-50/40': selected.has(r.user.id) }">
              <td v-if="canEdit" class="px-3 py-2">
                <input v-if="!r.enrolled_batch" type="checkbox" :checked="selected.has(r.user.id)"
                  @change="toggle(r.user.id)" :aria-label="`Выбрать ${r.user.full_name}`" />
              </td>
              <td class="px-3 py-2">
                <div class="font-medium">{{ r.user.full_name }}</div>
                <div class="text-xs text-gray-500">
                  <span v-if="r.user.personnel_number" class="tabular-nums">таб. {{ r.user.personnel_number }}</span>
                  <span v-if="r.user.personnel_number && r.user.position"> · </span>{{ r.user.position }}
                </div>
                <div class="text-xs text-gray-500 md:hidden">{{ r.user.organization_name }}</div>
              </td>
              <td class="px-3 py-2 text-gray-600 hidden md:table-cell">{{ r.user.organization_name || '—' }}</td>
              <td class="px-3 py-2"><span class="tt">{{ r.training_type.name_short }}</span></td>
              <td class="px-3 py-2 whitespace-nowrap">
                <div class="tabular-nums">{{ dmy(r.valid_until) }}</div>
                <RouterLink v-if="r.enrolled_batch" :to="`/admin/batches/${r.enrolled_batch.id}`" class="pill pill--ok">
                  направлен · {{ r.enrolled_batch.code }}
                </RouterLink>
                <span v-else-if="r.days_left < 0" class="pill pill--bad">истекло {{ -r.days_left }} дн. назад</span>
                <span v-else class="pill pill--warn">{{ r.days_left === 0 ? 'истекает сегодня' : `через ${r.days_left} дн.` }}</span>
              </td>
              <td class="px-3 py-2 text-xs text-gray-500 font-mono hidden lg:table-cell">{{ r.certificate_number }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="data.truncated" class="text-xs text-gray-400 mt-2">Показаны первые 3000 — сузьте фильтр.</p>

      <!-- Действие с выбранными -->
      <div v-if="canEdit && selected.size" class="action-bar">
        <span class="text-sm">Выбрано: <strong>{{ selected.size }}</strong></span>
        <button class="btn-primary" @click="openBatchModal">Направить на обучение…</button>
      </div>
    </template>

    <Modal v-model="batchModal" title="Направить на обучение" max-width="max-w-lg">
      <div class="space-y-4">
        <div class="flex gap-4 text-sm">
          <label class="flex items-center gap-2 cursor-pointer"><input v-model="target" type="radio" value="new" /> Новый поток</label>
          <label class="flex items-center gap-2 cursor-pointer" :class="{ 'opacity-50': !openBatches.length }">
            <input v-model="target" type="radio" value="existing" :disabled="!openBatches.length" /> В существующий
          </label>
        </div>

        <template v-if="target === 'new'">
          <div>
            <label class="text-sm font-medium text-gray-700 block mb-2">Виды обучения</label>
            <div class="space-y-1 max-h-44 overflow-y-auto border border-gray-200 rounded p-2">
              <label v-for="d in disciplines" :key="d.id" class="flex items-center gap-3 cursor-pointer hover:bg-gray-50 p-1 rounded">
                <input type="checkbox" :value="d.id" v-model="newBatch.discipline_ids" />
                <span class="text-sm">{{ d.name }}</span>
              </label>
            </div>
            <p class="text-xs text-gray-400 mt-1">Выбраны удостоверения: {{ selectedTypes }}.</p>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="text-sm font-medium text-gray-700" for="r-start">Начало обучения</label>
              <input id="r-start" v-model="newBatch.start_date" type="date" class="input-field mt-1" />
            </div>
            <div>
              <label class="text-sm font-medium text-gray-700" for="r-exam">Экзамен</label>
              <input id="r-exam" v-model="newBatch.exam_date" type="date" class="input-field mt-1" :min="newBatch.start_date || undefined" />
            </div>
          </div>
        </template>

        <div v-else>
          <label class="text-sm font-medium text-gray-700" for="r-batch">Поток</label>
          <select id="r-batch" v-model="existingBatchId" class="input-field mt-1">
            <option value="">— выберите —</option>
            <option v-for="b in openBatches" :key="b.id" :value="b.id">{{ b.code }} · {{ b.name }}</option>
          </select>
        </div>
      </div>
      <template #footer>
        <button class="btn-primary" :disabled="sending || !canSend" @click="send">
          {{ sending ? 'Направляем…' : `Направить (${selected.size})` }}
        </button>
        <button class="btn-secondary" @click="batchModal = false">Отмена</button>
      </template>
    </Modal>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { CalendarCheck } from 'lucide-vue-next'
import api from '@/services/api'
import { appConfig } from '@/services/appConfig'
import { useRole } from '@/composables/useRole'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import Modal from '@/components/Modal.vue'
import RowsSkeleton from '@/components/RowsSkeleton.vue'

const router = useRouter()
const toast = useToast()
const { canEdit, isOrgViewer } = useRole()

const loading = ref(true)
const data = ref(null)
const trainingTypes = ref([])
const disciplines = ref([])
const openBatches = ref([])
const filters = ref({ within_days: 60, training_type_id: '', organization_name: '' })
const hideEnrolled = ref(true)
const selected = ref(new Set())

const rows = computed(() => (data.value?.items || []).filter(r =>
  (!hideEnrolled.value || !r.enrolled_batch)
  && (!filters.value.organization_name || (r.user.organization_name || '—') === filters.value.organization_name)))
const selectable = computed(() => rows.value.filter(r => !r.enrolled_batch))
const allSelected = computed(() => selectable.value.length > 0 && selectable.value.every(r => selected.value.has(r.user.id)))
const someSelected = computed(() => !allSelected.value && selectable.value.some(r => selected.value.has(r.user.id)))
const selectedTypes = computed(() => [...new Set((data.value?.items || [])
  .filter(r => selected.value.has(r.user.id)).map(r => r.training_type.name_short))].join(', ') || '—')

function toggle(id) {
  const s = new Set(selected.value)
  s.has(id) ? s.delete(id) : s.add(id)
  selected.value = s
}
function toggleAll() {
  const s = new Set(selected.value)
  if (allSelected.value) selectable.value.forEach(r => s.delete(r.user.id))
  else selectable.value.forEach(r => s.add(r.user.id))
  selected.value = s
}

const dmy = iso => (iso || '').split('-').reverse().join('.')

async function load() {
  loading.value = true
  try {
    const params = { within_days: filters.value.within_days }
    if (filters.value.training_type_id) params.training_type_id = filters.value.training_type_id
    data.value = (await api.get('/admin/renewals', { params })).data
    selected.value = new Set()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    trainingTypes.value = (await api.get('/admin/training-types')).data.filter(t => t.is_active !== false)
  } catch { /* фильтр по виду необязателен */ }
  await load()
})

// Направить на обучение
const batchModal = ref(false)
const sending = ref(false)
const target = ref('new')
const existingBatchId = ref('')
const newBatch = ref({ discipline_ids: [], start_date: '', exam_date: '' })
const canSend = computed(() => target.value === 'new' ? newBatch.value.discipline_ids.length > 0 : !!existingBatchId.value)

watch(batchModal, async open => {
  if (!open) return
  const [d, b] = await Promise.allSettled([api.get('/admin/disciplines'), api.get('/admin/batches')])
  if (d.status === 'fulfilled') disciplines.value = d.value.data
  if (b.status === 'fulfilled') openBatches.value = b.value.data.filter(x => x.status !== 'archived')
})

function openBatchModal() {
  target.value = 'new'
  existingBatchId.value = ''
  newBatch.value = { discipline_ids: [], start_date: '', exam_date: '' }
  batchModal.value = true
}

async function send() {
  sending.value = true
  try {
    let batchId = existingBatchId.value
    if (target.value === 'new') {
      const { data: b } = await api.post('/admin/batches', {
        discipline_ids: newBatch.value.discipline_ids,
        start_date: newBatch.value.start_date || null,
        exam_date: newBatch.value.exam_date || null,
      })
      batchId = b.id
    }
    const { data: res } = await api.post(`/admin/batches/${batchId}/add-users`, { user_ids: [...selected.value] })
    let msg = `Направлено: ${res.added}`
    if (res.already) msg += `, уже были в потоке: ${res.already}`
    if (res.no_course.length) {
      toast.error(`Нет подходящего курса для: ${res.no_course.join(', ')}. Проверьте курсы для их должностей.`, 12000)
    }
    toast.success(msg)
    batchModal.value = false
    router.push(`/admin/batches/${batchId}`)
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    sending.value = false
  }
}
</script>

<style scoped>
.summary { display: flex; flex-wrap: wrap; gap: 0.5rem; }
.summary__item {
  display: inline-flex; align-items: center; gap: 0.6rem;
  padding: 0.4rem 0.7rem; border-radius: 0.6rem;
  background: #fff; border: 1px solid #e5e7eb; font-size: 0.85rem;
}
.summary__item:hover { border-color: #c9d3e3; }
.summary__item.is-active { border-color: #2563eb; box-shadow: inset 0 0 0 1px #2563eb; }
.summary__name { font-weight: 600; color: #1f2937; }
.summary__nums { display: inline-flex; gap: 0.25rem; }
.num { min-width: 1.5rem; text-align: center; padding: 0 0.35rem; border-radius: 999px; font-size: 0.75rem; font-weight: 700; font-variant-numeric: tabular-nums; }
.num--bad { background: #fdecec; color: #b42318; }
.num--warn { background: #fff4e0; color: #9a5b00; }
.num--ok { background: #e7f6ee; color: #11683f; }

.tt { font-size: 0.75rem; font-weight: 700; padding: 0.1rem 0.45rem; border-radius: 0.35rem; background: #eef3fb; color: #1f3a5c; }
.pill { display: inline-block; margin-top: 0.15rem; font-size: 0.72rem; font-weight: 600; padding: 0.05rem 0.45rem; border-radius: 999px; }
.pill--bad { background: #fdecec; color: #b42318; }
.pill--warn { background: #fff4e0; color: #9a5b00; }
.pill--ok { background: #e7f6ee; color: #11683f; text-decoration: none; }

.action-bar {
  position: sticky; bottom: 1rem; z-index: 20; margin-top: 1rem;
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  padding: 0.75rem 1rem; border-radius: 0.9rem;
  background: rgba(255, 255, 255, 0.97); border: 1px solid #e5e7eb;
  box-shadow: 0 8px 24px -14px rgba(16, 24, 40, 0.35);
}
</style>
