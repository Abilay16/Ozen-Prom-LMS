<template>
  <div>
    <div class="flex items-center justify-between mb-6">
      <h1 class="text-2xl font-bold">Состав комиссии</h1>
    </div>

    <p class="text-sm text-gray-500 mb-4">
      Отметьте сотрудников, которые могут входить в экзаменационную комиссию, и укажите их должности для протоколов.
      В новый протокол подставляется состав последнего протокола того же вида; если такого ещё нет —
      все отмеченные «В комиссии» (председатель по умолчанию — председателем). В самом протоколе состав можно менять.
    </p>

    <div v-if="isCommission" class="bg-blue-50 border border-blue-200 text-blue-800 rounded-lg px-4 py-2 text-sm mb-4">
      ℹ️ Вы просматриваете состав комиссии в режиме чтения.
    </div>

    <RowsSkeleton v-if="loading" />

    <div v-else class="card overflow-x-auto">
      <table class="w-full text-sm">
        <thead class="bg-brand-dark text-white">
          <tr>
            <th class="text-left px-4 py-3">ФИО</th>
            <th class="text-left px-4 py-3">Логин</th>
            <th class="text-left px-4 py-3">Права</th>
            <th class="text-left px-4 py-3 min-w-[260px]">Должность для протоколов</th>
            <th class="text-center px-4 py-3">В комиссии</th>
            <th class="text-center px-4 py-3">Председатель по умолчанию</th>
            <th v-if="!isCommission" class="px-4 py-3"><span class="sr-only">Действия</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id" class="border-b hover:bg-gray-50">
            <td class="px-4 py-3 font-medium">{{ u.full_name }}</td>
            <td class="px-4 py-3 text-gray-500">{{ u.login }}</td>
            <td class="px-4 py-3 text-xs text-gray-600 whitespace-nowrap">{{ rightsLabel(u) }}</td>
            <td class="px-4 py-3">
              <input
                v-model="u._positionDraft"
                class="input-field text-sm"
                placeholder="Председатель / Член комиссии..."
                :disabled="isCommission"
                @blur="!isCommission && savePositionTitle(u)"
                @keydown.enter.prevent="!isCommission && savePositionTitle(u)"
              />
            </td>
            <td class="px-4 py-3 text-center">
              <input
                type="checkbox"
                :checked="u.is_commission_eligible"
                class="w-4 h-4"
                :class="isCommission ? 'cursor-default opacity-60' : 'cursor-pointer'"
                :disabled="isCommission"
                @change="!isCommission && toggleEligible(u)"
              />
            </td>
            <td class="px-4 py-3 text-center">
              <input
                type="radio"
                name="default_chair"
                :checked="u.is_default_chair"
                class="w-4 h-4"
                :class="isCommission ? 'cursor-default opacity-60' : 'cursor-pointer'"
                :disabled="isCommission"
                @change="!isCommission && setDefaultChair(u)"
              />
            </td>
            <td v-if="!isCommission" class="px-4 py-3 text-right">
              <button v-if="u.id !== myId" class="text-xs text-red-600 hover:underline whitespace-nowrap" @click="deactivate(u)">Отключить вход</button>
            </td>
          </tr>
          <tr v-if="!users.length">
            <td colspan="7" class="text-center text-gray-400 py-8">Нет пользователей</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { useRole } from '@/composables/useRole'
import { ref, onMounted } from 'vue'
import api from '@/services/api'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import RowsSkeleton from '@/components/RowsSkeleton.vue'
import { useConfirm } from '@/composables/useConfirm'
import { useAuthStore } from '@/stores/auth'

const toast = useToast()
const { confirm } = useConfirm()
const myId = useAuthStore().userId
const { isCommission } = useRole()
const users = ref([])
const loading = ref(true)

onMounted(async () => {
  try {
    const { data } = await api.get('/admin/admin-users')
    users.value = data.map(u => ({ ...u, _positionDraft: u.position_title || '' }))
  } catch (e) {
    toast.error(apiErrorMessage(e, 'Ошибка загрузки'))
  } finally {
    loading.value = false
  }
})

async function patch(u, payload) {
  try {
    const { data } = await api.patch(`/admin/admin-users/${u.id}`, payload)
    Object.assign(u, data, { _positionDraft: data.position_title || '' })
    toast.success('Сохранено')
  } catch (e) {
    toast.error(apiErrorMessage(e, 'Ошибка сохранения'))
  }
}

// Флаг «в комиссии» без прав администратора — аккаунт только для подписи.
function rightsLabel(u) {
  if (u.is_org_viewer) return 'Просмотр по организации'
  if (u.is_commission_eligible && !u.is_superadmin) return 'Только подпись'
  return 'Администратор'
}

async function deactivate(u) {
  const ok = await confirm({
    message: `Отключить вход для «${u.full_name}»? Подписанные им протоколы останутся.`,
    confirmText: 'Отключить',
  })
  if (!ok) return
  try {
    await api.patch(`/admin/admin-users/${u.id}`, { is_active: false })
    users.value = users.value.filter(x => x.id !== u.id)
    toast.success('Вход отключён')
  } catch (e) {
    toast.error(apiErrorMessage(e, 'Не удалось отключить'))
  }
}

async function toggleEligible(u) {
  await patch(u, { is_commission_eligible: !u.is_commission_eligible })
}

async function setDefaultChair(u) {
  await patch(u, { is_default_chair: true })
  users.value.forEach(x => { x.is_default_chair = x.id === u.id })
}

async function savePositionTitle(u) {
  const title = u._positionDraft.trim() || null
  if (title === (u.position_title || null)) return
  await patch(u, { position_title: title })
}
</script>
