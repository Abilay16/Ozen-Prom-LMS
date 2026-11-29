<template>
  <!-- Логотип установки (если задан в настройках сервера), иначе — щит. -->
  <span v-if="appConfig.org_logo_url && !broken" class="brand-logo" :style="box">
    <img :src="appConfig.org_logo_url" :alt="appConfig.org_short_name" @error="broken = true" />
  </span>
  <span v-else :class="iconClass" :style="box"><ShieldCheck :size="Math.round(size * 0.56)" :stroke-width="2.2" /></span>
</template>

<script setup>
import { ref, computed } from 'vue'
import { ShieldCheck } from 'lucide-vue-next'
import { appConfig } from '@/services/appConfig'

const props = defineProps({
  size: { type: Number, default: 32 },
  // Классы плашки со щитом — у каждой шапки свои цвета.
  iconClass: { type: String, default: '' },
})

const broken = ref(false)
const box = computed(() => ({ width: `${props.size}px`, height: `${props.size}px` }))
</script>

<style scoped>
.brand-logo {
  display: inline-grid;
  place-items: center;
  flex-shrink: 0;
  border-radius: 0.5rem;
  background: #fff;
  padding: 2px;
  overflow: hidden;
}
.brand-logo img { max-width: 100%; max-height: 100%; object-fit: contain; }
</style>
