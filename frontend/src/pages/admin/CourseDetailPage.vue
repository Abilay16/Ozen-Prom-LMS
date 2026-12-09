<template>
  <div>
    <RouterLink to="/admin/courses" class="text-blue-600 text-sm hover:underline">&larr; Назад к курсам</RouterLink>
    <div class="mt-4 mb-6 flex items-center justify-between">
      <h1 class="text-2xl font-bold">{{ course?.name || 'Загрузка...' }}</h1>
      <span v-if="course" class="text-sm text-gray-500">{{ course.discipline?.name }}</span>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <!-- Materials -->
      <div class="card">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-semibold">Материалы</h2>
          <button @click="materialModal = true" class="text-sm text-blue-600 hover:underline">+ Добавить</button>
        </div>

        <!-- Add material modal -->
        <Modal v-model="materialModal" title="Новый материал" max-width="max-w-md">
          <div class="space-y-3">
            <div>
              <label class="text-sm font-medium text-gray-700">Заголовок</label>
              <input v-model="matForm.title" class="input-field mt-1" />
            </div>
            <div>
              <label class="text-sm font-medium text-gray-700">Тип</label>
              <select v-model="matForm.material_type" class="input-field mt-1">
                <option value="pdf">PDF документ</option>
                <option value="video_url">Видео (URL / YouTube)</option>
                <option value="video_file">Видео (файл)</option>
                <option value="docx">Презентация / Word</option>
                <option value="image">Изображение</option>
                <option value="external_link">Внешняя ссылка</option>
              </select>
            </div>
            <div v-if="matForm.material_type === 'video_url' || matForm.material_type === 'external_link'">
              <label class="text-sm font-medium text-gray-700">{{ matForm.material_type === 'video_url' ? 'URL видео (YouTube, Vimeo...)' : 'URL ссылки' }}</label>
              <input v-model="matForm.url" class="input-field mt-1" placeholder="https://..." />
            </div>
            <div v-else>
              <label class="text-sm font-medium text-gray-700">Файл</label>
              <input ref="matFileInput" type="file" @change="e => matFile = e.target.files[0]" class="input-field mt-1" />
            </div>
          </div>
          <!-- Upload progress -->
          <div v-if="uploading" class="mt-3">
            <div class="flex justify-between text-xs text-gray-500 mb-1">
              <span>Загрузка файла...</span>
              <span>{{ uploadProgress }}%</span>
            </div>
            <div class="w-full bg-gray-200 rounded-full h-2">
              <div class="bg-blue-600 h-2 rounded-full transition-all duration-200" :style="{ width: uploadProgress + '%' }"></div>
            </div>
          </div>
          <template #footer>
            <button @click="uploadMaterial" :disabled="uploading" class="btn-primary disabled:opacity-50 disabled:cursor-not-allowed">
              {{ uploading ? 'Загрузка...' : 'Загрузить' }}
            </button>
            <button @click="materialModal = false" :disabled="uploading" class="btn-secondary disabled:opacity-50">Отмена</button>
          </template>
        </Modal>

        <ul class="space-y-2">
          <li v-for="m in materials" :key="m.id" class="flex items-center justify-between p-2 rounded bg-gray-50">
            <div class="flex items-center gap-2">
              <span>{{ matIcon(m.material_type) }}</span>
              <div>
                <span class="font-medium text-sm">{{ m.title }}</span>
                <span class="ml-2 text-xs text-gray-400">{{ m.material_type }}</span>
              </div>
            </div>
            <button @click="deleteMaterial(m.id)" class="text-red-400 text-xs hover:underline">Удалить</button>
          </li>
          <li v-if="!materials.length" class="text-sm text-gray-400 py-2">Материалы не добавлены</li>
        </ul>
      </div>

      <!-- Tests -->
      <div class="card">
        <div class="flex items-center justify-between mb-3">
          <h2 class="font-semibold">Тесты</h2>
          <button @click="openImport()" class="text-sm text-blue-600 hover:underline">+ Загрузить из Word</button>
        </div>
        <p class="text-xs text-gray-500 mb-3">
          Вариантов может быть несколько («Добыча», «Транспорт»…) и на двух языках — слушатель выбирает перед тестом.
          Попытки общие на курс.
        </p>

        <div v-if="!tests.length" class="text-sm text-gray-400 py-2">Тестов нет. Загрузите файл с вопросами.</div>
        <div v-for="g in testGroups" :key="g.title" class="mb-3">
          <div class="text-sm font-medium text-gray-700 mb-1">{{ g.title || 'Тест курса' }}</div>
          <ul class="space-y-1">
            <li v-for="t in g.tests" :key="t.id"
                class="flex items-center justify-between gap-2 p-2 rounded border text-sm"
                :class="selected?.id === t.id ? 'border-blue-300 bg-blue-50' : 'border-gray-100 bg-gray-50'">
              <button class="flex items-center gap-2 text-left flex-1 min-w-0" @click="selectTest(t.id)">
                <span class="lang-chip">{{ t.language ? t.language.toUpperCase() : '—' }}</span>
                <span class="truncate">{{ t.language_name || 'Язык не указан' }}</span>
                <span class="text-xs text-gray-500 tabular-nums">{{ t.question_count }} вопр. · порог {{ t.pass_score }}%</span>
              </button>
              <div class="flex gap-3 shrink-0 text-xs">
                <button @click="openSettings(t)" class="text-blue-600 hover:underline">Настройки</button>
                <button @click="openImport(t)" class="text-green-700 hover:underline">Заменить</button>
                <button @click="deleteTest(t)" class="text-red-500 hover:underline">Удалить</button>
              </div>
            </li>
          </ul>
        </div>

        <div v-if="importResult" class="mt-2 p-2 rounded text-xs border"
             :class="importResult.warnings.length ? 'bg-yellow-50 border-yellow-200 text-yellow-900' : 'bg-green-50 border-green-200 text-green-900'">
          <div v-for="r in importResult.tests" :key="r.test_id">
            {{ r.title || 'Тест курса' }} · {{ r.language_name || 'без языка' }}: загружено {{ r.imported }}<template v-if="r.skipped">, пропущено {{ r.skipped }}</template>
          </div>
          <details v-if="importResult.warnings.length" class="mt-1">
            <summary class="cursor-pointer">Вопросы с ошибками в файле — {{ importResult.warnings.length }} (не загружены)</summary>
            <div v-for="w in importResult.warnings" :key="w" class="mt-0.5">⚠ {{ w }}</div>
          </details>
        </div>

        <!-- Import modal -->
        <Modal v-model="importModal" :title="importTarget ? 'Заменить вопросы теста' : 'Загрузить тест из Word'" max-width="max-w-md">
          <div class="space-y-3">
            <div v-if="!importTarget">
              <label class="text-sm font-medium text-gray-700">Вариант теста</label>
              <input v-model="importTitle" class="input-field mt-1" list="test-variants" placeholder="например: Добыча (можно пусто)" />
              <datalist id="test-variants">
                <option v-for="g in testGroups" :key="g.title" :value="g.title" />
              </datalist>
              <p class="text-xs text-gray-500 mt-1">
                Вопросы на казахском и русском делятся на два теста этого варианта. Если тест варианта уже есть — его вопросы заменятся.
              </p>
            </div>
            <p v-else class="text-sm text-gray-600">
              {{ importTarget.title || 'Тест курса' }} · {{ importTarget.language_name || 'без языка' }} — все вопросы заменятся вопросами из файла.
            </p>
            <div>
              <label class="text-sm font-medium text-gray-700">Файл .docx, .doc или .rtf</label>
              <input ref="importInput" type="file" accept=".docx,.doc,.rtf" class="input-field mt-1" @change="e => importFile = e.target.files[0]" />
              <p class="text-xs text-gray-500 mt-1">Вопрос — жирным или отдельным пунктом списка, правильный ответ отмечен *.</p>
            </div>
          </div>
          <template #footer>
            <button @click="doImport" :disabled="importing || !importFile" class="btn-primary disabled:opacity-50">
              {{ importing ? 'Загрузка…' : 'Загрузить' }}
            </button>
            <button @click="importModal = false" :disabled="importing" class="btn-secondary">Отмена</button>
          </template>
        </Modal>

        <!-- Settings modal -->
        <Modal v-model="settingsModal" title="Настройки теста" max-width="max-w-md">
          <div class="space-y-3">
            <div>
              <label class="text-sm font-medium text-gray-700">Вариант</label>
              <input v-model="settingsForm.title" class="input-field mt-1" placeholder="пусто — тест курса" />
            </div>
            <div>
              <label class="text-sm font-medium text-gray-700">Язык</label>
              <select v-model="settingsForm.language" class="input-field mt-1">
                <option :value="null">Не указан</option>
                <option value="kk">Қазақша</option>
                <option value="ru">Русский</option>
              </select>
            </div>
            <div class="grid grid-cols-3 gap-2">
              <div>
                <label class="text-sm font-medium text-gray-700">Порог, %</label>
                <input v-model.number="settingsForm.pass_score" type="number" min="1" max="100" class="input-field mt-1" />
              </div>
              <div>
                <label class="text-sm font-medium text-gray-700">Попыток</label>
                <input v-model.number="settingsForm.max_attempts" type="number" min="0" class="input-field mt-1" />
              </div>
              <div>
                <label class="text-sm font-medium text-gray-700">Минут</label>
                <input v-model.number="settingsForm.time_limit_minutes" type="number" min="0" class="input-field mt-1" />
              </div>
            </div>
            <p class="text-xs text-gray-500">Попыток 0 — без ограничения, минут 0 — без таймера.</p>
            <label class="flex items-center gap-2 text-sm">
              <input type="checkbox" v-model="settingsForm.show_correct_answers" /> Показывать правильные ответы в пробном тесте
            </label>
            <label class="flex items-center gap-2 text-sm">
              <input type="checkbox" v-model="settingsForm.applyAll" /> Применить порог, попытки и время ко всем тестам курса
            </label>
          </div>
          <template #footer>
            <button @click="saveSettings" class="btn-primary">Сохранить</button>
            <button @click="settingsModal = false" class="btn-secondary">Отмена</button>
          </template>
        </Modal>

        <!-- Selected test questions -->
        <div v-if="selected" class="mt-4 border-t pt-3">
          <div class="mb-3 flex items-center justify-between">
            <span class="text-sm font-medium">
              {{ selected.title || 'Тест курса' }} · {{ selected.language_name || 'без языка' }} — вопросы ({{ selected.questions?.length || 0 }})
            </span>
            <button @click="questionModal = true" class="text-xs text-blue-600 hover:underline">+ Добавить вопрос</button>
          </div>

          <!-- Add question modal -->
          <Modal v-model="questionModal" title="Новый вопрос">
            <div class="space-y-3">
              <div>
                <label class="text-sm font-medium text-gray-700">Текст вопроса</label>
                <textarea v-model="qForm.text" rows="2" class="input-field mt-1"></textarea>
              </div>
              <div v-for="(opt, i) in qForm.options" :key="i" class="flex gap-2 items-center">
                <input v-model="opt.text" class="input-field flex-1" :placeholder="`Вариант ${i+1}`" />
                <label class="flex items-center gap-1 text-xs whitespace-nowrap">
                  <input type="radio" :name="'correct'" :value="i" v-model="qForm.correctIndex" />
                  Верный
                </label>
                <button v-if="qForm.options.length > 2" @click="qForm.options.splice(i,1); if(qForm.correctIndex>=qForm.options.length) qForm.correctIndex=0" class="text-xs text-red-400 hover:text-red-600">✕</button>
              </div>
              <button @click="qForm.options.push({ text: '', is_correct: false })" class="text-xs text-blue-600 hover:underline">+ Вариант</button>
            </div>
            <template #footer>
              <button @click="addQuestion" class="btn-primary">Добавить</button>
              <button @click="questionModal = false" class="btn-secondary">Отмена</button>
            </template>
          </Modal>

          <!-- Edit question modal -->
          <Modal v-model="editModal" title="Редактировать вопрос">
            <div class="space-y-3">
              <div>
                <label class="text-sm font-medium text-gray-700">Текст вопроса</label>
                <textarea v-model="editForm.text" rows="2" class="input-field mt-1"></textarea>
              </div>
              <div v-for="(opt, i) in editForm.options" :key="i" class="flex gap-2 items-center">
                <input v-model="opt.text" class="input-field flex-1" :placeholder="`Вариант ${i+1}`" />
                <label class="flex items-center gap-1 text-xs whitespace-nowrap">
                  <input type="radio" name="editCorrect" :value="i" v-model="editForm.correctIndex" />
                  Верный
                </label>
                <button v-if="editForm.options.length > 2" @click="editForm.options.splice(i,1); if(editForm.correctIndex>=editForm.options.length) editForm.correctIndex=0" class="text-xs text-red-400 hover:text-red-600">✕</button>
              </div>
              <button @click="editForm.options.push({ text: '' })" class="text-xs text-blue-600 hover:underline">+ Вариант</button>
            </div>
            <template #footer>
              <button @click="saveEdit" class="btn-primary">Сохранить</button>
              <button @click="editModal = false" class="btn-secondary">Отмена</button>
            </template>
          </Modal>

          <ul class="space-y-2 max-h-[70vh] overflow-y-auto pr-1">
            <li v-for="(q, i) in selected.questions" :key="q.id" class="text-sm p-3 bg-gray-50 rounded border border-gray-100">
              <div class="flex justify-between items-start gap-2">
                <span class="font-medium">{{ i+1 }}. {{ q.text }}</span>
                <div class="flex gap-2 shrink-0">
                  <button @click="openEdit(q)" class="text-xs text-blue-400 hover:text-blue-600" title="Редактировать">✏️</button>
                  <button @click="deleteQuestion(q.id)" class="text-xs text-red-400 hover:text-red-600" title="Удалить">✕</button>
                </div>
              </div>
              <img v-if="q.image_url" :src="q.image_url" alt="" class="mt-2 max-h-24 rounded border bg-white" />
              <ul class="mt-1 space-y-0.5 pl-3">
                <li v-for="opt in q.options" :key="opt.id" class="text-xs flex items-center gap-1">
                  <span :class="opt.is_correct ? 'text-green-600 font-bold' : 'text-gray-400'">{{ opt.is_correct ? '✓' : '○' }}</span>
                  <span :class="opt.is_correct ? 'text-green-700' : 'text-gray-500'">{{ opt.text }}</span>
                </li>
              </ul>
            </li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>
<script setup>
import { ref, computed, onMounted } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import api from '@/services/api'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'
import Modal from '@/components/Modal.vue'

const toast = useToast()
const { confirm } = useConfirm()

const route = useRoute()
const courseId = route.params.id

const course = ref(null)
const materials = ref([])
const tests = ref([])
const selected = ref(null)
const materialModal = ref(false)
const questionModal = ref(false)
const matFile = ref(null)
const matFileInput = ref(null)
const uploading = ref(false)
const uploadProgress = ref(0)
const matForm = ref({ title: '', material_type: 'pdf', url: '' })

const MAT_ICONS = {
  pdf: '📄', video_url: '▶️', video_file: '🎬', docx: '📊', image: '🖼️', external_link: '🔗',
}
function matIcon(t) { return MAT_ICONS[t] || '📎' }
const emptyQ = () => ({ text: '', correctIndex: 0, options: [{ text: '' }, { text: '' }, { text: '' }, { text: '' }] })
const qForm = ref(emptyQ())

const editModal = ref(false)
const editingQuestion = ref(null)
const editForm = ref({ text: '', correctIndex: 0, options: [] })

// Тесты по вариантам: «Добыча» → [қазақша, русский]
const testGroups = computed(() => {
  const groups = new Map()
  for (const t of tests.value) {
    const key = t.title || ''
    if (!groups.has(key)) groups.set(key, { title: key, tests: [] })
    groups.get(key).tests.push(t)
  }
  return [...groups.values()]
})

async function loadTests() {
  const { data } = await api.get(`/admin/courses/${courseId}/tests`)
  tests.value = data
  if (selected.value && !data.some(t => t.id === selected.value.id)) selected.value = null
}

async function selectTest(id) {
  const { data } = await api.get(`/admin/tests/${id}`)
  selected.value = data
}

async function reloadSelected() {
  if (selected.value) await selectTest(selected.value.id)
  await loadTests()
}

onMounted(async () => {
  const [c, m] = await Promise.allSettled([
    api.get(`/admin/courses/${courseId}`),
    api.get(`/admin/courses/${courseId}/materials`),
    loadTests(),
  ])
  if (c.status === 'fulfilled') course.value = c.value.data
  if (m.status === 'fulfilled') materials.value = m.value.data
})

// ── Загрузка теста из Word ──
const importModal = ref(false)
const importTarget = ref(null)
const importTitle = ref('')
const importFile = ref(null)
const importInput = ref(null)
const importing = ref(false)
const importResult = ref(null)

function openImport(test = null) {
  importTarget.value = test
  importTitle.value = ''
  importFile.value = null
  if (importInput.value) importInput.value.value = ''
  importModal.value = true
}

async function doImport() {
  if (!importFile.value) return
  const fd = new FormData()
  fd.append('file', importFile.value)
  importing.value = true
  try {
    let data
    if (importTarget.value) {
      ({ data } = await api.post(`/admin/tests/${importTarget.value.id}/import`, fd))
    } else {
      if (importTitle.value.trim()) fd.append('title', importTitle.value.trim())
      ;({ data } = await api.post(`/admin/courses/${courseId}/tests/import`, fd))
    }
    importResult.value = data
    importModal.value = false
    toast.success(`Загружено вопросов: ${data.imported}`)
    await loadTests()
    if (data.tests?.[0]) await selectTest(data.tests[0].test_id)
  } catch (err) {
    toast.error('Ошибка загрузки: ' + apiErrorMessage(err))
  } finally {
    importing.value = false
  }
}

// ── Настройки теста ──
const settingsModal = ref(false)
const settingsForm = ref({})

function openSettings(t) {
  settingsForm.value = {
    id: t.id, title: t.title || '', language: t.language, pass_score: t.pass_score,
    max_attempts: t.max_attempts, time_limit_minutes: t.time_limit_minutes,
    show_correct_answers: t.show_correct_answers, applyAll: false,
  }
  settingsModal.value = true
}

async function saveSettings() {
  const f = settingsForm.value
  const common = {
    pass_score: f.pass_score, max_attempts: f.max_attempts,
    time_limit_minutes: f.time_limit_minutes, show_correct_answers: f.show_correct_answers,
  }
  try {
    await api.patch(`/admin/tests/${f.id}`, { ...common, title: f.title, language: f.language })
    if (f.applyAll) {
      for (const t of tests.value.filter(t => t.id !== f.id)) await api.patch(`/admin/tests/${t.id}`, common)
    }
    settingsModal.value = false
    toast.success('Сохранено')
    await reloadSelected()
  } catch (err) {
    toast.error(apiErrorMessage(err))
  }
}

async function deleteTest(t) {
  const name = `${t.title || 'Тест курса'} · ${t.language_name || 'без языка'}`
  const ok = await confirm({ message: `Удалить тест «${name}» со всеми вопросами?`, danger: true, confirmText: 'Удалить' })
  if (!ok) return
  try {
    await api.delete(`/admin/tests/${t.id}`)
    if (selected.value?.id === t.id) selected.value = null
    await loadTests()
    toast.success('Тест удалён')
  } catch (err) {
    toast.error(apiErrorMessage(err))
  }
}

// ── Вопросы ──
function openEdit(q) {
  editingQuestion.value = q
  editForm.value = {
    text: q.text,
    correctIndex: q.options.findIndex(o => o.is_correct),
    options: q.options.map(o => ({ text: o.text })),
  }
  editModal.value = true
}

function questionPayload(form) {
  if (!form.text.trim()) { toast.error('Введите текст вопроса'); return null }
  const ci = form.correctIndex
  if (form.options.filter(o => o.text.trim()).length < 2) { toast.error('Нужно минимум 2 варианта ответа'); return null }
  if (ci < 0 || ci >= form.options.length || !form.options[ci]?.text.trim()) { toast.error('Выберите верный ответ'); return null }
  return {
    text: form.text.trim(),
    options: form.options
      .map((o, i) => ({ text: o.text.trim(), is_correct: i === ci, sort_order: i }))
      .filter(o => o.text),
  }
}

async function saveEdit() {
  const payload = questionPayload(editForm.value)
  if (!payload) return
  await api.put(`/admin/tests/questions/${editingQuestion.value.id}`, payload)
  editModal.value = false
  await reloadSelected()
}

async function addQuestion() {
  const payload = questionPayload(qForm.value)
  if (!payload) return
  await api.post(`/admin/tests/${selected.value.id}/questions`, payload)
  questionModal.value = false
  qForm.value = emptyQ()
  await reloadSelected()
}

async function deleteQuestion(questionId) {
  const ok = await confirm({ message: 'Удалить вопрос?', danger: true, confirmText: 'Удалить' })
  if (!ok) return
  await api.delete(`/admin/tests/questions/${questionId}`)
  await reloadSelected()
}

async function uploadMaterial() {
  if (!matForm.value.title.trim()) { toast.error('Введите заголовок'); return }
  const needsFile = !['video_url', 'external_link'].includes(matForm.value.material_type)
  if (needsFile && !matFile.value) { toast.error('Выберите файл'); return }
  if (!needsFile && !matForm.value.url.trim()) { toast.error('Введите URL'); return }
  const fd = new FormData()
  fd.append('title', matForm.value.title)
  fd.append('material_type', matForm.value.material_type)
  if (matForm.value.url) fd.append('url', matForm.value.url)
  if (matFile.value) fd.append('file', matFile.value)
  uploading.value = true
  uploadProgress.value = 0
  try {
    await api.post(`/admin/materials/courses/${courseId}`, fd, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (evt) => {
        if (evt.total) uploadProgress.value = Math.round((evt.loaded / evt.total) * 100)
      }
    })
    materialModal.value = false
    matForm.value = { title: '', material_type: 'pdf', url: '' }
    matFile.value = null
    if (matFileInput.value) matFileInput.value.value = ''
    const { data } = await api.get(`/admin/courses/${courseId}/materials`)
    materials.value = data
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    uploading.value = false
    uploadProgress.value = 0
  }
}

async function deleteMaterial(id) {
  const ok = await confirm({ message: 'Удалить материал?', danger: true, confirmText: 'Удалить' })
  if (!ok) return
  await api.delete(`/admin/materials/${id}`)
  const { data } = await api.get(`/admin/courses/${courseId}/materials`)
  materials.value = data
  toast.success('Материал удалён')
}
</script>

<style scoped>
.lang-chip {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 2rem; padding: 0.05rem 0.35rem; border-radius: 0.3rem;
  font-size: 0.7rem; font-weight: 700; letter-spacing: 0.04em;
  background: #e8eef7; color: #1f3a5c;
}
</style>
