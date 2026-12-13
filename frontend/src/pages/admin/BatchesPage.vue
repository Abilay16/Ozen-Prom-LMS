<template>
  <div>
    <div class="flex items-center justify-between mb-6">
      <h1 class="text-2xl font-bold">Потоки обучения</h1>
      <button v-if="canEdit" @click="showCreate = true" class="btn-primary">+ Новый поток</button>
    </div>

    <Modal v-model="showCreate" title="Новый поток обучения">
      <div class="space-y-4">
        <div>
          <label class="text-sm font-medium text-gray-700 block mb-2">Виды обучения</label>
          <div v-if="disciplines.length === 0" class="text-sm text-gray-400">Нет доступных дисциплин. Создайте их в разделе Дисциплины.</div>
          <div v-else class="space-y-2 max-h-48 overflow-y-auto border border-gray-200 rounded p-3">
            <label v-for="d in disciplines" :key="d.id" class="flex items-center gap-3 cursor-pointer hover:bg-gray-50 p-1 rounded">
              <input type="checkbox" :value="d.id" v-model="form.discipline_ids" class="w-4 h-4 text-blue-600" />
              <span class="text-sm">{{ d.name }}</span>
              <span class="text-xs text-gray-400">({{ d.code }})</span>
            </label>
          </div>
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="text-sm font-medium text-gray-700" for="b-start">Начало обучения</label>
            <input id="b-start" v-model="form.start_date" type="date" class="input-field mt-1" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700" for="b-exam">Экзамен</label>
            <input id="b-exam" v-model="form.exam_date" type="date" class="input-field mt-1" :min="form.start_date || undefined" />
          </div>
        </div>
        <div v-if="categoriesOn">
          <label class="text-sm font-medium text-gray-700" for="b-cat">Категория слушателей</label>
          <select id="b-cat" v-model="form.staff_category" class="input-field mt-1">
            <option value="">не указана</option>
            <option value="itr">ИТР</option>
            <option value="workers">Рабочие</option>
          </select>
          <p class="text-xs text-gray-400 mt-1">Всем в потоке назначится курс этой категории (ИТР или рабочие), должность не важна. Категория попадёт и в протокол.</p>
        </div>
        <div>
          <label class="text-sm font-medium text-gray-700" for="b-name">Название (необязательно)</label>
          <input id="b-name" v-model="form.name" class="input-field mt-1" :placeholder="autoName" />
          <p class="text-xs text-gray-400 mt-1">Поток получит номер автоматически. Если название не указать — соберётся из видов обучения и дат.</p>
        </div>
        <div>
          <label class="text-sm font-medium text-gray-700">Примечание (необязательно)</label>
          <textarea v-model="form.notes" class="input-field mt-1" rows="2" placeholder="Любые заметки..."></textarea>
        </div>
      </div>
      <template #footer>
        <button @click="createBatch" :disabled="!form.discipline_ids.length || creating" class="btn-primary">Создать</button>
        <button @click="closeCreate" class="btn-secondary">Отмена</button>
      </template>
    </Modal>

    <RowsSkeleton v-if="loading" />

    <!-- Empty state -->
    <div v-else-if="!batches.length" class="text-center py-16 text-gray-400">
      <FolderOpen class="w-10 h-10 mx-auto mb-2" aria-hidden="true" />
      <div>Нет потоков. Создайте первый поток.</div>
    </div>

    <template v-else>
      <div class="flex gap-3 mb-4">
        <input v-model="search" type="text" placeholder="Номер, название или вид обучения..." class="input-field max-w-xs" />
      </div>

      <div v-if="!filteredBatches.length" class="text-center py-16 text-gray-400">
        Ничего не найдено по этому запросу.
      </div>

      <!-- Batches list -->
      <div v-else class="space-y-3">
        <div v-for="b in filteredBatches" :key="b.id" class="card flex items-center gap-3">
          <RouterLink :to="`/admin/batches/${b.id}`" class="flex-1 min-w-0 hover:opacity-80">
            <div class="flex items-baseline gap-2 flex-wrap">
              <span class="batch-code">{{ b.code }}</span>
              <span class="font-semibold">{{ b.name }}</span>
            </div>
            <div class="text-sm text-gray-500 mt-1 flex flex-wrap gap-x-4 gap-y-0.5">
              <span v-if="b.start_date || b.exam_date">{{ periodLabel(b) }}</span>
              <span v-else class="text-gray-400">создан {{ formatDate(b.created_at) }}</span>
              <span>{{ peopleLabel(b.people_count) }}</span>
            </div>
            <div v-if="b.discipline_names?.length" class="flex flex-wrap gap-1 mt-2">
              <span v-for="n in b.discipline_names" :key="n"
                class="text-xs px-2 py-0.5 bg-blue-50 text-blue-600 rounded-full">{{ n }}</span>
            </div>
          </RouterLink>
          <div class="flex flex-col items-end gap-2">
            <Badge :variant="statusVariant(b.status)">{{ statusLabel(b) }}</Badge>
            <button v-if="canEdit" @click="deleteBatch(b)" class="text-xs text-red-400 hover:text-red-600">Удалить</button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
<script setup>
import { ref, computed, onMounted } from 'vue'
import { RouterLink } from 'vue-router'
import { FolderOpen } from 'lucide-vue-next'
import api from '@/services/api'
import { appConfig } from '@/services/appConfig'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'
import Modal from '@/components/Modal.vue'
import Badge from '@/components/Badge.vue'
import RowsSkeleton from '@/components/RowsSkeleton.vue'
import { useRole } from '@/composables/useRole'

const toast = useToast()
const { canEdit } = useRole()
const { confirm } = useConfirm()

const batches = ref([])
const disciplines = ref([])
const showCreate = ref(false)
const creating = ref(false)
const loading = ref(true)
const search = ref('')
const emptyForm = () => ({ name: '', discipline_ids: [], notes: '', start_date: '', exam_date: '', staff_category: '' })
// ИТР/рабочие с разными курсами — у корпоративного учебного центра.
const categoriesOn = appConfig.protocol_style === 'kz_corp'
const form = ref(emptyForm())

const filteredBatches = computed(() => {
  const q = search.value.trim().toLowerCase()
  if (!q) return batches.value
  const num = q.replace(/^п-?0*/, '')
  return batches.value.filter(b =>
    b.name?.toLowerCase().includes(q)
    || b.code?.toLowerCase().includes(q)
    || (num && String(b.number) === num)
    || b.discipline_names?.some(n => n.toLowerCase().includes(q)))
})

// Подсказка: как будет называться поток без названия (как на сервере).
const autoName = computed(() => {
  const names = disciplines.value.filter(d => form.value.discipline_ids.includes(d.id)).map(d => d.name).sort()
  const parts = [names.join(', ') || 'Поток']
  const s = form.value.start_date, e = form.value.exam_date
  if (s && e && s !== e) parts.push(`${dm(s)}–${dmy(e)}`)
  else if (s || e) parts.push(dmy(e || s))
  return parts.join(' · ')
})

onMounted(async () => {
  try {
    // Дисциплины нужны только форме создания — наблюдателю их не грузим.
    const [b, d] = await Promise.all([
      api.get('/admin/batches'),
      canEdit ? api.get('/admin/disciplines') : Promise.resolve({ data: [] }),
    ])
    batches.value = b.data
    disciplines.value = d.data
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    loading.value = false
  }
})

async function createBatch() {
  if (creating.value) return
  creating.value = true
  try {
    const { data } = await api.post('/admin/batches', {
      name: form.value.name || null,
      discipline_ids: form.value.discipline_ids,
      notes: form.value.notes || null,
      start_date: form.value.start_date || null,
      exam_date: form.value.exam_date || null,
      staff_category: form.value.staff_category || null,
    })
    toast.success(`Создан поток ${data.code}`)
  } catch (e) {
    toast.error(apiErrorMessage(e))
    return
  } finally {
    creating.value = false
  }
  closeCreate()
  batches.value = (await api.get('/admin/batches')).data
}

function closeCreate() {
  showCreate.value = false
  form.value = emptyForm()
}

const dm = iso => iso.split('-').reverse().slice(0, 2).join('.')
const dmy = iso => iso.split('-').reverse().join('.')

function periodLabel(b) {
  const s = b.start_date, e = b.exam_date
  if (s && e && s !== e) return `обучение ${dm(s)}–${dmy(e)}, экзамен ${dmy(e)}`
  if (e) return `экзамен ${dmy(e)}`
  return `с ${dmy(s)}`
}

function peopleLabel(n) {
  n = n || 0
  const m10 = n % 10, m100 = n % 100
  const w = m10 === 1 && m100 !== 11 ? 'человек' : (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? 'человека' : 'человек')
  return `${n} ${w}`
}

function formatDate(d) {
  return new Date(d).toLocaleDateString('ru-RU', { day: '2-digit', month: 'long', year: 'numeric' })
}

function statusVariant(s) {
  return {
    draft: 'neutral',
    processing: 'progress',
    completed: 'passed',
    archived: 'failed',
  }[s] || 'neutral'
}

// «completed» у потока значит «сотрудники добавлены», а не «обучение
// окончено» — показываем этап по датам потока.
function statusLabel(b) {
  const s = b?.status
  if (s === 'completed') {
    const today = new Date().toISOString().slice(0, 10)
    if (b.exam_date && b.exam_date < today) return 'Экзамен прошёл'
    if (b.start_date && b.start_date > today) return 'Запланирован'
    return 'Идёт обучение'
  }
  return { draft: 'Черновик', processing: 'Обработка', archived: 'Архив' }[s] || s
}

async function deleteBatch(b) {
  const ok = await confirm({ message: `Удалить поток ${b.code} «${b.name}»?`, danger: true, confirmText: 'Удалить' })
  if (!ok) return

  const withUsers = b.people_count ? await confirm({
    title: 'Отключить сотрудников?',
    message: 'Отключить учётные записи сотрудников этого потока? Отключатся только те, кто не состоит в других потоках.',
    confirmText: 'Да, отключить',
    cancelText: 'Нет, оставить',
  }) : false

  try {
    await api.delete(`/admin/batches/${b.id}`, { params: { deactivate_users: withUsers } })
    batches.value = batches.value.filter(x => x.id !== b.id)
    toast.success('Поток удалён')
  } catch (e) {
    toast.error(apiErrorMessage(e), 9000)
  }
}
</script>
