<template>
  <div v-if="!pageReady" class="max-w-3xl">
    <RowsSkeleton :rows="6" />
  </div>
  <div v-else>
    <!-- Header -->
    <div class="flex items-center gap-3 mb-6">
      <button @click="goBack" class="text-gray-500 hover:text-gray-700">← Назад</button>
      <h1 class="text-2xl font-bold text-gray-800 flex-1">
        {{ isNew ? 'Новый протокол' : `Протокол № ${form.protocol_number}` }}
      </h1>
      <Badge v-if="!isNew" :variant="statusVariant(protocol?.status)">{{ statusLabel(protocol?.status) }}</Badge>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <!-- Left: main form -->
      <div class="lg:col-span-2 space-y-4">

        <!-- Lock notice for non-draft protocols -->
        <div v-if="!isNew && !isDraft" class="bg-amber-50 border border-amber-300 text-amber-800 rounded-lg px-4 py-2 text-sm">
          ⚠ Протокол {{ protocol.status === 'archived' ? 'архивирован' : 'отправлен на подпись или уже подписан' }} — редактирование заблокировано.
        </div>

        <!-- Basic info card -->
        <div class="bg-white rounded-xl shadow-sm p-5">
          <h2 class="font-semibold text-gray-700 mb-4">Основная информация</h2>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-xs text-gray-500 mb-1">Тип проверки знаний *</label>
              <select v-model="form.training_type_id" @change="applyTrainingTypeDefaults" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-500">
                <option value="">— выберите —</option>
                <option v-for="tt in selectableTrainingTypes" :key="tt.id" :value="tt.id">{{ tt.name_short }} — {{ tt.name_ru }}</option>
              </select>
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Поток обучения</label>
              <select v-model="form.batch_id" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-500">
                <option value="">— выберите —</option>
                <option v-for="b in batches" :key="b.id" :value="b.id">{{ b.code }} · {{ b.name }}</option>
              </select>
            </div>
            <div v-if="batchDisciplines.length > 1 || form.discipline_id" class="sm:col-span-2">
              <label class="block text-xs text-gray-500 mb-1" for="pd-disc">Дисциплина потока</label>
              <select id="pd-disc" v-model="form.discipline_id" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-500">
                <option value="">Все дисциплины потока</option>
                <option v-for="d in batchDisciplines" :key="d.id" :value="d.id">{{ d.name }}</option>
              </select>
              <p class="text-xs text-gray-400 mt-1">
                «Импорт из потока» возьмёт только сдавших эту дисциплину.
                <template v-if="isGpmSelected"> Курс ГПМ: в протоколе — только Правила для грузоподъёмных механизмов, в удостоверении — «ГПМ (Грузоподъемные механизмы)».</template>
              </p>
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Номер протокола *</label>
              <input v-model="form.protocol_number" type="text" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" placeholder="Напр. №b62" />
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Дата экзамена *</label>
              <input v-model="form.exam_date" type="date" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" />
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Номер приказа</label>
              <input v-model="form.order_number" type="text" :disabled="!isDraft" list="pd-order-hints" autocomplete="off"
                     class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" placeholder="Напр. 05/пп" />
              <datalist id="pd-order-hints">
                <option v-for="o in orderHints" :key="`${o.order_number}|${o.order_date}`" :value="o.order_number">
                  {{ o.order_date ? `от ${formatDate(o.order_date)}` : '' }}
                </option>
              </datalist>
              <p v-if="isDraft && orderHints.length" class="text-xs text-gray-400 mt-1">Прежние приказы — в подсказках при вводе.</p>
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Дата приказа</label>
              <input v-model="form.order_date" type="date" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" />
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Удостоверения подписывает</label>
              <input v-model="form.cert_signer_name" type="text" :disabled="!isDraft" list="pd-signer-hints" autocomplete="off" @change="onSignerPicked"
                     class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50"
                     :placeholder="isNew ? 'как в прошлом протоколе' : 'ФИО, напр. Аяпбергенов А.А.'" />
              <datalist id="pd-signer-hints">
                <option v-for="o in signerHints" :key="`${o.name}|${o.title}`" :value="o.name">{{ o.title || '' }}</option>
              </datalist>
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Должность подписывающего</label>
              <input v-model="form.cert_signer_title" type="text" :disabled="!isDraft"
                     class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50"
                     placeholder="Руководитель учебного центра / и.о. …" />
            </div>
            <div v-if="selectedTrainingType?.code !== 'biot'" class="sm:col-span-2">
              <label class="block text-xs text-gray-500 mb-1">Основание (ст. закона)</label>
              <input v-model="form.legal_basis" type="text" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" placeholder='Напр. "на основании ст 79 РК «О Гражданской защите»"' />
            </div>
            <div class="sm:col-span-2">
              <label class="block text-xs text-gray-500 mb-1">Нормативные документы (каждый с новой строки)</label>
              <textarea v-model="form.regulatory_docs" rows="3" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50" />
            </div>
            <div>
              <label class="block text-xs text-gray-500 mb-1">Вид проверки знаний</label>
              <select v-model="form.check_type" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-500">
                <option value="">— не указан —</option>
                <option value="первичный">Первичный</option>
                <option value="периодический">Периодический</option>
                <option value="повторный">Повторный</option>
                <option value="внеплановый">Внеплановый</option>
              </select>
            </div>
            <div v-if="validityCategoryOptions.length">
              <label class="block text-xs text-gray-500 mb-1">{{ validityCategoryLabel }}</label>
              <select v-model="categoryKey" :disabled="!isDraft" class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-50 disabled:text-gray-500">
                <option value="">— по умолчанию ({{ selectedTrainingType?.validity_years ? `${selectedTrainingType.validity_years} г.` : 'бессрочно' }}) —</option>
                <option v-for="opt in validityCategoryOptions" :key="opt.key" :value="opt.key">{{ opt.label }}</option>
              </select>
            </div>
          </div>
          <div class="flex justify-end gap-3 mt-4">
            <button
              v-if="!isNew"
              @click="router.push(`/admin/protocols/${route.params.id}/print`)"
              class="bg-gray-600 text-white px-5 py-2 rounded-lg text-sm font-medium hover:bg-gray-700"
            >
              🖨 Печать протокола
            </button>
            <button v-if="isDraft && canEdit" @click="saveMainForm" :disabled="saving" class="bg-brand-dark text-white px-5 py-2 rounded-lg text-sm font-medium hover:bg-opacity-90 disabled:opacity-50">
              {{ isNew ? 'Создать протокол' : 'Сохранить' }}
            </button>
          </div>
        </div>

        <!-- Commission card (only after protocol created) -->
        <div v-if="!isNew" class="bg-white rounded-xl shadow-sm p-5">
          <h2 class="font-semibold text-gray-700 mb-3">Состав комиссии</h2>
          <div v-if="protocol.commission_members.length === 0" class="text-sm text-gray-400 mb-3">Комиссия не добавлена</div>
          <div v-for="m in protocol.commission_members" :key="m.id" class="py-2 border-b border-gray-100 last:border-0">
            <div class="flex items-center gap-3">
              <span class="px-2 py-0.5 rounded text-xs shrink-0" :class="m.role === 'chair' ? 'bg-blue-100 text-blue-700' : 'bg-gray-100 text-gray-600'">
                {{ m.role === 'chair' ? 'Председатель' : 'Член' }}
              </span>
              <span class="flex-1 text-sm">{{ m.position_title ? `${m.position_title} — ` : '' }}{{ m.full_name }}</span>
              <!-- Sign status -->
              <span v-if="m.signed_at" class="text-green-600 text-xs shrink-0" :title="formatDateTime(m.signed_at)">✓ Подписал</span>
              <span v-else-if="protocol.status === 'awaiting_signatures'" class="text-yellow-500 text-xs shrink-0">⧖ Ожидает</span>
              <button v-if="protocol.status === 'draft' && canEdit" @click="removeCommissionMember(m.id)" class="text-red-400 hover:text-red-600 text-xs shrink-0">✕</button>
            </div>
            <!-- EDS stamp for signed members -->
            <div v-if="m.signer_cert_serial" class="mt-2 ml-2">
              <SignatureStamp
                :serial="m.signer_cert_serial"
                :owner="m.signer_cert_owner"
                :valid-from="m.signer_cert_valid_from"
                :valid-to="m.signer_cert_valid_to"
                :signed-at="m.signed_at"
                compact
              />
            </div>
          </div>
          <!-- Add member form (only in draft, only for superadmin) -->
          <div v-if="protocol.status === 'draft' && canEdit" class="mt-3 bg-gray-50 rounded-lg p-3">
            <div class="grid grid-cols-3 gap-2 mb-2">
              <select v-model="newMember.role" class="border border-gray-300 rounded px-2 py-1.5 text-xs">
                <option value="chair">Председатель</option>
                <option value="member">Член комиссии</option>
              </select>
              <select v-model="newMember.admin_user_id" @change="onCandidateSelected" class="border border-gray-300 rounded px-2 py-1.5 text-xs">
                <option value="">— выберите пользователя —</option>
                <option v-for="u in commissionCandidates" :key="u.id" :value="u.id">{{ u.full_name }}</option>
              </select>
              <input v-model="newMember.position_title" placeholder="Должность" class="border border-gray-300 rounded px-2 py-1.5 text-xs" />
            </div>
            <button @click="addCommissionMember" class="text-xs bg-blue-600 text-white px-3 py-1.5 rounded hover:bg-blue-700">+ Добавить</button>
          </div>
        </div>

        <!-- Participants card -->
        <div v-if="!isNew" class="bg-white rounded-xl shadow-sm p-5">
          <div class="flex items-center justify-between mb-3 gap-3 flex-wrap">
            <h2 class="font-semibold text-gray-700">Участники ({{ protocol.participants.length }})</h2>
            <input
              v-if="protocol.participants.length > 0"
              v-model="participantSearch"
              type="text"
              placeholder="Поиск по ФИО..."
              class="border border-gray-300 rounded px-2 py-1.5 text-xs w-48"
            />
            <div class="flex gap-2">
              <button
                v-if="protocol.batch_id && protocol.status === 'draft' && canEdit"
                @click="importFromBatch"
                :disabled="importing"
                class="text-xs bg-blue-600 text-white px-3 py-1.5 rounded hover:bg-blue-700 disabled:opacity-50"
              >
                {{ importing ? 'Загрузка...' : '⬇ Загрузить из потока' }}
              </button>
              <button
                v-if="protocol.status === 'signed' && protocol.participants.some(p => p.result === 'passed' && !p.certificate?.id) && canEdit"
                @click="issueCertificates"
                class="text-xs bg-green-600 text-white px-3 py-1.5 rounded hover:bg-green-700"
              >
                Выдать удостоверения (сдавшим)
              </button>
            </div>
          </div>

          <!-- Empty state - no batch selected -->
          <div v-if="protocol.participants.length === 0 && !protocol.batch_id" class="text-sm text-gray-400 mb-3">
            Выберите поток обучения, затем нажмите «Загрузить из потока»
          </div>
          <!-- Empty state - batch selected but not imported -->
          <div v-else-if="protocol.participants.length === 0" class="text-sm text-gray-400 mb-3">
            Участников нет — нажмите «Загрузить из потока»
          </div>

          <div v-if="protocol.participants.length > 0" class="overflow-x-auto mb-3">
          <table class="w-full text-xs">
            <thead class="bg-gray-50">
              <tr>
                <th class="text-left px-2 py-2 font-medium text-gray-500">№</th>
                <th class="text-left px-2 py-2 font-medium text-gray-500">ФИО</th>
                <th class="text-left px-2 py-2 font-medium text-gray-500">Должность</th>
                <th class="text-left px-2 py-2 font-medium text-gray-500">Образование</th>
                <th class="text-left px-2 py-2 font-medium text-gray-500">Результат</th>
                <th class="px-2 py-2"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="filteredParticipants.length === 0">
                <td colspan="6" class="px-2 py-4 text-center text-gray-400">Никого не найдено</td>
              </tr>
              <tr v-for="(p, i) in filteredParticipants" :key="p.id" class="border-t border-gray-100">
                <td class="px-2 py-2 text-gray-500">{{ i + 1 }}</td>
                <td class="px-2 py-2">{{ p.full_name }}</td>
                <td class="px-2 py-2 text-gray-600">{{ p.position || '—' }}</td>
                <td class="px-2 py-2 text-gray-600">{{ p.education || '—' }}</td>
                <td class="px-2 py-2">
                  <select
                    :value="p.result"
                    @change="updateParticipantResult(p.id, $event.target.value)"
                    :disabled="protocol.status !== 'draft' || !canEdit"
                    class="border border-gray-300 rounded px-1 py-0.5 text-xs disabled:opacity-50 disabled:bg-gray-50"
                    :class="p.result === 'passed' ? 'text-green-700' : p.result === 'failed' ? 'text-red-700' : ''"
                  >
                    <option value="">—</option>
                    <option value="passed">Сдал</option>
                    <option value="failed">Не сдал</option>
                  </select>
                  <span v-if="p.certificate?.id" class="ml-1 text-green-600" title="Удостоверение выдано">📜</span>
                  <router-link v-if="p.certificate?.id" :to="`/admin/certificates/${p.certificate.id}`" class="ml-1 text-blue-500 hover:text-blue-700 text-xs" title="Открыть удостоверение">📄</router-link>
                </td>
                <td class="px-2 py-2 text-right">
                  <button v-if="protocol.status === 'draft' && canEdit" @click="removeParticipant(p.id)" class="text-red-400 hover:text-red-600">✕</button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>

          <!-- Manual add (collapsed, fallback) -->
          <div v-if="protocol.status === 'draft' && canEdit">
            <button @click="showManualAdd = !showManualAdd" class="text-xs text-gray-400 hover:text-gray-600 mt-1">
              {{ showManualAdd ? '▲ Скрыть' : '+ Добавить вручную' }}
            </button>
            <div v-if="showManualAdd" class="mt-2 bg-gray-50 rounded-lg p-3">
              <div class="grid grid-cols-4 gap-2 mb-2">
                <input v-model="newParticipant.full_name" placeholder="ФИО *" class="col-span-2 border border-gray-300 rounded px-2 py-1.5 text-xs" />
                <input v-model="newParticipant.position" placeholder="Должность" class="border border-gray-300 rounded px-2 py-1.5 text-xs" />
                <select v-model="newParticipant.education" class="border border-gray-300 rounded px-2 py-1.5 text-xs">
                  <option value="">Образование</option>
                  <option value="высшее">Высшее</option>
                  <option value="среднее">Среднее</option>
                  <option value="среднее специальное">Ср. спец.</option>
                </select>
              </div>
              <button @click="addParticipant" class="text-xs bg-blue-600 text-white px-3 py-1.5 rounded hover:bg-blue-700">+ Добавить</button>
            </div>
          </div>
        </div>

      </div>

      <!-- Right: status + actions -->
      <div class="space-y-4">
        <div v-if="!isNew" class="bg-white rounded-xl shadow-sm p-5">
          <h2 class="font-semibold text-gray-700 mb-3">Действия</h2>
          <div class="space-y-3 text-sm">

            <!-- Status badge -->
            <div class="flex items-center gap-2">
              <Badge :variant="statusVariant(protocol.status)">{{ statusLabel(protocol.status) }}</Badge>
            </div>

            <!-- Batch info -->
            <div v-if="protocol.batch">
              <div class="text-xs text-gray-400">Поток</div>
              <RouterLink :to="`/admin/batches/${protocol.batch.id}`" class="font-medium text-gray-700 hover:underline">
                <span v-if="protocol.batch.code" class="batch-code mr-1">{{ protocol.batch.code }}</span>{{ protocol.batch.name }}
              </RouterLink>
            </div>

            <hr />

            <!-- DRAFT: send for signatures -->
            <div v-if="protocol.status === 'draft' && canEdit">
              <p class="text-xs text-gray-500 mb-2">
                После добавления комиссии и участников — отправьте на подпись.
              </p>
              <button @click="requestSignatures"
                      :disabled="protocol.commission_members.length === 0"
                      class="w-full bg-blue-600 text-white py-2 rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-40">
                → Отправить на подпись
              </button>
            </div>

            <!-- AWAITING_SIGNATURES -->
            <div v-if="protocol.status === 'awaiting_signatures'">
              <p class="text-xs text-gray-500 mb-2">Протокол ожидает подписей:</p>
              <ul class="space-y-1 mb-3">
                <li v-for="m in protocol.commission_members" :key="m.id"
                    class="flex items-center justify-between text-xs">
                  <span class="text-gray-700">{{ m.full_name }}</span>
                  <span v-if="m.signed_at" class="text-green-600">✓ {{ formatDate(m.signed_at) }}</span>
                  <span v-else class="text-yellow-500">⧖ ожидает</span>
                </li>
              </ul>

              <template v-if="myCommissionSlot">
                <div v-if="myCommissionSlot.signed_at" class="text-green-600 text-xs text-center py-2">
                  ✓ Вы уже подписали ({{ formatDate(myCommissionSlot.signed_at) }})
                </div>
                <div v-else>
                  <p v-if="myCommissionSlot.role === 'chair' && unsignedMembersCount > 0"
                     class="text-xs text-gray-400 mb-1">
                    Ожидаем подписи {{ unsignedMembersCount }} чл. комиссии...
                  </p>
                  <button @click="signProtocol"
                          :disabled="signing || (myCommissionSlot.role === 'chair' && unsignedMembersCount > 0)"
                          class="w-full bg-green-600 text-white py-2 rounded-lg text-sm font-medium hover:bg-green-700 disabled:opacity-40">
                    {{ signing ? 'Подписание…' : (myCommissionSlot.role === 'chair' ? '✓ Подписать (председатель)' : '✓ Подписать') }}
                  </button>
                </div>
              </template>
              <p v-else class="text-xs text-gray-400 italic">Вы не входите в состав комиссии</p>
            </div>

            <!-- SIGNED -->
            <div v-if="protocol.status === 'signed'">
              <div class="text-green-600 text-sm font-medium text-center py-2">✓ Протокол подписан</div>
              <button v-if="canEdit" @click="setStatus('archived')"
                      class="w-full bg-gray-400 text-white py-2 rounded-lg text-sm font-medium hover:bg-gray-500 mt-2">
                Архивировать
              </button>
            </div>

            <hr />
            <div class="text-xs text-gray-500 space-y-1">
              <div>Участников: {{ protocol.participants.length }}</div>
              <div>Сдали: {{ passedCount }}</div>
              <div>Удостоверений выдано: {{ issuedCount }}</div>
            </div>

            <template v-if="canEdit">
              <hr />
              <button @click="deleteProtocol"
                      class="w-full border border-red-300 text-red-600 py-2 rounded-lg text-sm font-medium hover:bg-red-50">
                🗑 Удалить протокол
              </button>
            </template>
          </div>
        </div>
      </div>
    </div>

  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '@/services/api'
import { appConfig } from '@/services/appConfig'
import RowsSkeleton from '@/components/RowsSkeleton.vue'
import { useAuthStore } from '@/stores/auth'
import { signWithNcaLayer } from '@/services/ncaLayer'
import SignatureStamp from '@/components/SignatureStamp.vue'
import Badge from '@/components/Badge.vue'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'
import { useRole } from '@/composables/useRole'

const toast = useToast()
const { confirm } = useConfirm()
const route = useRoute()
const router = useRouter()

// «Назад» никогда не ведёт на печать этого же протокола и не уводит с сайта
// при открытии по прямой ссылке — тогда идём к списку протоколов.
function goBack() {
  const prev = window.history.state?.back
  if (prev && !prev.endsWith('/print')) router.back()
  else router.push('/admin/protocols')
}
const auth = useAuthStore()
const { canEdit } = useRole()

const isNew = computed(() => route.params.id === 'new')
const isDraft = computed(() => !protocol.value || protocol.value.status === 'draft')
const protocol = ref(null)
const trainingTypes = ref([])
// Для нового протокола — только действующие виды обучения; уже выбранный
// (в старом протоколе) остаётся в списке, даже если его потом отключили.
const selectableTrainingTypes = computed(() =>
  trainingTypes.value.filter(t => t.is_active !== false || t.id === form.value.training_type_id))
const batches = ref([])
const commissionCandidates = ref([])
const pageReady = ref(false)
const saving = ref(false)
const participantSearch = ref('')

const filteredParticipants = computed(() => {
  const list = protocol.value?.participants || []
  const q = participantSearch.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(p => (p.full_name || '').toLowerCase().includes(q))
})

const form = ref({
  training_type_id: '',
  batch_id: '',
  organization_id: '',
  protocol_number: '',
  exam_date: '',
  order_number: '',
  order_date: '',
  cert_signer_name: '',
  cert_signer_title: '',
  legal_basis: '',
  regulatory_docs: '',
  check_type: '',
  validity_years_override: null,
  staff_category: null,
  discipline_id: '',
})

// Дисциплины выбранного потока: протокол можно оформить по одной из них
// (ПромБез и ГПМ в одном потоке — разные протоколы).
const allDisciplines = ref([])
const batchDisciplines = computed(() => {
  const b = batches.value.find(x => x.id === form.value.batch_id)
  if (!b) return []
  const byId = new Map(allDisciplines.value.map(d => [String(d.id), d]))
  return (b.discipline_ids || []).map(id => byId.get(String(id))).filter(Boolean)
})
// Подсказки приказа: прежние номера по этому виду обучения; выбрали номер —
// подставляем и его дату.
const orderHints = ref([])
async function loadOrderHints() {
  try {
    const params = form.value.training_type_id ? { training_type_id: form.value.training_type_id } : {}
    orderHints.value = (await api.get('/admin/protocols/order-suggestions', { params })).data
  } catch { orderHints.value = [] }
}
watch(() => form.value.training_type_id, loadOrderHints)
// Подписант удостоверений: директор, в его отсутствие — заместитель и т.д.
// Выбрали из подсказок ФИО — подставляем и должность.
const signerHints = ref([])
api.get('/admin/protocols/signer-suggestions').then(r => { signerHints.value = r.data }).catch(() => {})
function onSignerPicked() {
  const hit = signerHints.value.find(o => o.name === form.value.cert_signer_name)
  if (hit?.title) form.value.cert_signer_title = hit.title
}
watch(() => form.value.order_number, n => {
  // У сохранённого протокола дату не трогаем, если она уже указана.
  if (!isDraft.value || (!isNew.value && form.value.order_date)) return
  const hit = orderHints.value.find(o => o.order_number === n)
  if (hit?.order_date) form.value.order_date = hit.order_date
})
watch(() => form.value.batch_id, () => {
  // Новый протокол — дата экзамена из потока.
  const b = batches.value.find(x => x.id === form.value.batch_id)
  if (isNew.value && b?.exam_date && !form.value.exam_date) form.value.exam_date = b.exam_date
  if (form.value.discipline_id && !batchDisciplines.value.some(d => d.id === form.value.discipline_id)) {
    form.value.discipline_id = ''
  }
  applyBatchCategory()
  applyTypeDiscipline()
})
// Поток с несколькими дисциплинами: протокол БиОТ — по дисциплине БиОТ
// (код дисциплины совпадает с кодом вида обучения).
function applyTypeDiscipline() {
  if (!isNew.value || batchDisciplines.value.length < 2) return
  const code = selectedTrainingType.value?.code?.toLowerCase()
  const d = code && batchDisciplines.value.find(x => String(x.code || '').toLowerCase() === code)
  if (d) form.value.discipline_id = d.id
}
// Категория потока (ИТР / рабочие) — сразу в новый протокол: через тот же
// выбор, что и вручную, чтобы вместе с ней встал и срок.
function applyBatchCategory() {
  if (!isNew.value) return
  const cat = batches.value.find(x => x.id === form.value.batch_id)?.staff_category
  if (cat && validityCategoryOptions.value.some(o => o.key === cat)) categoryKey.value = cat
}
const isGpmSelected = computed(() => {
  const d = allDisciplines.value.find(x => x.id === form.value.discipline_id)
  return selectedTrainingType.value?.code === 'prombez' && /гпм|грузоподъ/i.test(`${d?.name || ''} ${d?.code || ''}`)
})

const newMember = ref({ role: 'member', admin_user_id: '', position_title: '' })
const newParticipant = ref({ full_name: '', position: '', education: '' })
const importing = ref(false)
const showManualAdd = ref(false)

const passedCount = computed(() => protocol.value?.participants.filter(p => p.result === 'passed').length ?? 0)
const issuedCount = computed(() => protocol.value?.participants.filter(p => p.certificate?.id).length ?? 0)

// Current admin's commission slot (if any)
const myCommissionSlot = computed(() =>
  protocol.value?.commission_members.find(m => m.admin_user_id === auth.userId) ?? null
)
// How many non-chair members haven't signed yet
const unsignedMembersCount = computed(() =>
  protocol.value?.commission_members.filter(m => m.role === 'member' && !m.signed_at).length ?? 0
)

// БиОТ/ПромБез: validity depends on рабочий vs ИТР. ПТМ: depends on с
// отрывом vs без отрыва от производства. Other types (e.g. ЭлБез) have no
// such split — just use the training type's own validity_years.
const selectedTrainingType = computed(() =>
  trainingTypes.value.find(t => t.id === form.value.training_type_id) ?? null
)
// Каждый вариант задаёт срок (years) и/или категорию для бланка (cat).
// В корпоративных бланках ПТМ делится на ИТР/рабочих, а срок — по виду.
const validityCategoryOptions = computed(() => {
  const code = selectedTrainingType.value?.code
  if (code === 'biot' || code === 'prombez') {
    return [
      { key: 'workers', years: 1, cat: 'workers', label: 'Рабочие (1 год)' },
      { key: 'itr', years: 3, cat: 'itr', label: 'ИТР (3 года)' },
    ]
  }
  if (code === 'ptm' && appConfig.protocol_style === 'kz_corp') {
    return [
      { key: 'workers', years: null, cat: 'workers', label: 'Рабочие' },
      { key: 'itr', years: null, cat: 'itr', label: 'ИТР' },
    ]
  }
  if (code === 'ptm') {
    return [
      { key: 'y3', years: 3, cat: null, label: 'С отрывом от производства (3 года)' },
      { key: 'y1', years: 1, cat: null, label: 'Без отрыва от производства (1 год)' },
    ]
  }
  return []
})
const categoryKey = computed({
  get() {
    const { staff_category: cat, validity_years_override: years } = form.value
    const opt = validityCategoryOptions.value.find(o => (cat && o.cat ? o.cat === cat : o.years != null && o.years === years))
    return opt?.key ?? ''
  },
  set(key) {
    const opt = validityCategoryOptions.value.find(o => o.key === key)
    form.value.validity_years_override = opt?.years ?? null
    form.value.staff_category = opt?.cat ?? null
  },
})
const validityCategoryLabel = computed(() => {
  const code = selectedTrainingType.value?.code
  return code === 'ptm' && appConfig.protocol_style !== 'kz_corp' ? 'Форма обучения' : 'Категория сотрудников'
})

function flash(msg, type = 'success') {
  if (type === 'success') toast.success(msg)
  else toast.error(msg)
}

async function loadProtocol() {
  if (isNew.value) return
  const res = await api.get(`/admin/protocols/${route.params.id}`)
  protocol.value = res.data
  Object.assign(form.value, {
    training_type_id: res.data.training_type_id ?? '',
    batch_id: res.data.batch_id ?? '',
    organization_id: res.data.organization_id ?? '',
    protocol_number: res.data.protocol_number,
    exam_date: res.data.exam_date,
    order_number: res.data.order_number ?? '',
    order_date: res.data.order_date ?? '',
    cert_signer_name: res.data.cert_signer_name ?? '',
    cert_signer_title: res.data.cert_signer_title ?? '',
    legal_basis: res.data.legal_basis ?? '',
    regulatory_docs: res.data.regulatory_docs ?? '',
    check_type: res.data.check_type ?? '',
    validity_years_override: res.data.validity_years_override ?? null,
    staff_category: res.data.staff_category ?? null,
    discipline_id: res.data.discipline_id ?? '',
  })
}

onMounted(async () => {
  const [ttRes, batchRes, candRes] = await Promise.all([
    api.get('/admin/training-types'),
    api.get('/admin/batches'),
    api.get('/admin/protocols/commission-candidates'),
  ])
  try { allDisciplines.value = (await api.get('/admin/disciplines')).data } catch {}
  trainingTypes.value = ttRes.data
  batches.value = batchRes.data
  commissionCandidates.value = candRes.data
  await loadProtocol()
  pageReady.value = true
})

// When picking a training type on a brand-new protocol, prefill order
// number/date/legal basis from that type's defaults — overwriting whatever
// was there before (switching from one type to another should re-fill
// these with the new type's values, not leave the previous type's basis
// behind). Never touches an existing protocol.
function applyTrainingTypeDefaults() {
  if (!isNew.value) return
  const tt = trainingTypes.value.find(t => t.id === form.value.training_type_id)
  form.value.order_number = tt?.default_order_number || ''
  form.value.order_date = tt?.default_order_date || ''
  form.value.check_type = tt?.default_check_type || ''
  // БиОТ's printed protocol builds its own basis sentence from order
  // number/date directly — "Основание" isn't shown or used for it.
  form.value.legal_basis = tt?.code === 'biot' ? '' : (tt?.default_legal_basis || '')
  // The рабочий/ИТР (or с отрывом/без отрыва) choice is specific to the
  // previously selected type — force a fresh pick for the new one.
  form.value.validity_years_override = null
  form.value.staff_category = null
  applyBatchCategory()
  applyTypeDiscipline()
}

async function saveMainForm() {
  if (!form.value.protocol_number || !form.value.exam_date || !form.value.training_type_id) {
    flash('Заполните обязательные поля (*)', 'error')
    return
  }
  saving.value = true
  try {
    const payload = { ...form.value }
    if (!payload.batch_id) delete payload.batch_id
    if (!payload.organization_id) delete payload.organization_id
    if (!payload.order_date) delete payload.order_date
    if (!payload.check_type) delete payload.check_type
    payload.discipline_id = payload.discipline_id || null
    if (isNew.value) {
      const res = await api.post('/admin/protocols', payload)
      // Load protocol BEFORE router.replace so protocol.value is non-null when
      // isNew becomes false and the commission/participants sections render.
      protocol.value = res.data
      await router.replace(`/admin/protocols/${res.data.id}`)
      await loadProtocol()
      flash('Протокол создан')
    } else {
      await api.patch(`/admin/protocols/${route.params.id}`, payload)
      await loadProtocol()
      flash('Сохранено')
    }
  } catch (e) {
    flash(e.response?.data?.detail ?? 'Ошибка сохранения', 'error')
  } finally {
    saving.value = false
  }
}

async function setStatus(status) {
  const ok = await confirm({ message: 'Архивировать протокол?', confirmText: 'Архивировать' })
  if (!ok) return
  await api.patch(`/admin/protocols/${route.params.id}`, { status })
  await loadProtocol()
  flash('Протокол архивирован')
}

async function deleteProtocol() {
  const warning = issuedCount.value > 0
    ? `\n\nВНИМАНИЕ: будут безвозвратно удалены ${issuedCount.value} выданных удостоверений, связанных с этим протоколом.`
    : ''
  const ok = await confirm({
    message: `Удалить протокол № ${protocol.value.protocol_number} безвозвратно?${warning}`,
    danger: true,
    confirmText: 'Удалить',
  })
  if (!ok) return
  try {
    await api.delete(`/admin/protocols/${route.params.id}`)
    router.push('/admin/protocols')
  } catch (e) {
    flash(apiErrorMessage(e, 'Ошибка удаления'), 'error')
  }
}

async function addCommissionMember() {
  if (!newMember.value.admin_user_id) { flash('Выберите пользователя', 'error'); return }
  await api.post(`/admin/protocols/${route.params.id}/commission`, newMember.value)
  newMember.value = { role: 'member', admin_user_id: '', position_title: '' }
  await loadProtocol()
}

async function removeCommissionMember(id) {
  await api.delete(`/admin/protocols/${route.params.id}/commission/${id}`)
  await loadProtocol()
}

async function addParticipant() {
  if (!newParticipant.value.full_name.trim()) { flash('Введите ФИО', 'error'); return }
  await api.post(`/admin/protocols/${route.params.id}/participants`, newParticipant.value)
  newParticipant.value = { full_name: '', position: '', education: '' }
  await loadProtocol()
}

async function removeParticipant(id) {
  const ok = await confirm({ message: 'Удалить участника?', danger: true, confirmText: 'Удалить' })
  if (!ok) return
  await api.delete(`/admin/protocols/${route.params.id}/participants/${id}`)
  await loadProtocol()
}

async function updateParticipantResult(id, result) {
  await api.patch(`/admin/protocols/${route.params.id}/participants/${id}`, { result: result || null })
  await loadProtocol()
}

async function importFromBatch() {
  importing.value = true
  try {
    const res = await api.post(`/admin/protocols/${route.params.id}/import-participants`)
    await loadProtocol()
    const skipped = res.data.skipped_already_certified
    const skippedNote = skipped > 0 ? ` (пропущено ${skipped} уже аттестованных по этому виду проверки)` : ''
    flash(`Загружено: ${res.data.added} участников из потока${skippedNote}`)
  } catch (e) {
    flash(apiErrorMessage(e, 'Ошибка импорта'), 'error')
  } finally {
    importing.value = false
  }
}

async function issueCertificates() {
  const ok = await confirm({ message: 'Выдать удостоверения всем участникам, сдавшим экзамен?', confirmText: 'Выдать' })
  if (!ok) return
  try {
    const res = await api.post(`/admin/protocols/${route.params.id}/issue-certificates`)
    flash(`Выдано: ${res.data.issued.length} удостоверений`)
    await loadProtocol()
  } catch (e) {
    flash(apiErrorMessage(e), 'error')
  }
}

function statusLabel(s) {
  return {
    draft: 'Черновик',
    awaiting_signatures: 'На подписи',
    signed: 'Подписан',
    archived: 'Архив',
  }[s] ?? s
}

function statusVariant(s) {
  return {
    draft: 'progress',
    awaiting_signatures: 'assigned',
    signed: 'passed',
    archived: 'neutral',
  }[s] ?? 'neutral'
}

async function requestSignatures() {
  const ok = await confirm({ message: 'Отправить протокол на подпись членам комиссии?', confirmText: 'Отправить' })
  if (!ok) return
  try {
    const res = await api.post(`/admin/protocols/${route.params.id}/request-signatures`)
    protocol.value = res.data
    flash('Протокол отправлен на подпись')
  } catch (e) {
    flash(apiErrorMessage(e), 'error')
  }
}

const signing = ref(false)

async function signProtocol() {
  if (signing.value) return
  const isChair = myCommissionSlot.value?.role === 'chair'
  const msg = isChair
    ? 'Подписать протокол (председатель)? Это завершит процесс подписания.'
    : 'Подтвердить свою подпись под протоколом?'
  const ok = await confirm({ message: msg, confirmText: 'Подписать' })
  if (!ok) return

  signing.value = true
  try {
    await doSign(isChair)
  } finally {
    signing.value = false
  }
}

async function doSign(isChair) {
  let cms = null
  try {
    // 1. Get the deterministic payload string from the backend
    const payloadRes = await api.get(`/admin/protocols/${route.params.id}/signature-payload`)
    const payloadStr = payloadRes.data.payload

    // 2. Sign with NCALayer (opens certificate selection dialog)
    cms = await signWithNcaLayer(payloadStr)
  } catch (ncaErr) {
    // EDS is mandatory — signing without NCALayer is not allowed
    toast.error(
      `Ошибка ЭЦП: ${ncaErr.message}\n\nПодписание без ЭЦП невозможно. Убедитесь, что NCALayer запущен, и попробуйте снова.`,
      10000,
    )
    return
  }

  try {
    const body = { cms }
    const res = await api.post(`/admin/protocols/${route.params.id}/sign`, body)
    protocol.value = res.data
    flash(isChair ? 'Протокол подписан!' : 'Ваша подпись зафиксирована')
  } catch (e) {
    flash(apiErrorMessage(e), 'error')
  }
}

function formatDate(dt) {
  if (!dt) return ''
  return new Date(dt).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

function formatDateTime(dt) {
  if (!dt) return ''
  return new Date(dt).toLocaleString('ru-RU')
}

function onCandidateSelected() {
  const u = commissionCandidates.value.find(c => c.id === newMember.value.admin_user_id)
  if (u && u.position_title && !newMember.value.position_title) {
    newMember.value.position_title = u.position_title
  }
}
</script>
