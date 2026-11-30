<template>
  <div>
    <div class="flex items-center justify-between mb-6">
      <h1 class="text-2xl font-bold">{{ canEdit ? 'Пользователи' : 'Сотрудники' }}</h1>
      <button v-if="canEdit" @click="openCreate()" class="btn-primary">+ Добавить пользователя</button>
    </div>
    <div class="card">
      <div class="flex gap-4 mb-4">
        <input v-model="search" type="text" placeholder="ФИО, логин или таб. №" class="input-field max-w-xs" />
        <select v-model="statusFilter" class="input-field max-w-[180px]">
          <option value="active">Активные</option>
          <option value="inactive">Неактивные</option>
          <option value="all">Все</option>
        </select>
      </div>
      <RowsSkeleton v-if="loading" />
      <div v-else class="overflow-x-auto">
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b border-gray-200 text-left">
            <th class="py-3 px-2 font-semibold text-gray-600">Фото</th>
            <th class="py-3 px-2 font-semibold text-gray-600">ФИО</th>
            <th class="py-3 px-2 font-semibold text-gray-600 whitespace-nowrap">Таб. №</th>
            <th class="py-3 px-2 font-semibold text-gray-600">Логин</th>
            <th v-if="canEdit" class="py-3 px-2 font-semibold text-gray-600">Пароль</th>
            <th class="py-3 px-2 font-semibold text-gray-600">Должность</th>
            <th class="py-3 px-2 font-semibold text-gray-600">Организация</th>
            <th class="py-3 px-2 font-semibold text-gray-600">Статус</th>
            <th v-if="canEdit" class="py-3 px-2 font-semibold text-gray-600"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id" class="border-b border-gray-100 hover:bg-gray-50">
            <td class="py-3 px-2">
              <div class="w-9 h-9 rounded-full overflow-hidden bg-gray-100 flex items-center justify-center">
                <img v-if="u.photo_url" :src="u.photo_url" loading="lazy" decoding="async" width="36" height="36" class="w-full h-full object-cover" alt="" />
                <UserRound v-else :size="18" class="text-gray-400" aria-hidden="true" />
              </div>
            </td>
            <td class="py-3 px-2">{{ u.full_name }}</td>
            <td class="py-3 px-2 tabular-nums text-gray-600">{{ u.personnel_number || '—' }}</td>
            <td class="py-3 px-2 font-mono text-gray-500">{{ u.login }}</td>
            <td v-if="canEdit" class="py-3 px-2">
              <span v-if="u.plain_password" class="font-mono text-gray-700">{{ u.plain_password }}</span>
              <span v-else class="text-gray-300 text-xs italic">не задан</span>
            </td>
            <td class="py-3 px-2 text-gray-500">{{ u.position_raw || '—' }}</td>
            <td class="py-3 px-2 text-gray-500">{{ orgName(u.organization_id) }}</td>
            <td class="py-3 px-2">
              <Badge :variant="u.is_active ? 'passed' : 'failed'">
                {{ u.is_active ? 'Активен' : 'Неактивен' }}
              </Badge>
            </td>
            <td v-if="canEdit" class="py-3 px-2">
              <button @click="openEdit(u)" class="text-xs text-blue-600 hover:underline">Изменить</button>
              <button v-if="!u.is_active" @click="reactivateUser(u)" class="text-xs text-green-600 hover:underline ml-2">Активировать</button>
              <button @click="deleteUser(u)" class="text-xs text-red-400 hover:text-red-600 hover:underline ml-2">Удалить навсегда</button>
            </td>
          </tr>
          <tr v-if="!users.length">
            <td colspan="9" class="text-center text-gray-400 py-10">
              {{ search ? 'Никого не найдено по этому запросу.' : (canEdit ? 'Нет пользователей. Добавьте первого.' : 'Сотрудников пока нет.') }}
            </td>
          </tr>
        </tbody>
      </table>
      <LoadMore :shown="users.length" :total="list.total.value" :loading="list.loadingMore.value" @more="list.loadMore()" />
      </div>
    </div>

    <!-- Create / Edit modal -->
    <Modal v-model="modal" :title="editing ? 'Изменить пользователя' : 'Новый пользователь'">
      <div class="space-y-4">
        <!-- Photo upload (edit only) -->
        <div v-if="editing" class="flex items-center gap-4">
          <div class="w-16 h-16 rounded-full overflow-hidden bg-gray-100 flex items-center justify-center shrink-0">
            <img v-if="editing.photo_url" :src="editing.photo_url + '?t=' + photoTs" class="w-full h-full object-cover" alt="Фото" />
            <UserRound v-else :size="30" class="text-gray-400" aria-hidden="true" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700 block mb-1">Фото пользователя</label>
            <input type="file" accept="image/jpeg,image/png,image/webp" @change="handlePhotoFile" class="text-sm text-gray-600" />
            <p v-if="photoError" class="text-xs text-red-500 mt-1">{{ photoError }}</p>
          </div>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div class="sm:col-span-2">
            <label class="text-sm font-medium text-gray-700">ФИО <span class="text-red-400">*</span></label>
            <input v-model="form.full_name" class="input-field mt-1" placeholder="Иванов Иван Иванович" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700">Логин</label>
            <input v-model="form.login" class="input-field mt-1 font-mono" :placeholder="editing ? editing.login : 'авто'" :disabled="!!editing" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700">{{ editing ? 'Новый пароль' : 'Пароль' }}</label>
            <input v-model="form.new_password" class="input-field mt-1 font-mono" :placeholder="editing ? 'оставьте пустым' : 'авто'" />
            <p v-if="editing && form.current_password" class="text-xs text-gray-400 mt-1">Текущий: <span class="font-mono font-semibold">{{ form.current_password }}</span></p>
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700">Должность</label>
            <input v-model="form.position_raw" class="input-field mt-1" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700">Образование</label>
            <select v-model="form.education" class="input-field mt-1">
              <option value="">— не указано —</option>
              <option value="высшее">Высшее</option>
              <option value="среднее">Среднее</option>
              <option value="среднее специальное">Среднее специальное</option>
            </select>
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700">{{ appConfig.org_auto_create ? 'Организация' : 'ПСП' }}</label>
            <input v-model="form.organization_name" list="orgs-datalist" class="input-field mt-1" placeholder="Начните вводить…" autocomplete="off" />
            <datalist id="orgs-datalist">
              <option v-for="o in orgs" :key="o.id" :value="o.name" />
            </datalist>
          </div>
          <div v-if="editing || form.role === 'learner'">
            <label class="text-sm font-medium text-gray-700" for="u-pn">Табельный №</label>
            <input id="u-pn" v-model="form.personnel_number" class="input-field mt-1" inputmode="numeric" />
            <p class="text-xs text-gray-400 mt-1">Уникален внутри организации.</p>
          </div>
          <div v-if="!editing">
            <label class="text-sm font-medium text-gray-700">Роль</label>
            <select v-model="form.role" class="input-field mt-1">
              <option value="learner">Обучаемый (слушатель)</option>
              <option value="admin">Администратор</option>
              <option value="admin_commission">Администратор + член комиссии</option>
              <option value="commission">Только член комиссии (подпись протоколов)</option>
              <option value="org_viewer">Просмотр по организации (только чтение)</option>
            </select>
          </div>
          <div v-if="!editing && form.role === 'org_viewer'" class="sm:col-span-2">
            <label class="text-sm font-medium text-gray-700">Организация <span class="text-red-400">*</span></label>
            <select v-model="form.org_viewer_organization_id" class="input-field mt-1">
              <option value="">— выберите организацию —</option>
              <option v-for="o in orgs" :key="o.id" :value="o.id">{{ o.name }}</option>
            </select>
            <p class="text-xs text-gray-400 mt-1">Этот аккаунт увидит только сотрудников, потоки, протоколы, удостоверения и прогресс выбранной организации. Без права создавать/редактировать.</p>
          </div>
        </div>
        <div class="flex items-center gap-2">
          <input type="checkbox" v-model="form.is_active" id="is_active" />
          <label for="is_active" class="text-sm text-gray-700">Активен</label>
        </div>
      </div>
      <template #footer>
        <button @click="save" :disabled="saving || !form.full_name" class="btn-primary flex-1">
          {{ saving ? 'Сохраняю...' : 'Сохранить' }}
        </button>
        <button @click="modal = false" class="btn-secondary flex-1">Отмена</button>
      </template>
    </Modal>
  </div>
</template>

<script setup>
import { ref, onMounted, watch } from 'vue'
import api from '@/services/api'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import Modal from '@/components/Modal.vue'
import Badge from '@/components/Badge.vue'
import { useConfirm } from '@/composables/useConfirm'
import RowsSkeleton from '@/components/RowsSkeleton.vue'
import { useRole } from '@/composables/useRole'
import { usePagedList } from '@/composables/usePagedList'
import LoadMore from '@/components/LoadMore.vue'
import { UserRound } from 'lucide-vue-next'
import { appConfig } from '@/services/appConfig'

const toast = useToast()
const { canEdit } = useRole()
const { confirm } = useConfirm()

const orgs = ref([])
const search = ref('')
const statusFilter = ref('active')
let debounceTimer = null

const list = usePagedList('/admin/users', () => ({
  search: search.value.trim(),
  is_active: statusFilter.value === 'all' ? undefined : statusFilter.value === 'active',
}))
const users = list.items
const loading = list.loading
const modal = ref(false)
const saving = ref(false)
const editing = ref(null)
const form = ref({})
const photoError = ref('')
const photoTs = ref(Date.now())  // cache-bust after upload

function orgName(id) {
  if (!id) return '—'
  return orgs.value.find(o => o.id === id)?.name || '—'
}

async function loadOrgs() {
  try {
    orgs.value = (await api.get('/admin/organizations')).data
  } catch (e) {
    toast.error(apiErrorMessage(e))
  }
}

function load() {
  return list.reload()
}

function openCreate() {
  editing.value = null
  form.value = { full_name: '', login: '', new_password: '', position_raw: '', education: '', organization_name: '', personnel_number: '', role: 'learner', org_viewer_organization_id: '', is_active: true }
  modal.value = true
}

function openEdit(u) {
  editing.value = u
  form.value = {
    full_name: u.full_name,
    position_raw: u.position_raw || '',
    education: u.education || '',
    organization_name: orgName(u.organization_id) !== '—' ? orgName(u.organization_id) : '',
    personnel_number: u.personnel_number || '',
    is_active: u.is_active,
    new_password: '',
    current_password: u.plain_password || '',
    login: u.login,
    role: 'learner',
  }
  modal.value = true
}

async function save() {
  if (!editing.value && form.value.role === 'org_viewer' && !form.value.org_viewer_organization_id) {
    toast.error('Выберите организацию для аккаунта просмотра')
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      // Update existing learner
      const payload = {
        full_name: form.value.full_name,
        position_raw: form.value.position_raw,
        education: form.value.education,
        is_active: form.value.is_active,
        personnel_number: form.value.personnel_number || '',
      }
      if (form.value.organization_name) payload.organization_name = form.value.organization_name
      if (form.value.new_password) payload.new_password = form.value.new_password
      const { data } = await api.patch(`/admin/users/${editing.value.id}`, payload)
      const idx = users.value.findIndex(u => u.id === editing.value.id)
      if (idx !== -1) {
        users.value[idx] = { ...users.value[idx], ...data }
        if (form.value.new_password) users.value[idx].plain_password = form.value.new_password
      }
    } else if (form.value.role === 'learner') {
      // Create learner
      const payload = { full_name: form.value.full_name }
      if (form.value.login) payload.login = form.value.login
      if (form.value.new_password) payload.password = form.value.new_password
      if (form.value.position_raw) payload.position_raw = form.value.position_raw
      if (form.value.education) payload.education = form.value.education
      if (form.value.organization_name) payload.organization_name = form.value.organization_name
      if (form.value.personnel_number) payload.personnel_number = form.value.personnel_number
      const { data } = await api.post('/admin/users', payload)
      users.value.unshift(data)
      list.total.value++
    } else {
      // Create admin / commission member / org viewer
      const payload = {
        full_name: form.value.full_name,
        login: form.value.login || undefined,
        password: form.value.new_password || undefined,
        position_title: form.value.position_raw || undefined,
        is_commission_eligible: form.value.role === 'commission' || form.value.role === 'admin_commission',
        is_superadmin: form.value.role === 'admin_commission',
        is_org_viewer: form.value.role === 'org_viewer',
        organization_id: form.value.role === 'org_viewer' ? form.value.org_viewer_organization_id : undefined,
      }
      const { data } = await api.post('/admin/admin-users', payload)
      // Сгенерированный пароль сервер отдаёт один раз — показываем, пока есть время записать.
      toast.success(
        `Аккаунт создан. Логин: ${data.login}` + (data.generated_password ? `, пароль: ${data.generated_password}` : ''),
        30000,
      )
    }
    modal.value = false
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally { saving.value = false }
}

onMounted(() => { load(); loadOrgs() })
// Раньше каждая буква в поиске запускала свой запрос без отмены предыдущего.
watch(search, () => {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(load, 300)
})
watch(statusFilter, load)

async function handlePhotoFile(event) {
  const file = event.target.files?.[0]
  if (!file || !editing.value) return
  photoError.value = ''
  if (file.size > 5 * 1024 * 1024) {
    photoError.value = 'Файл слишком большой (макс. 5 МБ)'
    return
  }
  const fd = new FormData()
  fd.append('photo', file)
  try {
    const { data } = await api.post(`/admin/users/${editing.value.id}/photo`, fd, {
      headers: { 'Content-Type': 'multipart/form-data' }
    })
    // Update local user record and force re-render
    const idx = users.value.findIndex(u => u.id === editing.value.id)
    if (idx !== -1) users.value[idx].photo_url = data.photo_url
    editing.value.photo_url = data.photo_url
    photoTs.value = Date.now()
  } catch (e) {
    photoError.value = 'Ошибка загрузки: ' + apiErrorMessage(e)
  }
}

async function deleteUser(u) {
  const ok = await confirm({
    message: `Удалить пользователя «${u.full_name}» навсегда? Логин, пароль и назначенные курсы будут стёрты безвозвратно. Уже выданные удостоверения и протоколы сохранятся.`,
    danger: true,
    confirmText: 'Удалить навсегда',
  })
  if (!ok) return
  try {
    await api.delete(`/admin/users/${u.id}`)
    await load()
    toast.success('Пользователь удалён')
  } catch (e) {
    toast.error(apiErrorMessage(e))
  }
}

async function reactivateUser(u) {
  try {
    await api.patch(`/admin/users/${u.id}`, { is_active: true })
    await load()
    toast.success('Пользователь снова активен')
  } catch (e) {
    toast.error(apiErrorMessage(e))
  }
}
</script>
