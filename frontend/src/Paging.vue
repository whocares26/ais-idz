<script setup lang="ts">
import { number } from './data'
defineProps<{page: number; total: number; size: number}>()
defineEmits<{change: [page: number]}>()
</script>
<template><div v-if="total" class="pagination"><span>{{ number((page-1)*size+1) }}–{{ number(Math.min(page*size,total)) }} из {{ number(total) }}</span><div><button :disabled="page <= 1" @click="$emit('change',page-1)">Назад</button><button :disabled="page*size >= total" @click="$emit('change',page+1)">Далее</button></div></div></template>
