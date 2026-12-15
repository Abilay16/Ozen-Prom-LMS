<template>
  <div>
    <RouterLink to="/admin/batches" class="text-blue-600 text-sm hover:underline">&larr; Назад к потокам</RouterLink>

    <div class="mt-4 mb-6 flex items-start justify-between gap-3">
      <div class="min-w-0">
        <div v-if="batch" class="flex items-center gap-2 mb-1">
          <span class="batch-code">{{ batch.code }}</span>
          <span v-if="periodLabel" class="text-sm text-gray-500">{{ periodLabel }}</span>
          <span v-if="categoriesOn && batch.staff_category" class="text-xs px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">
            {{ batch.staff_category === 'itr' ? 'ИТР' : 'Рабочие' }}
          </span>
        </div>
        <h1 class="text-2xl font-bold">{{ batch?.name || 'Загрузка...' }}</h1>
      </div>
      <div class="flex items-center gap-3 shrink-0">
        <button v-if="batch && canEdit" @click="openEdit" class="text-sm text-blue-600 hover:underline">Изменить</button>
        <Badge v-if="batch" :variant="statusVariant(batch.status)">{{ statusLabel(batch) }}</Badge>
      </div>
    </div>

    <Modal v-model="editModal" title="Поток" max-width="max-w-md">
      <div class="space-y-3">
        <div>
          <label class="text-sm font-medium text-gray-700" for="be-name">Название</label>
          <input id="be-name" v-model="editForm.name" class="input-field mt-1" />
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="text-sm font-medium text-gray-700" for="be-start">Начало обучения</label>
            <input id="be-start" v-model="editForm.start_date" type="date" class="input-field mt-1" />
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700" for="be-exam">Экзамен</label>
            <input id="be-exam" v-model="editForm.exam_date" type="date" class="input-field mt-1" :min="editForm.start_date || undefined" />
          </div>
        </div>
        <div v-if="categoriesOn">
          <label class="text-sm font-medium text-gray-700" for="be-cat">Категория слушателей</label>
          <select id="be-cat" v-model="editForm.staff_category" class="input-field mt-1">
            <option value="">не указана</option>
            <option value="itr">ИТР</option>
            <option value="workers">Рабочие</option>
          </select>
          <p class="text-xs text-gray-400 mt-1">Сменить можно и потом: кто ещё не начал, получит курс новой категории.</p>
        </div>
      </div>
      <template #footer>
        <button @click="saveEdit" :disabled="savingEdit" class="btn-primary">Сохранить</button>
        <button @click="editModal = false" class="btn-secondary">Отмена</button>
      </template>
    </Modal>

    <!-- Info: disciplines -->
    <div v-if="batch" class="card mb-4">
      <div class="text-sm font-medium text-gray-600 mb-2">Обучения в этом потоке:</div>
      <div class="flex flex-wrap items-center gap-2">
        <span v-for="d in batch.disciplines" :key="d.id" class="px-3 py-1 bg-blue-50 text-blue-700 rounded-full text-sm">
          {{ d.name }}
        </span>
        <span v-if="!batch.disciplines?.length" class="text-sm text-gray-400">не выбраны</span>
        <button v-if="canEdit" @click="openAddDisc" class="text-sm text-blue-600 hover:underline px-1">+ Добавить обучение</button>
      </div>
    </div>

    <!-- Добавить вид обучения в действующий поток -->
    <Modal v-model="discModal" title="Добавить обучение в поток" max-width="max-w-md">
      <div v-if="!discResult" class="space-y-3">
        <p class="text-sm text-gray-600">
          Всем сотрудникам потока назначится курс по их должности. Логины и пароли остаются прежними.
        </p>
        <div v-if="!discOptions.length" class="text-sm text-gray-400">Все виды обучения уже есть в потоке.</div>
        <label v-for="d in discOptions" :key="d.id" class="flex items-center gap-2 text-sm py-1 cursor-pointer">
          <input type="checkbox" :value="d.id" v-model="discPicked" />
          <span>{{ d.name }}</span>
        </label>
      </div>
      <div v-else class="space-y-2 text-sm">
        <div class="p-3 bg-green-50 border border-green-200 rounded text-green-800">
          Добавлено: <strong>{{ discResult.added.join(', ') }}</strong>.
          Назначено курсов: {{ discResult.assigned }} (сотрудников в потоке: {{ discResult.people }}).
        </div>
        <div v-if="discResult.no_course.length" class="p-3 bg-orange-50 border border-orange-200 rounded text-orange-800">
          <div class="font-medium mb-1">Нет курса для должности ({{ discResult.no_course.length }}):</div>
          <ul class="list-disc pl-5 max-h-40 overflow-y-auto">
            <li v-for="n in discResult.no_course" :key="n">{{ n }}</li>
          </ul>
          <div class="mt-1 text-xs">Поправьте «Подходящие должности» у курса на странице «Курсы» и добавьте этих сотрудников ещё раз вручную.</div>
        </div>
        <div v-if="discResult.inactive" class="text-xs text-gray-500">Отключённым сотрудникам ({{ discResult.inactive }}) курс не назначался.</div>
      </div>
      <template #footer>
        <template v-if="!discResult">
          <button @click="saveAddDisc" :disabled="!discPicked.length || discSaving" class="btn-primary disabled:opacity-50">
            {{ discSaving ? 'Назначаем…' : 'Добавить и назначить курсы' }}
          </button>
          <button @click="discModal = false" class="btn-secondary">Отмена</button>
        </template>
        <button v-else @click="discModal = false" class="btn-primary">Готово</button>
      </template>
    </Modal>

    <!-- Добавить уже существующих сотрудников -->
    <Modal v-model="pickModal" title="Добавить сотрудников из базы" max-width="max-w-lg">
      <div class="space-y-3">
        <input v-model="pickSearch" @input="searchPeople" class="input-field" placeholder="ФИО, логин или табельный №" autofocus />
        <div class="max-h-72 overflow-y-auto border border-gray-200 rounded divide-y">
          <div v-if="pickLoading" class="p-3 text-sm text-gray-400">Поиск…</div>
          <div v-else-if="pickSearch.trim().length < 2" class="p-3 text-sm text-gray-400">Введите хотя бы 2 буквы</div>
          <div v-else-if="!pickFound.length" class="p-3 text-sm text-gray-400">Никого не нашли</div>
          <label v-for="u in pickFound" :key="u.id" class="flex items-start gap-2 p-2 text-sm cursor-pointer hover:bg-gray-50">
            <input type="checkbox" class="mt-1" :checked="pickSel.has(u.id)" @change="togglePick(u)" />
            <span class="min-w-0">
              <span class="font-medium">{{ u.full_name }}</span>
              <span v-if="!u.is_active" class="ml-1 text-xs text-gray-400">(отключён — будет включён)</span>
              <span class="block text-xs text-gray-500">
                {{ [u.position_raw, orgName(u.organization_id), u.personnel_number && `таб. № ${u.personnel_number}`].filter(Boolean).join(' · ') }}
                · <span class="font-mono">{{ u.login }}</span>
              </span>
            </span>
          </label>
        </div>
        <div v-if="pickSel.size" class="text-sm text-gray-600">
          Выбрано: {{ pickSel.size }} — {{ [...pickSel.values()].map(u => u.full_name).join(', ') }}
        </div>
      </div>
      <template #footer>
        <button @click="savePick" :disabled="!pickSel.size || pickSaving" class="btn-primary disabled:opacity-50">
          {{ pickSaving ? 'Добавляем…' : `Добавить в поток (${pickSel.size})` }}
        </button>
        <button @click="pickModal = false" class="btn-secondary">Отмена</button>
      </template>
    </Modal>

    <!-- Batch stats panel (shown after import completes) -->
    <div v-if="batch?.status === 'completed' && batchStats" class="card mb-4">
      <h2 class="font-semibold mb-3">Статистика потока</h2>
      <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div class="text-center p-3 bg-gray-50 rounded">
          <div class="text-2xl font-bold text-gray-700">{{ batchStats.total }}</div>
          <div class="text-xs text-gray-500">Сотрудников</div>
        </div>
        <div class="text-center p-3 bg-green-50 rounded">
          <div class="text-2xl font-bold text-green-600">{{ batchStats.passed }}</div>
          <div class="text-xs text-gray-500">Сдали</div>
        </div>
        <div class="text-center p-3 bg-blue-50 rounded">
          <div class="text-2xl font-bold text-blue-600">{{ batchStats.in_progress }}</div>
          <div class="text-xs text-gray-500">В процессе</div>
        </div>
        <div class="text-center p-3 bg-yellow-50 rounded">
          <div class="text-2xl font-bold text-yellow-600">{{ batchStats.assigned }}</div>
          <div class="text-xs text-gray-500">Не начали</div>
        </div>
      </div>
    </div>

    <!-- Сотрудники потока -->
    <div v-if="members.length" class="card mb-4">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <h2 class="font-semibold">Список сотрудников <span class="text-gray-400 font-normal">({{ members.length }})</span></h2>
        <input v-if="members.length > 8" v-model="memberSearch" class="input-field w-64 text-sm" placeholder="ФИО, логин или табельный №" aria-label="Поиск по сотрудникам потока" />
      </div>
      <div class="overflow-x-auto max-h-[32rem] overflow-y-auto">
        <table class="text-sm w-full">
          <thead class="text-left text-xs text-gray-500 sticky top-0 bg-white">
            <tr>
              <th class="py-2 pr-3 font-medium">Сотрудник</th>
              <th class="py-2 pr-3 font-medium">ПСП / должность</th>
              <th class="py-2 pr-3 font-medium">Курсы</th>
              <th v-if="canEdit" class="py-2"></th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="m in shownMembers" :key="m.user_id" :class="{ 'opacity-60': !m.is_active }">
              <td class="py-2 pr-3 align-top">
                <div class="font-medium">{{ m.full_name }}</div>
                <div class="text-xs text-gray-500">
                  <span class="font-mono">{{ m.login }}</span>
                  <template v-if="m.personnel_number"> · таб. № {{ m.personnel_number }}</template>
                  <template v-if="!m.is_active"> · отключён</template>
                </div>
              </td>
              <td class="py-2 pr-3 align-top text-gray-600">
                <div>{{ m.organization || '—' }}</div>
                <div class="text-xs text-gray-400">{{ m.position }}</div>
              </td>
              <td class="py-2 pr-3 align-top">
                <div v-for="c in m.courses" :key="c.name" class="text-xs">
                  {{ c.name }} — <span :class="memberStatusClass[c.status]">{{ c.status_label }}</span>
                  <span v-if="c.best_score !== null && c.best_score !== undefined" class="text-gray-400 tabular-nums"> · {{ c.best_score }}%</span>
                  <button v-if="canEdit && (c.status === 'failed' || (c.status === 'in_progress' && c.best_score != null))" type="button" @click="sendToRetake(m, c)"
                          :disabled="retakeId === c.assignment_id"
                          class="ml-1 text-blue-600 hover:underline disabled:opacity-50">на пересдачу</button>
                </div>
              </td>
              <td v-if="canEdit" class="py-2 align-top text-right whitespace-nowrap">
                <button v-if="m.can_remove" @click="removeMember(m)" :disabled="removingId === m.user_id"
                        class="text-xs text-red-600 hover:underline disabled:opacity-50">Убрать из потока</button>
                <span v-else class="text-xs text-gray-400" :title="m.remove_blocked_reason">нельзя убрать</span>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="!shownMembers.length" class="text-sm text-gray-400 py-3">Никого не нашли</div>
      </div>
    </div>

    <template v-if="canEdit">
    <!-- Корпоративная установка: люди — из справочника ӨМГ (ASBR) -->
    <div v-if="appConfig.asbr_enabled" class="card mb-4">
      <h2 class="font-semibold mb-1">Сотрудники потока</h2>
      <p class="text-sm text-gray-500 mb-3">
        Из справочника ӨМГ: поиском, целым отделом или списком табельных. Учётная запись создаётся при
        первом обучении (логин — код ПСП и табельный, напр. <span class="font-mono">ngdu1-1812</span>) и
        остаётся за человеком при переводе.
      </p>
      <div class="flex flex-wrap items-center gap-3">
        <button @click="asbrModal = true" class="btn-primary">+ Сотрудники ӨМГ</button>
        <span class="text-gray-300">|</span>
        <select v-model="credOrg" class="input-field w-auto text-sm" aria-label="ПСП для выгрузки">
          <option value="">Все ПСП</option>
          <option v-for="o in batchOrgs" :key="o.id" :value="o.id">{{ o.name }}</option>
        </select>
        <button @click="downloadCredentials" class="btn-secondary text-sm">Логины и пароли (Excel)</button>
      </div>
    </div>
    <AsbrPickModal v-if="appConfig.asbr_enabled" v-model="asbrModal" :batch-id="batchId" @added="onAsbrAdded" />

    <!-- Excel format hint -->
    <div v-if="!appConfig.asbr_enabled" class="card mb-4 bg-blue-50 border border-blue-200">
      <div class="text-sm font-semibold text-blue-800 mb-1">Формат Excel-файла</div>
      <div class="text-sm text-blue-700">
        Колонки: <strong>ФИО</strong> | <strong>Таб. №</strong> | <strong>Должность</strong> | <strong>{{ appConfig.org_auto_create ? 'Организация' : 'ПСП' }}</strong><br/>
        Строка заголовков — в начале таблицы. Табельный № необязателен, но с ним сотрудник
        всегда узнаётся при повторном обучении, даже если ФИО в файле написано иначе.
        <template v-if="!appConfig.org_auto_create"><br/>ПСП должно совпадать с названием из справочника организаций (полным или кратким).</template>
      </div>
    </div>

    <!-- Step 1: Upload Excel or add manually -->
    <div v-if="!appConfig.asbr_enabled" class="card mb-4">
      <h2 class="font-semibold mb-3">1. Добавить сотрудников</h2>
      <div class="flex items-center gap-3 flex-wrap">
        <input ref="fileInput" type="file" accept=".xlsx,.xls" class="hidden" @change="onFileSelect" />
        <button @click="fileInput.click()" class="btn-secondary">Выбрать Excel</button>
        <span class="text-sm text-gray-500">{{ selectedFile?.name || 'Файл не выбран' }}</span>
        <button v-if="selectedFile" @click="uploadFile" :disabled="uploading" class="btn-primary">
          {{ uploading ? 'Загрузка...' : 'Загрузить и проверить' }}
        </button>
        <span class="text-gray-300">|</span>
        <button @click="manualModal = true" class="btn-secondary">+ Добавить вручную</button>
        <button @click="openPick" class="btn-secondary">Из базы</button>
      </div>
      <p class="mt-2 text-xs text-gray-400">
        Кто уже учился у нас, добавляется со своим прежним логином и паролем — новый аккаунт не создаётся.
      </p>
      <p v-if="uploadError" class="mt-2 text-sm text-red-500">{{ uploadError }}</p>
    </div>
    </template>

    <!-- Manual add user modal -->
    <Modal v-model="manualModal" title="Добавить сотрудника вручную" max-width="max-w-md">
      <div v-if="!manualResult" class="space-y-3">
        <div>
          <label class="text-sm font-medium text-gray-700">ФИО <span class="text-red-500">*</span></label>
          <input v-model="manualForm.full_name" class="input-field mt-1" placeholder="Иванов Иван Иванович" />
        </div>
        <div>
          <label class="text-sm font-medium text-gray-700">Должность</label>
          <input v-model="manualForm.position" class="input-field mt-1" placeholder="Водитель" />
        </div>
        <div class="grid grid-cols-3 gap-3">
          <div class="col-span-2">
            <label class="text-sm font-medium text-gray-700" for="m-org">{{ appConfig.org_auto_create ? 'Организация' : 'ПСП' }}<span v-if="!appConfig.org_auto_create" class="text-red-500"> *</span></label>
            <input id="m-org" v-model="manualForm.organization" list="m-org-list" class="input-field mt-1" placeholder="Начните вводить…" autocomplete="off" />
            <datalist id="m-org-list">
              <option v-for="o in organizations" :key="o.id" :value="o.name">{{ o.short_name || '' }}</option>
            </datalist>
          </div>
          <div>
            <label class="text-sm font-medium text-gray-700" for="m-pn">Таб. №</label>
            <input id="m-pn" v-model="manualForm.personnel_number" class="input-field mt-1" inputmode="numeric" />
          </div>
        </div>
        <p class="text-xs text-gray-400">Если сотрудник уже есть в системе, он добавится в поток со своим прежним логином.</p>
        <div class="flex gap-3 pt-2">
          <button @click="addUserManually" :disabled="manualAdding" class="btn-primary disabled:opacity-50">
            {{ manualAdding ? 'Создаём...' : 'Добавить' }}
          </button>
          <button @click="manualModal = false; manualResult = null" class="btn-secondary">Отмена</button>
        </div>
      </div>

      <div v-else class="space-y-3">
        <div class="p-3 bg-green-50 border border-green-200 rounded text-sm">
          <div class="font-semibold text-green-700 mb-2">
            {{ manualResult.existing ? 'Сотрудник уже был в системе — добавлен в поток с прежним логином' : 'Сотрудник создан и добавлен в поток' }}
          </div>
          <div><span class="text-gray-500">ФИО:</span> {{ manualResult.full_name }}</div>
          <div v-if="manualResult.organization"><span class="text-gray-500">Орг:</span> {{ manualResult.organization }}</div>
          <div v-if="manualResult.position"><span class="text-gray-500">Должность:</span> {{ manualResult.position }}</div>
          <div class="mt-2 flex gap-4">
            <div><span class="text-gray-500">Логин:</span> <span class="font-mono font-bold text-blue-700">{{ manualResult.login }}</span></div>
            <div><span class="text-gray-500">Пароль:</span> <span class="font-mono font-bold text-green-700">{{ manualResult.password }}</span></div>
          </div>
          <div v-if="manualResult.courses && manualResult.courses !== '—'" class="mt-1 text-xs text-gray-500">
            Курсы: {{ manualResult.courses }}
          </div>
        </div>
        <div v-if="!manualResult.courses || manualResult.courses === '—'"
             class="p-3 bg-orange-50 border border-orange-200 rounded text-sm text-orange-800 space-y-2">
          <div>
            ⚠ Ни один курс не назначен — для должности «{{ manualResult.position || '—' }}» нет подходящего курса
            ни в одной из дисциплин потока. Сотрудник не сможет пройти обучение и никогда не попадёт в протокол,
            пока у него нет назначенного курса. Поправьте курс для этой должности на странице «Курсы» (поле
            «Подходящие должности»), затем нажмите кнопку ниже.
          </div>
          <button @click="rematchCourses" :disabled="rematching" class="btn-secondary text-orange-800 border-orange-300">
            {{ rematching ? 'Проверяю...' : 'Проверить курсы ещё раз' }}
          </button>
        </div>
        <div class="flex gap-3">
          <button @click="manualForm = emptyManual(manualForm.organization); manualResult = null" class="btn-secondary">Добавить ещё одного</button>
          <button @click="manualModal = false; manualResult = null" class="btn-primary">Готово</button>
        </div>
      </div>
    </Modal>

    <!-- Step 2: Preview -->
    <div v-if="preview" class="card mb-4">
      <h2 class="font-semibold mb-3">2. Предварительный просмотр</h2>
      <div class="grid grid-cols-3 gap-3 mb-4">
        <div class="text-center p-3 bg-green-50 rounded">
          <div class="text-2xl font-bold text-green-600">{{ preview.ok }}</div>
          <div class="text-xs text-gray-500">Готовы к импорту</div>
        </div>
        <div class="text-center p-3 bg-yellow-50 rounded">
          <div class="text-2xl font-bold text-yellow-600">{{ preview.manual_review }}</div>
          <div class="text-xs text-gray-500">На проверку</div>
        </div>
        <div class="text-center p-3 bg-red-50 rounded">
          <div class="text-2xl font-bold text-red-600">{{ preview.error }}</div>
          <div class="text-xs text-gray-500">Ошибок</div>
        </div>
      </div>

      <div class="flex gap-1 mb-3 border-b">
        <button v-for="tab in ['ok', 'manual_review', 'error']" :key="tab"
          @click="activeTab = tab"
          :class="['px-4 py-2 text-sm font-medium -mb-px', activeTab === tab ? 'border-b-2 border-blue-600 text-blue-600' : 'text-gray-500']">
          {{ tabLabel(tab) }}
        </button>
      </div>

      <div class="overflow-x-auto">
        <table class="text-sm w-full">
          <thead>
            <tr class="text-left text-gray-500 text-xs uppercase">
              <th class="py-1 pr-4">№</th>
              <th class="py-1 pr-4">ФИО</th>
              <th class="py-1 pr-4">Таб. №</th>
              <th class="py-1 pr-4">Должность</th>
              <th class="py-1 pr-4">{{ appConfig.org_auto_create ? 'Организация' : 'ПСП' }}</th>
              <th class="py-1">Примечание</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in filteredRows" :key="row.row_number" class="border-t text-gray-700">
              <td class="py-1 pr-4 text-gray-400">{{ row.row_number }}</td>
              <td class="py-1 pr-4">{{ row.full_name || '' }}</td>
              <td class="py-1 pr-4 tabular-nums">{{ row.personnel_number || '' }}</td>
              <td class="py-1 pr-4">{{ row.position || '' }}</td>
              <td class="py-1 pr-4">{{ row.organization || '' }}</td>
              <td class="py-1 text-xs text-yellow-600">{{ row.warnings?.join(', ') || '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="mt-4 pt-4 border-t flex items-center gap-4">
        <button @click="confirmImport" :disabled="confirming" class="btn-primary">
          {{ confirming ? 'Создаём пользователей...' : `Подтвердить — создать пользователей (${preview.ok + preview.manual_review})` }}
        </button>
      </div>
    </div>

    <!-- Step 3: Credentials table -->
    <div v-if="result" class="card">
      <div class="flex items-center justify-between mb-3">
        <h2 class="font-semibold">3. Логины и пароли</h2>
        <button @click="downloadCredentials" class="btn-secondary text-sm">Скачать Excel</button>
      </div>

      <div class="grid grid-cols-4 gap-3 mb-4 text-center text-sm">
        <div class="p-2 bg-green-50 rounded">
          <div class="font-bold text-green-600 text-lg">{{ result.summary?.created }}</div>
          <div class="text-gray-500 text-xs">Создано</div>
        </div>
        <div class="p-2 bg-blue-50 rounded">
          <div class="font-bold text-blue-600 text-lg">{{ result.summary?.duplicates }}</div>
          <div class="text-gray-500 text-xs">Уже были в системе</div>
        </div>
        <div class="p-2 bg-yellow-50 rounded">
          <div class="font-bold text-yellow-600 text-lg">{{ result.summary?.manual_review }}</div>
          <div class="text-gray-500 text-xs">Требуют внимания</div>
        </div>
        <div class="p-2 bg-red-50 rounded">
          <div class="font-bold text-red-600 text-lg">{{ result.summary?.errors }}</div>
          <div class="text-gray-500 text-xs">Ошибок</div>
        </div>
      </div>

      <div v-if="result.problems?.length" class="mb-4 p-3 bg-yellow-50 border border-yellow-200 rounded text-sm">
        <div class="font-semibold text-yellow-800 mb-1">Требуют внимания ({{ result.problems.length }})</div>
        <ul class="space-y-0.5 text-yellow-900">
          <li v-for="p in result.problems" :key="p.row">
            <span class="text-yellow-700">стр. {{ p.row }}</span> · {{ p.full_name || 'без ФИО' }} — {{ p.reason }}
          </li>
        </ul>
      </div>

      <div class="overflow-x-auto">
        <table class="text-sm w-full border border-gray-200 rounded">
          <thead class="bg-gray-50">
            <tr class="text-left text-xs text-gray-500 uppercase">
              <th class="px-3 py-2">ФИО</th>
              <th class="px-3 py-2">Организация</th>
              <th class="px-3 py-2">Должность</th>
              <th class="px-3 py-2 font-bold text-blue-700">Логин</th>
              <th class="px-3 py-2 font-bold text-blue-700">Пароль</th>
              <th class="px-3 py-2">Курсы</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in result.credentials" :key="c.num" class="border-t">
              <td class="px-3 py-2">
                {{ c.full_name }}
                <span v-if="c.existing" class="ml-1 text-xs px-1.5 py-0.5 rounded bg-blue-50 text-blue-600 whitespace-nowrap">уже был</span>
              </td>
              <td class="px-3 py-2 text-gray-500">{{ c.organization }}</td>
              <td class="px-3 py-2 text-gray-500">{{ c.position }}</td>
              <td class="px-3 py-2 font-mono font-semibold text-blue-700">{{ c.login }}</td>
              <td class="px-3 py-2 font-mono font-semibold text-green-700">{{ c.password }}</td>
              <td class="px-3 py-2 text-xs text-gray-400">{{ c.courses }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import api from '@/services/api'
import { appConfig } from '@/services/appConfig'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import Modal from '@/components/Modal.vue'
import Badge from '@/components/Badge.vue'
import { useRole } from '@/composables/useRole'
import AsbrPickModal from '@/components/AsbrPickModal.vue'
import { useConfirm } from '@/composables/useConfirm'

const toast = useToast()
const { confirm } = useConfirm()
const { canEdit } = useRole()
const route = useRoute()
const batchId = route.params.id

const batch = ref(null)
const batchStats = ref(null)

function computeBatchStats(progress) {
  const byUser = new Map()
  for (const row of progress) {
    const uid = row.user?.id
    if (!uid) continue
    if (!byUser.has(uid)) byUser.set(uid, [])
    byUser.get(uid).push(row.status)
  }
  let passed = 0, inProgress = 0, assigned = 0
  for (const statuses of byUser.values()) {
    if (statuses.every(s => s === 'passed')) passed++
    else if (statuses.some(s => s === 'in_progress' || s === 'passed' || s === 'failed')) inProgress++
    else assigned++
  }
  return { total: byUser.size, passed, in_progress: inProgress, assigned }
}
const selectedFile = ref(null)
const fileInput = ref(null)
const uploading = ref(false)
const uploadError = ref('')
const preview = ref(null)
const activeTab = ref('ok')
const confirming = ref(false)
const result = ref(null)

const manualModal = ref(false)
const manualAdding = ref(false)
const manualResult = ref(null)
// ПСП запоминается для «Добавить ещё одного» — обычно добавляют подряд из одного.
const emptyManual = (organization = '') => ({ full_name: '', position: '', organization, personnel_number: '' })
const manualForm = ref(emptyManual())
const rematching = ref(false)
const organizations = ref([])

async function loadOrganizations() {
  if (organizations.value.length) return
  try { organizations.value = (await api.get('/admin/organizations')).data.filter(o => o.is_active !== false) } catch {}
}
watch(manualModal, open => { if (open) loadOrganizations() })
const orgName = id => {
  const o = organizations.value.find(x => x.id === id)
  return o ? (o.short_name || o.name) : ''
}

// ── Список сотрудников потока, «убрать из потока» ──
const members = ref([])
const memberSearch = ref('')
const removingId = ref(null)
const memberStatusClass = { passed: 'text-green-700', failed: 'text-red-600', in_progress: 'text-blue-700', assigned: 'text-gray-500' }
const shownMembers = computed(() => {
  const q = memberSearch.value.trim().toLowerCase()
  if (!q) return members.value
  return members.value.filter(m => [m.full_name, m.login, m.personnel_number].some(v => v && String(v).toLowerCase().includes(q)))
})
async function loadMembers() {
  try { members.value = (await api.get(`/admin/batches/${batchId}/members`)).data } catch {}
}
watch(batchStats, loadMembers)
const retakeId = ref(null)
async function sendToRetake(m, c) {
  const ok = await confirm({
    title: 'Отправить на пересдачу?',
    message: `${m.full_name} получит ещё одну попытку по курсу «${c.name}». Прежние попытки останутся в истории.`,
    confirmText: 'Отправить',
  })
  if (!ok) return
  retakeId.value = c.assignment_id
  try {
    await api.post(`/admin/progress/${c.assignment_id}/allow-retake`)
    toast.success(`${m.full_name}: пересдача по «${c.name}» открыта`)
    await refreshBatch()
    await loadMembers()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    retakeId.value = null
  }
}
async function removeMember(m) {
  const started = m.courses.some(c => c.status !== 'assigned')
  const ok = await confirm({
    title: 'Убрать из потока?',
    message: `${m.full_name} — курсы этого потока снимутся, из черновика протокола он тоже уберётся. `
      + 'Учётная запись останется: потом его можно добавить в другой поток с тем же логином.'
      + (started ? ` Он уже начинал тест (попыток: ${m.attempts}) — эти результаты удалятся.` : ''),
    confirmText: 'Убрать', danger: true,
  })
  if (!ok) return
  removingId.value = m.user_id
  try {
    await api.delete(`/admin/batches/${batchId}/users/${m.user_id}`)
    toast.success(`${m.full_name} убран из потока`)
    await refreshBatch()
    await loadMembers()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    removingId.value = null
  }
}

async function refreshBatch() {
  batch.value = (await api.get(`/admin/batches/${batchId}`)).data
  try {
    const { data: progress } = await api.get('/admin/progress', { params: { batch_id: batchId, limit: 1000 } })
    batchStats.value = computeBatchStats(progress)
  } catch {}
}

// ── Добавить вид обучения в поток ──
const discModal = ref(false)
const allDisciplines = ref([])
const discPicked = ref([])
const discSaving = ref(false)
const discResult = ref(null)
const discOptions = computed(() => {
  const have = new Set((batch.value?.discipline_ids || []).map(String))
  return allDisciplines.value.filter(d => !have.has(String(d.id)))
})
async function openAddDisc() {
  discPicked.value = []
  discResult.value = null
  discModal.value = true
  try { allDisciplines.value = (await api.get('/admin/disciplines')).data } catch (e) { toast.error(apiErrorMessage(e)) }
}
async function saveAddDisc() {
  discSaving.value = true
  try {
    const { data } = await api.post(`/admin/batches/${batchId}/disciplines`, { discipline_ids: discPicked.value })
    discResult.value = data
    await refreshBatch()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    discSaving.value = false
  }
}

// ── Добавить существующих сотрудников ──
const pickModal = ref(false)
const pickSearch = ref('')
const pickFound = ref([])
const pickSel = ref(new Map())
const pickLoading = ref(false)
const pickSaving = ref(false)
let pickTimer = null
function openPick() {
  pickSearch.value = ''
  pickFound.value = []
  pickSel.value = new Map()
  pickModal.value = true
  loadOrganizations()
}
function searchPeople() {
  clearTimeout(pickTimer)
  const q = pickSearch.value.trim()
  if (q.length < 2) { pickFound.value = []; return }
  pickTimer = setTimeout(async () => {
    pickLoading.value = true
    try {
      const { data } = await api.get('/admin/users', { params: { search: q, limit: 30 } })
      if (pickSearch.value.trim() === q) pickFound.value = data
    } catch (e) {
      toast.error(apiErrorMessage(e))
    } finally {
      pickLoading.value = false
    }
  }, 250)
}
function togglePick(u) {
  const m = new Map(pickSel.value)
  m.has(u.id) ? m.delete(u.id) : m.set(u.id, u)
  pickSel.value = m
}
async function savePick() {
  pickSaving.value = true
  try {
    const { data } = await api.post(`/admin/batches/${batchId}/add-users`, { user_ids: [...pickSel.value.keys()] })
    const parts = [`Добавлено: ${data.added}`]
    if (data.already) parts.push(`уже были в потоке: ${data.already}`)
    if (data.no_course?.length) parts.push(`нет курса по должности: ${data.no_course.join(', ')}`)
    ;(data.no_course?.length ? toast.error : toast.success)(parts.join(' · '))
    pickModal.value = false
    await refreshBatch()
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    pickSaving.value = false
  }
}

// ── Сотрудники ӨМГ (корпоративная установка) ──
const categoriesOn = appConfig.protocol_style === 'kz_corp'
const asbrModal = ref(false)
const credOrg = ref('')
const batchOrgs = ref([])
async function loadBatchOrgs() {
  if (!appConfig.asbr_enabled) return
  try {
    const { data } = await api.get('/admin/asbr/status')
    const { data: members } = await api.get('/admin/progress', { params: { batch_id: batchId, limit: 5000 } })
    const names = new Set(members.map(r => r.user?.organization_name).filter(Boolean))
    batchOrgs.value = data.organizations.filter(o => names.has(o.name))
  } catch {}
}
async function onAsbrAdded() {
  await refreshBatch()  // и статистика потока, и статус «черновик → активен»
  await loadBatchOrgs()
}

// Шапка: даты и правка потока
const dmy = iso => (iso || '').split('-').reverse().join('.')
const periodLabel = computed(() => {
  const s = batch.value?.start_date, e = batch.value?.exam_date
  if (s && e && s !== e) return `обучение ${dmy(s).slice(0, 5)}–${dmy(e)} · экзамен ${dmy(e)}`
  if (e) return `экзамен ${dmy(e)}`
  if (s) return `с ${dmy(s)}`
  return ''
})
const editModal = ref(false)
const savingEdit = ref(false)
const editForm = ref({ name: '', start_date: '', exam_date: '' })
function openEdit() {
  editForm.value = { name: batch.value.name, start_date: batch.value.start_date || '', exam_date: batch.value.exam_date || '',
    staff_category: batch.value.staff_category || '' }
  editModal.value = true
}
async function saveEdit() {
  savingEdit.value = true
  try {
    const { data } = await api.patch(`/admin/batches/${batchId}`, {
      name: editForm.value.name,
      start_date: editForm.value.start_date || null,
      exam_date: editForm.value.exam_date || null,
      ...(categoriesOn ? { staff_category: editForm.value.staff_category || null } : {}),
    })
    await refreshBatch()
    editModal.value = false
    toast.success(data.switched ? `Сохранено. Курс сменился у ${data.switched} чел.` : 'Сохранено')
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    savingEdit.value = false
  }
}

async function rematchCourses() {
  if (!manualResult.value?.user_id) return
  rematching.value = true
  try {
    const { data } = await api.post(`/admin/batches/${batchId}/users/${manualResult.value.user_id}/rematch-courses`)
    manualResult.value = { ...manualResult.value, courses: data.courses }
    if (data.courses && data.courses !== '—') {
      toast.success('Курс найден и назначен')
    } else {
      toast.error('Подходящий курс всё ещё не найден')
    }
  } catch (err) {
    toast.error(apiErrorMessage(err))
  } finally {
    rematching.value = false
  }
}

async function addUserManually() {
  if (!manualForm.value.full_name.trim()) { toast.error('Введите ФИО'); return }
  manualAdding.value = true
  try {
    const { data } = await api.post(`/admin/batches/${batchId}/add-user`, manualForm.value)
    manualResult.value = data
    // refresh stats if batch is completed
    try {
      const { data: progress } = await api.get('/admin/progress', { params: { batch_id: batchId, limit: 1000 } })
      batchStats.value = computeBatchStats(progress)
    } catch {}
  } catch (err) {
    toast.error(apiErrorMessage(err))
  } finally {
    manualAdding.value = false
  }
}

onMounted(async () => {
  loadBatchOrgs()
  loadMembers()
  const { data } = await api.get(`/admin/batches/${batchId}`)
  batch.value = data
  if (data.status === 'completed') {
    try {
      const { data: progress } = await api.get('/admin/progress', { params: { batch_id: batchId, limit: 1000 } })
      batchStats.value = computeBatchStats(progress)
    } catch {}
  }
})

function onFileSelect(e) {
  selectedFile.value = e.target.files[0]
}

async function uploadFile() {
  uploading.value = true
  uploadError.value = ''
  try {
    const fd = new FormData()
    fd.append('file', selectedFile.value)
    await api.post(`/admin/batches/${batchId}/upload-excel`, fd, { headers: { 'Content-Type': 'multipart/form-data' } })
    const { data } = await api.post(`/admin/batches/${batchId}/preview-import`)
    if (data.parse_error) {
      // Например, не найдена колонка ФИО — объясняем, а не показываем пустой предпросмотр.
      uploadError.value = data.parse_error
      preview.value = null
    } else {
      preview.value = data
    }
  } catch (err) {
    uploadError.value = err.response?.data?.detail || 'Ошибка загрузки файла'
  }
  uploading.value = false
}

const filteredRows = computed(() => {
  if (!preview.value?.rows) return []
  return preview.value.rows.filter(r => r.status === activeTab.value)
})

function tabLabel(t) {
  return { ok: 'Готовы', manual_review: 'Проверить', error: 'Ошибки' }[t]
}

async function confirmImport() {
  confirming.value = true
  try {
    const { data } = await api.post(`/admin/batches/${batchId}/confirm-import`)
    if (data.error) {
      toast.error('Ошибка импорта: ' + data.error)
    } else {
      result.value = data
      const { data: b } = await api.get(`/admin/batches/${batchId}`)
      batch.value = b
      preview.value = null
      // Load stats
      try {
        const { data: progress } = await api.get('/admin/progress', { params: { batch_id: batchId, limit: 1000 } })
        batchStats.value = computeBatchStats(progress)
      } catch {}
    }
  } catch (err) {
    toast.error(apiErrorMessage(err))
  }
  confirming.value = false
}

async function downloadCredentials() {
  try {
    const org = batchOrgs.value.find(o => o.id === credOrg.value)
    const { data } = await api.get('/admin/exports/logins-passwords', {
      params: { batch_id: batchId, organization_id: credOrg.value || undefined },
      responseType: 'blob',
    })
    const url = URL.createObjectURL(data)
    const a = document.createElement('a')
    a.href = url
    a.download = `Логины ${batch.value?.code || ''}${org ? ' ' + org.name : ''}.xlsx`.replace(/\s+/g, ' ')
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  } catch (err) {
    toast.error('Ошибка скачивания: ' + err.message)
  }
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
</script>
