<template>
  <Modal :model-value="modelValue" @update:model-value="v => emit('update:modelValue', v)"
         title="Сотрудники ӨМГ" max-width="max-w-3xl">
    <div v-if="!result" class="space-y-3">
      <div class="flex flex-wrap gap-1 border-b border-gray-200">
        <button v-for="t in tabs" :key="t.id" @click="setMode(t.id)"
                class="px-3 py-2 text-sm -mb-px border-b-2"
                :class="mode === t.id ? 'border-blue-600 text-blue-700 font-medium' : 'border-transparent text-gray-500 hover:text-gray-700'">
          {{ t.label }}
        </button>
      </div>

      <div class="grid gap-3" :class="mode === 'search' ? 'sm:grid-cols-[14rem_1fr]' : 'sm:grid-cols-2'">
        <select v-model="orgId" class="input-field" aria-label="ПСП" @change="onOrgChange">
          <option value="">{{ mode === 'search' ? 'Все ПСП' : 'Выберите ПСП' }}</option>
          <option v-for="o in orgs" :key="o.id" :value="o.id">{{ o.name }}</option>
        </select>
        <input v-if="mode === 'search'" v-model="search" @input="debouncedSearch" class="input-field"
               placeholder="ФИО или табельный №" autofocus />
        <select v-else-if="mode === 'dept'" v-model="dept" class="input-field" :disabled="!orgId" @change="loadDept"
                aria-label="Отдел / цех">
          <option value="">{{ orgId ? 'Выберите отдел / цех' : 'Сначала ПСП' }}</option>
          <option v-for="d in depts" :key="d.name" :value="d.name">{{ d.name }} — {{ d.count }}</option>
        </select>
      </div>

      <div v-if="mode === 'numbers'" class="space-y-2">
        <textarea v-model="numbersText" rows="4" class="input-field font-mono text-sm"
                  placeholder="Табельные номера — столбиком из Excel или через пробел/запятую"></textarea>
        <button @click="resolveNumbers" :disabled="!orgId || !numbersText.trim() || loading" class="btn-secondary text-sm disabled:opacity-50">
          Найти
        </button>
        <p v-if="notFound.length" class="text-sm text-amber-700">
          Нет среди работающих {{ orgLabel }}: <span class="font-mono">{{ notFound.join(', ') }}</span>
        </p>
      </div>

      <div class="flex items-center justify-between text-sm text-gray-500 min-h-[1.5rem]">
        <span v-if="loading">Ищем…</span>
        <span v-else-if="items.length">
          Найдено: {{ total }}<template v-if="total > items.length">, показаны первые {{ items.length }}</template>
        </span>
        <span v-else>{{ hint }}</span>
        <button v-if="selectable.length" @click="toggleAll" class="text-blue-600 hover:underline">
          {{ allChosen ? 'Снять все' : `Выбрать все (${selectable.length})` }}
        </button>
      </div>

      <div v-if="items.length" class="max-h-80 overflow-y-auto border border-gray-200 rounded divide-y">
        <label v-for="e in items" :key="e.employee_id"
               class="flex items-start gap-3 px-3 py-2 text-sm"
               :class="e.in_batch ? 'bg-gray-50 text-gray-400' : 'cursor-pointer hover:bg-gray-50'">
          <input type="checkbox" class="mt-1" :disabled="e.in_batch" :checked="e.in_batch || chosen.has(e.employee_id)"
                 @change="toggle(e)" />
          <span class="min-w-0 flex-1">
            <span class="font-medium" :class="e.in_batch ? '' : 'text-gray-900'">{{ e.full_name }}</span>
            <span class="block text-xs text-gray-500 truncate">
              {{ [e.organization, `таб. № ${e.employee_number}`, e.department, e.position].filter(Boolean).join(' · ') }}
            </span>
          </span>
          <span class="shrink-0 text-xs text-right">
            <span v-if="e.in_batch">уже в потоке</span>
            <span v-else-if="e.user" class="font-mono text-gray-600">{{ e.user.login }}</span>
            <span v-else class="text-emerald-700">новый вход</span>
          </span>
        </label>
      </div>
    </div>

    <div v-else class="space-y-3 text-sm">
      <div class="grid grid-cols-3 gap-3 text-center">
        <div class="p-3 rounded bg-green-50"><div class="text-2xl font-bold text-green-700">{{ result.added }}</div>добавлено в поток</div>
        <div class="p-3 rounded bg-blue-50"><div class="text-2xl font-bold text-blue-700">{{ result.created }}</div>новых учётных записей</div>
        <div class="p-3 rounded bg-gray-50"><div class="text-2xl font-bold text-gray-600">{{ result.already }}</div>уже были в потоке</div>
      </div>
      <p v-if="result.no_course?.length" class="text-amber-700">Нет курса по должности: {{ result.no_course.join(', ') }}</p>
      <p v-for="err in result.errors" :key="err" class="text-red-600">{{ err }}</p>
      <p class="text-gray-500">
        Логины и пароли — в Excel «Логины и пароли» на странице потока, можно отдельно по каждому ПСП.
        Кто учился раньше, входит со своим прежним паролем.
      </p>
    </div>

    <template #footer>
      <template v-if="!result">
        <button @click="save" :disabled="!chosen.size || saving" class="btn-primary disabled:opacity-50">
          {{ saving ? 'Добавляем…' : `Добавить в поток (${chosen.size})` }}
        </button>
        <button @click="emit('update:modelValue', false)" class="btn-secondary">Отмена</button>
      </template>
      <button v-else @click="emit('update:modelValue', false)" class="btn-primary">Готово</button>
    </template>
  </Modal>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import api from '@/services/api'
import Modal from '@/components/Modal.vue'
import { useToast, apiErrorMessage } from '@/composables/useToast'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  batchId: { type: String, required: true },
})
const emit = defineEmits(['update:modelValue', 'added'])
const toast = useToast()

const tabs = [
  { id: 'search', label: 'Поиск' },
  { id: 'dept', label: 'Отдел / цех' },
  { id: 'numbers', label: 'Список табельных' },
]
const mode = ref('search')
const orgs = ref([])
const orgId = ref('')
const search = ref('')
const dept = ref('')
const depts = ref([])
const numbersText = ref('')
const notFound = ref([])
const items = ref([])
const total = ref(0)
const loading = ref(false)
const chosen = ref(new Map())
const saving = ref(false)
const result = ref(null)

const orgLabel = computed(() => orgs.value.find(o => o.id === orgId.value)?.name || '')
const selectable = computed(() => items.value.filter(e => !e.in_batch))
const allChosen = computed(() => selectable.value.length > 0 && selectable.value.every(e => chosen.value.has(e.employee_id)))
const hint = computed(() => ({
  search: 'Введите хотя бы 2 буквы фамилии или табельный номер',
  dept: 'Выберите ПСП и отдел — покажем всех работающих в нём',
  numbers: 'Выберите ПСП и вставьте табельные номера',
})[mode.value])

watch(() => props.modelValue, async open => {
  if (!open) return
  result.value = null
  chosen.value = new Map()
  items.value = []
  notFound.value = []
  search.value = ''
  numbersText.value = ''
  if (!orgs.value.length) {
    try { orgs.value = (await api.get('/admin/asbr/status')).data.organizations } catch (e) { toast.error(apiErrorMessage(e)) }
  }
})

function setMode(m) {
  mode.value = m
  items.value = []
  total.value = 0
  notFound.value = []
  if (m === 'dept' && orgId.value) loadDepts()
}

async function onOrgChange() {
  dept.value = ''
  items.value = []
  if (mode.value === 'dept' && orgId.value) await loadDepts()
  if (mode.value === 'search' && search.value.trim().length >= 2) runSearch()
}

async function loadDepts() {
  try {
    depts.value = (await api.get('/admin/asbr/departments', { params: { organization_id: orgId.value } })).data
  } catch (e) { toast.error(apiErrorMessage(e)) }
}

async function fetchList(params) {
  loading.value = true
  try {
    const { data } = await api.get('/admin/asbr/employees', { params: { batch_id: props.batchId, ...params } })
    return data
  } catch (e) {
    toast.error(apiErrorMessage(e))
    return null
  } finally {
    loading.value = false
  }
}

let timer = null
function debouncedSearch() {
  clearTimeout(timer)
  timer = setTimeout(runSearch, 250)
}
async function runSearch() {
  const q = search.value.trim()
  if (q.length < 2) { items.value = []; return }
  const data = await fetchList({ search: q, organization_id: orgId.value || undefined, limit: 50 })
  if (data && search.value.trim() === q) { items.value = data.items; total.value = data.total }
}

async function loadDept() {
  if (!dept.value) { items.value = []; return }
  const data = await fetchList({ organization_id: orgId.value, department: dept.value, limit: 1000 })
  if (data) { items.value = data.items; total.value = data.total }
}

async function resolveNumbers() {
  loading.value = true
  try {
    const { data } = await api.post('/admin/asbr/employees/resolve', {
      organization_id: orgId.value, text: numbersText.value, batch_id: props.batchId,
    })
    items.value = data.items
    total.value = data.items.length
    notFound.value = data.not_found
    // Вставили список — значит, нужны все.
    const m = new Map(chosen.value)
    for (const e of data.items) if (!e.in_batch) m.set(e.employee_id, e)
    chosen.value = m
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    loading.value = false
  }
}

function toggle(e) {
  if (e.in_batch) return
  const m = new Map(chosen.value)
  m.has(e.employee_id) ? m.delete(e.employee_id) : m.set(e.employee_id, e)
  chosen.value = m
}
function toggleAll() {
  const m = new Map(chosen.value)
  const on = !allChosen.value
  for (const e of selectable.value) on ? m.set(e.employee_id, e) : m.delete(e.employee_id)
  chosen.value = m
}

async function save() {
  saving.value = true
  try {
    const { data } = await api.post(`/admin/asbr/batches/${props.batchId}/add`, { employee_ids: [...chosen.value.keys()] })
    result.value = data
    emit('added', data)
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    saving.value = false
  }
}
</script>
