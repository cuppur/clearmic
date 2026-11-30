<script setup lang="ts">
import { computed, ref, watch } from "vue"
import type { Endpoint } from "../engine"

const props = defineProps<{ inputs: Endpoint[]; outputs: Endpoint[]; cable?: boolean; disabled: boolean }>()
defineEmits<{ refresh: [] }>()
const selected = defineModel<number>()
const outputsPerPage = 4
const page = ref(0)
const pageCount = computed(() => Math.max(1, Math.ceil(props.outputs.length / outputsPerPage)))
const visibleOutputs = computed(() => props.outputs.slice(page.value * outputsPerPage, (page.value + 1) * outputsPerPage))
watch(pageCount, count => { page.value = Math.min(page.value, count - 1) })
</script>

<template>
  <div class="device-grid">
    <article class="card">
      <h2>实体设备</h2>
      <label class="field">麦克风输入
        <select v-model="selected" :disabled="disabled || !inputs.length">
          <option v-if="!inputs.length" :value="undefined">未检测到实体麦克风</option>
          <option v-for="device in inputs" :key="device.id" :value="device.id">{{ device.name }}</option>
        </select>
      </label>
      <h3>实体播放设备</h3>
      <ul v-if="outputs.length" class="devices">
        <li v-for="device in visibleOutputs" :key="device.id" :title="device.name">{{ device.name }}</li>
      </ul>
      <p v-else>未检测到实体播放设备。</p>
      <div class="source device-actions">
        <button :disabled="disabled" @click="$emit('refresh')">刷新设备</button>
        <template v-if="pageCount > 1">
          <button :disabled="page === 0" @click="page--">上一组</button>
          <span class="page-count">{{ page + 1 }} / {{ pageCount }}</span>
          <button :disabled="page + 1 === pageCount" @click="page++">下一组</button>
        </template>
      </div>
    </article>
    <article class="card">
      <h2>虚拟麦克风</h2>
      <p>{{ cable === undefined ? "等待检查" : cable ? "检测到 VB-CABLE 的输入与输出端点。" : "未检测到完整的 VB-CABLE 端点。" }}</p>
      <p class="footnote">会议软件中的麦克风设备为 CABLE Output。</p>
      <slot />
    </article>
  </div>
</template>
