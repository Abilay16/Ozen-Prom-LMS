<template>
  <div>
    <div class="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 class="text-2xl font-bold">Сотрудники ӨМГ</h1>
        <p class="text-sm text-gray-500 mt-1 max-w-2xl">
          Список работающих берётся из ASBR каждую ночь в {{ String(st?.sync_hour ?? 3).padStart(2, '0') }}:00.
          Переводы, увольнения и новые сотрудники появляются здесь сами — вносить вручную ничего не нужно.
        </p>
      </div>
      <button v-if="canEdit" @click="syncNow" :disabled="syncing" class="btn-primary disabled:opacity-50 flex items-center gap-2">
        <RefreshCw :size="16" :class="{ 'animate-spin': syncing }" aria-hidden="true" />
        {{ syncing ? 'Синхронизация…' : 'Синхронизировать сейчас' }}
      </button>
    </div>

    <RowsSkeleton v-if="!st" />

    <template v-else>
      <!-- Сводка -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        <div class="card py-3">
          <div class="text-xs text-gray-500">Последняя синхронизация</div>
          <div v-if="st.last" class="mt-1 flex items-center gap-2">
            <span class="dot" :class="st.last.status === 'ok' ? 'dot--ok' : 'dot--bad'" aria-hidden="true"></span>
            <span class="font-semibold">{{ when(st.last.started_at) }}</span>
          </div>
          <div v-else class="mt-1 font-semibold text-gray-400">ещё не было</div>
          <div v-if="st.last?.status === 'failed'" class="text-xs text-red-600 mt-1">не удалась</div>
        </div>
        <div class="card py-3">
          <div class="text-xs text-gray-500">Работающих в справочнике</div>
          <div class="mt-1 text-2xl font-bold tabular-nums">{{ fmt(st.employees) }}</div>
        </div>
        <div class="card py-3">
          <div class="text-xs text-gray-500">С учётной записью</div>
          <div class="mt-1 text-2xl font-bold tabular-nums">{{ fmt(st.accounts) }}</div>
        </div>
        <div class="card py-3" :class="{ 'ring-2 ring-amber-300': st.review }">
          <div class="text-xs text-gray-500">Решить вручную</div>
          <div class="mt-1 text-2xl font-bold tabular-nums" :class="st.review ? 'text-amber-700' : 'text-gray-400'">{{ st.review }}</div>
        </div>
      </div>

      <!-- Ошибка последнего запуска -->
      <div v-if="st.last?.status === 'failed'" class="card mb-4 border border-red-200 bg-red-50 text-sm text-red-800">
        <div class="font-semibold mb-1">Синхронизация {{ when(st.last.started_at) }} не прошла — данные не менялись</div>
        {{ st.last.error }}
        <div v-if="st.last_ok" class="text-red-700/80 mt-1">Последняя успешная: {{ when(st.last_ok.started_at) }}</div>
      </div>

      <!-- Отчёт последнего успешного -->
      <div v-if="report" class="card mb-4">
        <h2 class="font-semibold mb-3">Что изменилось при последней синхронизации</h2>
        <div class="flex flex-wrap gap-2 mb-3 text-sm">
          <span class="chip">новых в ASBR: <b>{{ report.stats.new }}</b></span>
          <span class="chip">ушли из списка: <b>{{ report.stats.gone }}</b></span>
          <span class="chip chip--ok">перевод узнан: <b>{{ report.stats.relinked }}</b></span>
          <span class="chip">сменили ПСП/таб. №: <b>{{ report.stats.moved }}</b></span>
          <span class="chip chip--muted">вход отключён: <b>{{ report.stats.deactivated }}</b></span>
          <span class="chip chip--ok">вход включён снова: <b>{{ report.stats.reactivated }}</b></span>
        </div>
        <div v-if="!reportRows.length" class="text-sm text-gray-400">С учётными записями ничего не произошло.</div>
        <div v-else class="overflow-x-auto">
          <table class="w-full text-sm">
            <thead class="text-left text-xs text-gray-500 border-b">
              <tr><th class="py-2 pr-3">Сотрудник</th><th class="py-2 pr-3">Что</th><th class="py-2 pr-3">Было → стало</th><th class="py-2">Логин</th></tr>
            </thead>
            <tbody class="divide-y">
              <tr v-for="r in reportRows" :key="r.kind + r.user_id">
                <td class="py-2 pr-3 font-medium">{{ r.full_name }}</td>
                <td class="py-2 pr-3"><span class="chip" :class="r.cls">{{ r.label }}</span></td>
                <td class="py-2 pr-3 text-gray-600">{{ r.change }}</td>
                <td class="py-2 font-mono text-xs">{{ r.login }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Решить вручную -->
      <div v-if="review.length" class="card mb-4">
        <h2 class="font-semibold mb-1">Решить вручную</h2>
        <p class="text-sm text-gray-500 mb-3">
          Запись сотрудника в ASBR удалена, а работающих с тем же ФИО несколько. Выберите, кто из них — этот человек
          (учётная запись, удостоверения и история перейдут к нему), или отметьте, что он уволен.
        </p>
        <div class="space-y-3">
          <div v-for="it in review" :key="it.user_id" class="border border-gray-200 rounded p-3">
            <div class="flex flex-wrap justify-between gap-2 mb-2">
              <div>
                <span class="font-semibold">{{ it.full_name }}</span>
                <span class="ml-2 font-mono text-xs text-gray-500">{{ it.login }}</span>
              </div>
              <div class="text-xs text-gray-500">
                был: {{ [it.was.organization, it.was.employee_number && `таб. № ${it.was.employee_number}`, it.was.department].filter(Boolean).join(' · ') }}
                · пропал {{ day(it.was.gone_at) }}
              </div>
            </div>
            <div class="divide-y border-t">
              <div v-for="c in it.candidates" :key="c.employee_id" class="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span>{{ [c.organization, `таб. № ${c.employee_number}`, c.department, c.position].filter(Boolean).join(' · ') }}</span>
                <button v-if="canEdit" @click="decide(it, c.employee_id)" :disabled="deciding" class="btn-secondary text-xs">Это он</button>
              </div>
            </div>
            <button v-if="canEdit" @click="decide(it, null)" :disabled="deciding" class="mt-1 text-xs text-gray-500 hover:text-red-600 hover:underline">
              Никто из них — уволен, отключить вход
            </button>
          </div>
        </div>
      </div>

      <!-- ПСП -->
      <div class="card overflow-x-auto mb-4">
        <h2 class="font-semibold mb-1">ПСП</h2>
        <p class="text-sm text-gray-500 mb-3">
          Загружаются только эти организации — подрядчики и ТОО не входят. Код — начало логина
          (<span class="font-mono">ngdu1-1812</span>). Новый код действует для новых учётных записей
          и после переводов; уже выданные логины не меняются.
        </p>
        <table class="w-full text-sm">
          <thead class="text-left text-xs text-gray-500 border-b">
            <tr><th class="py-2 pr-3">ПСП</th><th class="py-2 pr-3">Код логина</th><th class="py-2 pr-3 text-right">Работающих</th><th class="py-2 text-right">С учётной записью</th></tr>
          </thead>
          <tbody class="divide-y">
            <tr v-for="o in st.organizations" :key="o.id">
              <td class="py-2 pr-3 font-medium">{{ o.name }}</td>
              <td class="py-2 pr-3">
                <input v-if="canEdit" :value="o.login_code" @change="saveCode(o, $event)" class="input-field py-1 w-28 font-mono text-sm" :aria-label="`Код логина ${o.name}`" />
                <span v-else class="font-mono">{{ o.login_code }}</span>
              </td>
              <td class="py-2 pr-3 text-right tabular-nums">{{ fmt(o.employees) }}</td>
              <td class="py-2 text-right tabular-nums">{{ fmt(o.accounts) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Журнал -->
      <details class="card text-sm">
        <summary class="cursor-pointer font-semibold">Журнал запусков</summary>
        <table class="w-full mt-3">
          <tbody class="divide-y">
            <tr v-for="r in st.runs" :key="r.id">
              <td class="py-1.5 pr-3 whitespace-nowrap">{{ when(r.started_at) }}</td>
              <td class="py-1.5 pr-3 text-gray-500">{{ r.trigger === 'auto' ? 'ночная' : 'вручную' }}</td>
              <td class="py-1.5 pr-3">
                <span :class="r.status === 'ok' ? 'text-green-700' : 'text-red-600'">{{ r.status === 'ok' ? 'успешно' : 'ошибка' }}</span>
              </td>
              <td class="py-1.5 text-gray-500">
                <template v-if="r.stats">{{ fmt(r.stats.fetched) }} работающих · новых {{ r.stats.new }} · ушли {{ r.stats.gone }}</template>
                <template v-else>{{ r.error }}</template>
              </td>
            </tr>
          </tbody>
        </table>
      </details>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import api from '@/services/api'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import { useRole } from '@/composables/useRole'
import RowsSkeleton from '@/components/RowsSkeleton.vue'

const toast = useToast()
const { canEdit } = useRole()
const st = ref(null)
const review = ref([])
const syncing = ref(false)
const deciding = ref(false)

const fmt = n => (n ?? 0).toLocaleString('ru-RU')
const when = iso => iso ? new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
const day = iso => iso ? new Date(iso).toLocaleDateString('ru-RU') : ''

const report = computed(() => {
  const r = st.value?.last?.status === 'ok' ? st.value.last : null
  return r?.stats ? r : null
})
const reportRows = computed(() => {
  const rep = report.value?.report || {}
  const rows = []
  for (const r of rep.relinked || []) rows.push({ ...r, kind: 'rel', label: 'перевод', cls: 'chip--ok', change: `${r.from} → ${r.to}` })
  for (const r of rep.moved || []) rows.push({ ...r, kind: 'mov', label: 'сменил ПСП/таб. №', cls: '', change: `${r.from} → ${r.to}` })
  for (const r of rep.reactivated || []) rows.push({ ...r, kind: 'rea', label: 'вернулся', cls: 'chip--ok', change: '' })
  for (const r of rep.deactivated || []) rows.push({ ...r, kind: 'dea', label: 'вход отключён', cls: 'chip--muted', change: `${r.was} → нет в ASBR`, login: '' })
  return rows
})

async function load() {
  try {
    const [s, r] = await Promise.all([api.get('/admin/asbr/status'), api.get('/admin/asbr/review')])
    st.value = s.data
    review.value = r.data
  } catch (e) {
    toast.error(apiErrorMessage(e))
  }
}

async function syncNow() {
  syncing.value = true
  try {
    const { data } = await api.post('/admin/asbr/sync')
    if (data.status === 'ok') toast.success(`Готово: ${fmt(data.stats.fetched)} работающих, новых ${data.stats.new}`)
    else toast.error(data.error)
    await load()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    syncing.value = false
  }
}

async function decide(it, employeeId) {
  deciding.value = true
  try {
    const { data } = await api.post(`/admin/asbr/review/${it.user_id}`, { employee_id: employeeId })
    toast.success(employeeId ? `${it.full_name}: учётная запись перенесена, логин ${data.login}` : `${it.full_name}: вход отключён`)
    await load()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    deciding.value = false
  }
}

async function saveCode(o, ev) {
  const code = ev.target.value.trim().toLowerCase()
  if (code === o.login_code) return
  try {
    await api.patch(`/admin/asbr/organizations/${o.id}`, { login_code: code })
    o.login_code = code
    toast.success(`${o.name}: код ${code}`)
  } catch (e) {
    ev.target.value = o.login_code
    toast.error(apiErrorMessage(e))
  }
}

onMounted(load)
</script>

<style scoped>
.dot { width: .55rem; height: .55rem; border-radius: 9999px; display: inline-block; }
.dot--ok { background: #16a34a; }
.dot--bad { background: #dc2626; }
.chip { display: inline-flex; gap: .25rem; align-items: center; padding: .15rem .55rem; border-radius: 9999px;
        background: #f1f5f9; color: #334155; font-size: .8rem; white-space: nowrap; }
.chip--ok { background: #ecfdf5; color: #065f46; }
.chip--muted { background: #f5f5f4; color: #78716c; }
</style>
