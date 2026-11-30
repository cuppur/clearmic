<script setup lang="ts">
import { computed } from "vue"
import type { Meters } from "../engine"
import LevelHistory from "./LevelHistory.vue"

const props = defineProps<{
  ready: boolean
  kind: "conference" | "monitor" | null
  session: "idle" | "starting" | "monitoring" | "stopping"
  pending: boolean
  canStart: boolean
  meters?: Meters | null
  original: boolean
  paused: boolean
  recovering: boolean
}>()
defineEmits<{ meeting: []; pause: []; stop: [] }>()
const running = computed(() => props.session === "monitoring")
const stateLabel = computed(() => {
  if (!props.ready) return "等待音频引擎"
  if (props.session === "starting") return "正在连接"
  if (props.session === "stopping") return "正在停止"
  if (props.recovering) return "麦克风重连中"
  if (props.kind === "monitor") return "实时试听中"
  if (props.kind !== "conference") return "待连接"
  return props.paused ? "已暂停传声" : props.original ? "正在传原声" : "会议降噪中"
})
const actionLabel = computed(() => {
  if (props.kind !== "conference" || !running.value) return "开启会议降噪"
  return props.original ? "开启降噪" : "关闭降噪 · 传原声"
})
</script>

<template>
  <article class="card signal">
    <header class="signal-header">
      <div><h2>会议麦克风</h2><p>{{ kind === "monitor" ? "声音仅送往耳机。" : "会议软件请选择 CABLE Output。" }}</p></div>
      <span class="badge" :data-live="running" :data-paused="paused || recovering" role="status"><span class="status-dot"></span>{{ stateLabel }}</span>
    </header>
    <div class="scope">
      <LevelHistory label="输入 · 原声" :value="meters?.input" :envelope="meters?.inputEnvelope" color="#79a9ff"/>
      <LevelHistory :label="paused ? '输出 · 静音' : original ? '输出 · 原声' : '输出 · 处理后'" :value="meters?.output" :envelope="meters?.outputEnvelope" color="#5be0b0"/>
    </div>
    <div class="scope-axis" aria-hidden="true"><span>−4 s</span><span>−3 s</span><span>−2 s</span><span>−1 s</span><span>现在</span></div>
    <div class="controls">
      <div class="source">
        <button class="primary" :disabled="pending || (kind !== 'conference' && !canStart) || (kind !== null && !running) || kind === 'monitor'" @click="$emit('meeting')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v8m-5.7-5A8 8 0 1 0 17.7 6"/></svg>{{ actionLabel }}</button>
        <button :disabled="pending || kind !== 'conference' || !running" @click="$emit('pause')"><svg viewBox="0 0 24 24" aria-hidden="true"><path v-if="paused" d="m8 5 12 7-12 7z"/><path v-else d="M9 5v14m6-14v14"/></svg>{{ paused ? "恢复传声" : "暂停传声" }}</button>
      </div>
      <button v-if="kind === 'conference'" class="quiet" :disabled="pending || !running" @click="$emit('stop')">断开会议麦克风</button>
    </div>
  </article>
</template>
