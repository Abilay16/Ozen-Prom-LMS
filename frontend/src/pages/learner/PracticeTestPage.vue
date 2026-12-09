<template>
  <div>
    <RouterLink :to="`/my/courses/${route.params.id}`" class="back-link">
      <ChevronLeft :size="16" :stroke-width="2.4" /> К курсу
    </RouterLink>

    <div class="practice-note">
      <FlaskConical :size="18" :stroke-width="2.2" />
      <span><strong>Пробный тест.</strong> Результат никуда не записывается и попытки не тратит — проверьте себя перед экзаменом.</span>
    </div>

    <div v-if="loading" class="space-y-3">
      <span class="skel" style="width: 100%; height: 10rem; border-radius: 0.9rem;" />
    </div>

    <div v-else-if="loadError" class="panel text-center text-gray-500">{{ loadError }}</div>

    <template v-else>
      <!-- Итог проверки -->
      <section v-if="result" class="summary" :class="result.passed ? 'summary--ok' : 'summary--bad'" aria-live="polite">
        <div class="summary__score">{{ result.score_percent }}%</div>
        <div>
          <div class="summary__title">{{ result.passed ? 'Вы бы сдали экзамен' : 'Пока не хватает до проходного балла' }}</div>
          <div class="summary__text">
            Верно {{ result.score }} из {{ result.max_score }}, проходной балл — {{ result.pass_score }}%.
            <template v-if="!result.show_correct_answers"> Правильные ответы в этом тесте не показываются.</template>
          </div>
        </div>
      </section>

      <div v-else class="test-bar">
        <div class="test-bar__row">
          <span class="test-bar__count">{{ answered }} / {{ total }} ответов</span>
        </div>
        <div class="progress" role="progressbar" :aria-valuenow="answered" aria-valuemin="0" :aria-valuemax="total">
          <span class="progress__fill" :style="{ width: total ? `${(answered / total) * 100}%` : '0%' }" />
        </div>
      </div>

      <form @submit.prevent="check">
        <div
          v-for="(q, idx) in questions" :key="q.id" :id="`q-${q.id}`"
          class="question" :class="questionClass(q)"
          role="radiogroup" :aria-labelledby="`q-title-${q.id}`"
        >
          <div class="question__head">
            <span class="question__num">
              Вопрос {{ idx + 1 }} из {{ total }}
              <template v-if="review[q.id]">
                · <span :class="review[q.id].is_correct ? 'text-ok' : 'text-bad'">{{ review[q.id].is_correct ? 'верно' : (answers[q.id] ? 'неверно' : 'нет ответа') }}</span>
              </template>
            </span>
            <span :id="`q-title-${q.id}`" class="question__text">{{ q.text }}</span>
          </div>
          <img v-if="q.image_url" :src="q.image_url" alt="Рисунок к вопросу" class="question__img" />
          <div class="options">
            <label v-for="opt in q.options" :key="opt.id" class="option" :class="optionClass(q, opt)">
              <input v-model="answers[q.id]" type="radio" :name="q.id" :value="opt.id" class="option__input" :disabled="!!result" />
              <span class="option__dot" aria-hidden="true" />
              <span class="option__text">{{ opt.text }}</span>
              <CircleCheck v-if="isRight(q, opt)" :size="18" class="option__mark text-ok" aria-label="Правильный ответ" />
            </label>
          </div>
        </div>

        <div class="submit-bar">
          <template v-if="!result">
            <span class="submit-bar__hint">{{ unanswered ? `Без ответа: ${unanswered}` : 'Все вопросы отвечены' }}</span>
            <button type="submit" :disabled="checking" class="submit-bar__btn">
              <Loader2 v-if="checking" :size="18" class="animate-spin" />
              {{ checking ? 'Проверяем…' : 'Проверить' }}
            </button>
          </template>
          <template v-else>
            <RouterLink :to="`/my/courses/${route.params.id}`" class="submit-bar__link">К курсу</RouterLink>
            <button type="button" class="submit-bar__btn" @click="load">
              <RotateCcw :size="18" /> Пройти ещё раз
            </button>
          </template>
        </div>
      </form>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { ChevronLeft, CircleCheck, FlaskConical, Loader2, RotateCcw } from 'lucide-vue-next'
import api from '@/services/api'
import { useToast, apiErrorMessage } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'

const route = useRoute()
const toast = useToast()
const { confirm } = useConfirm()

const loading = ref(true)
const loadError = ref('')
const checking = ref(false)
const questions = ref([])
const answers = ref({})
const result = ref(null)

const review = computed(() => Object.fromEntries((result.value?.review || []).map(r => [r.question_id, r])))
const total = computed(() => questions.value.length)
const answered = computed(() => questions.value.filter(q => answers.value[q.id]).length)
const unanswered = computed(() => total.value - answered.value)

onMounted(load)

async function load() {
  loading.value = true
  loadError.value = ''
  result.value = null
  answers.value = {}
  try {
    const { data } = await api.get(`/learner/me/courses/${route.params.id}/practice`, { params: { test_id: route.query.test } })
    questions.value = data.questions
    if (!data.questions.length) loadError.value = 'В тесте этого курса пока нет вопросов.'
  } catch (e) {
    loadError.value = apiErrorMessage(e)
  } finally {
    loading.value = false
    window.scrollTo({ top: 0 })
  }
}

async function check() {
  if (checking.value) return
  if (unanswered.value) {
    const ok = await confirm({
      message: `Без ответа ${unanswered.value} из ${total.value}. Они будут засчитаны как неверные. Проверить?`,
      confirmText: 'Проверить',
      cancelText: 'Вернуться к вопросам',
    })
    if (!ok) return
  }
  checking.value = true
  try {
    const payload = questions.value.map(q => ({ question_id: q.id, option_id: answers.value[q.id] || null }))
    const { data } = await api.post(`/learner/me/courses/${route.params.id}/practice/check`, { answers: payload }, { params: { test_id: route.query.test } })
    result.value = data
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (e) {
    toast.error(apiErrorMessage(e))
  } finally {
    checking.value = false
  }
}

function isRight(q, opt) {
  return !!review.value[q.id]?.correct_option_ids.includes(opt.id)
}

function questionClass(q) {
  const r = review.value[q.id]
  if (!r) return ''
  return r.is_correct ? 'question--ok' : 'question--bad'
}

function optionClass(q, opt) {
  const selected = answers.value[q.id] === opt.id
  const r = review.value[q.id]
  if (!r) return { 'is-selected': selected }
  return {
    'is-right': isRight(q, opt),
    'is-wrong': selected && !r.is_correct,
    'is-selected': selected && r.is_correct,
  }
}
</script>

<style scoped>
.back-link {
  display: inline-flex; align-items: center; gap: 0.15rem; margin-bottom: 0.75rem;
  font-size: 0.875rem; font-weight: 500; color: #1f4f96; text-decoration: none;
}
.back-link:hover { text-decoration: underline; }

.practice-note {
  display: flex; gap: 0.6rem; align-items: flex-start;
  padding: 0.75rem 0.9rem; margin-bottom: 0.85rem;
  border-radius: 0.75rem; background: #f3efff; color: #4c2a9e;
  font-size: 0.875rem; line-height: 1.45;
}
.practice-note svg { flex-shrink: 0; margin-top: 0.1rem; }

.panel { background: #fff; border: 1px solid #e7e9ee; border-radius: 0.9rem; padding: 1.25rem; }

.summary {
  display: flex; align-items: center; gap: 1rem;
  padding: 1rem 1.15rem; margin-bottom: 0.85rem; border-radius: 0.9rem;
}
.summary--ok { background: #e7f6ee; color: #11683f; }
.summary--bad { background: #fdecec; color: #a12a1f; }
.summary__score { font-size: 2rem; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; }
.summary__title { font-weight: 700; }
.summary__text { font-size: 0.875rem; color: #374151; margin-top: 0.15rem; text-wrap: pretty; }

.test-bar {
  position: sticky; top: 3.5rem; z-index: 20;
  margin: 0 -1rem 1rem; padding: 0.7rem 1rem 0.6rem;
  background: rgba(246, 247, 249, 0.95); backdrop-filter: blur(6px);
  border-bottom: 1px solid #e7e9ee;
}
@media (min-width: 640px) { .test-bar { margin: 0 -1.5rem 1.25rem; padding: 0.8rem 1.5rem 0.7rem; } }
.test-bar__row { display: flex; align-items: center; justify-content: space-between; }
.test-bar__count { font-size: 0.875rem; font-weight: 600; color: #1f3a5c; font-variant-numeric: tabular-nums; }
.progress { margin-top: 0.55rem; height: 4px; border-radius: 999px; background: #e3e7ee; overflow: hidden; }
.progress__fill { display: block; height: 100%; background: #6d4bd8; border-radius: inherit; transition: width 0.25s ease; }

.question {
  background: #fff; border: 1px solid #e7e9ee; border-radius: 0.9rem;
  padding: 1rem 1rem 1.05rem; margin: 0 0 0.75rem; min-width: 0; scroll-margin-top: 7rem;
}
@media (min-width: 640px) { .question { padding: 1.25rem 1.4rem; } }
.question--ok { box-shadow: inset 3px 0 0 #16a34a; }
.question--bad { box-shadow: inset 3px 0 0 #e5484d; }
.question__head { display: flex; flex-direction: column; gap: 0.3rem; margin-bottom: 0.8rem; }
.question__num { font-size: 0.72rem; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; color: #8a93a3; }
.question__text { font-size: 1rem; font-weight: 600; line-height: 1.45; color: #101828; text-wrap: pretty; }
.question__img { display: block; max-width: 11rem; max-height: 11rem; margin: 0 0 0.75rem; border-radius: 0.4rem; border: 1px solid #e5e7eb; background: #fff; }
.text-ok { color: #11683f; }
.text-bad { color: #b42318; }

.options { display: flex; flex-direction: column; gap: 0.5rem; }
.option {
  position: relative; display: flex; align-items: flex-start; gap: 0.75rem;
  padding: 0.8rem 0.9rem; min-height: 3rem;
  border: 1.5px solid #e3e7ee; border-radius: 0.7rem; cursor: pointer;
  transition: border-color 0.12s ease, background-color 0.12s ease;
}
.option:hover { border-color: #c9d3e3; }
.option.is-selected { border-color: #6d4bd8; background: #f5f1ff; }
.option.is-right { border-color: #16a34a; background: #ecf8f0; }
.option.is-wrong { border-color: #e5484d; background: #fdf0f0; }
.option__input { position: absolute; opacity: 0; width: 1px; height: 1px; }
.option__input:disabled + .option__dot { opacity: 0.9; }
.option:has(.option__input:disabled) { cursor: default; }
.option__dot {
  width: 1.15rem; height: 1.15rem; margin-top: 0.1rem; flex-shrink: 0;
  border-radius: 999px; border: 2px solid #b4bccb; background: #fff;
}
.option.is-selected .option__dot { border-color: #6d4bd8; box-shadow: inset 0 0 0 3px #fff, inset 0 0 0 10px #6d4bd8; }
.option.is-wrong .option__dot { border-color: #e5484d; box-shadow: inset 0 0 0 3px #fff, inset 0 0 0 10px #e5484d; }
.option:has(.option__input:focus-visible) { outline: 2px solid #6d4bd8; outline-offset: 2px; }
.option__text { font-size: 0.95rem; line-height: 1.45; color: #1f2937; flex: 1; }
.option__mark { flex-shrink: 0; margin-top: 0.15rem; }

.submit-bar {
  position: sticky; bottom: 0; z-index: 20;
  margin: 1rem -1rem 0; padding: 0.75rem 1rem calc(0.75rem + env(safe-area-inset-bottom));
  display: flex; align-items: center; justify-content: space-between; gap: 0.75rem;
  background: rgba(255, 255, 255, 0.96); backdrop-filter: blur(6px);
  border-top: 1px solid #e7e9ee;
}
@media (min-width: 640px) {
  .submit-bar { margin: 1rem 0 0; bottom: 1rem; border: 1px solid #e7e9ee; border-radius: 0.9rem; padding: 0.75rem 1rem; box-shadow: 0 8px 24px -14px rgba(16, 24, 40, 0.35); }
}
.submit-bar__hint { font-size: 0.85rem; color: #6b7280; }
.submit-bar__link { font-size: 0.9rem; font-weight: 600; color: #1f4f96; padding: 0.5rem 0.25rem; }
.submit-bar__btn {
  display: inline-flex; align-items: center; gap: 0.5rem;
  padding: 0.75rem 1.25rem; border-radius: 0.7rem;
  background: #6d4bd8; color: #fff; font-weight: 650; white-space: nowrap;
}
.submit-bar__btn:hover:not(:disabled) { background: #5b3cc4; }
.submit-bar__btn:disabled { opacity: 0.6; }
.submit-bar__btn:focus-visible { outline: 2px solid #6d4bd8; outline-offset: 2px; }
</style>
