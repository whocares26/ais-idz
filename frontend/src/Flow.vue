<script setup lang="ts">
defineProps<{ items: {name: string; note?: string}[]; title: string }>()
</script>
<template>
  <ol class="flow" :aria-label="title">
    <li v-for="(item, index) in items" :key="item.name">
      <span class="flow-index" aria-hidden="true">{{ index + 1 }}</span>
      <div><strong>{{ item.name }}</strong><small v-if="item.note">{{ item.note }}</small></div>
    </li>
  </ol>
</template>
