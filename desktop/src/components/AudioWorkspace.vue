<script setup lang="ts">
import type { Command, Mode, VoiceReport } from "../engine"

defineProps<{
  page: "voice" | "comparison"
  input?: number
  mode: Mode
  busy: boolean
  profile: boolean
  saved?: string | null
  report?: VoiceReport | null
}>()
const emit = defineEmits<{ command: [command: Command] }>()
function remove() {
  if (window.confirm("移除本机的本人声音样本？已有对比录音会保留。")) emit("command", { name: "voice_remove" })
}
</script>

<template>
  <div v-if="page === 'voice'" class="device-grid">
    <article class="card action-card">
      <h2>添加声音样本</h2>
      <p>在安静环境连续说话 8 秒，或导入至少 3 秒、只有本人说话的 WAV。</p>
      <div class="source">
        <button class="primary" :disabled="busy || input === undefined" @click="emit('command', { name: 'voice_enroll', inputId: input! })">录入我的声音</button>
        <button :disabled="busy" @click="emit('command', { name: 'voice_import' })">导入 WAV</button>
      </div>
    </article>
    <article class="card action-card">
      <h2>样本管理</h2>
      <p>{{ profile ? "本人声音样本已就绪" : "还没有声音样本。" }}</p>
      <ul v-if="report" class="report">
        <li>有效声音 {{ report.active_audio_seconds.toFixed(2) }} 秒</li>
        <li>音量 {{ report.selected_rms_dbfs.toFixed(1) }} dBFS</li>
        <li v-for="warning in report.warnings" :key="warning">{{ warning }}</li>
      </ul>
      <div class="source">
        <button :disabled="busy || !profile" @click="emit('command', { name: 'voice_report' })">质量报告</button>
        <button :disabled="busy || !profile" @click="remove">移除样本</button>
      </div>
    </article>
  </div>
  <div v-else class="device-grid">
    <article class="card action-card">
      <h2>录音来源</h2>
      <p>可录制 12 秒或导入最长 2 分钟的 WAV。原声与处理结果会保存到本机。</p>
      <div class="source">
        <button class="primary" :disabled="busy || !profile || input === undefined" @click="emit('command', { name: 'comparison_record', inputId: input!, mode })">录制 12 秒</button>
        <button :disabled="busy || !profile" @click="emit('command', { name: 'comparison_import', mode })">导入 WAV</button>
      </div>
      <p v-if="!profile">请先在「我的声音」准备本人声音样本。</p>
    </article>
    <article class="card action-card">
      <h2>回放与重新处理</h2>
      <p>{{ saved ? "最近一次录音 · " + saved : "还没有对比录音。" }}</p>
      <div class="source">
        <button :disabled="busy || !saved" @click="emit('command', { name: 'comparison_raw' })">播放原声</button>
        <button :disabled="busy || !saved" @click="emit('command', { name: 'comparison_processed' })">播放处理后</button>
        <button :disabled="busy || !saved || !profile" @click="emit('command', { name: 'comparison_repeat', mode })">用当前模式重新处理</button>
        <button class="quiet" :disabled="!saved" @click="emit('command', { name: 'comparison_folder' })">打开录音文件夹</button>
      </div>
    </article>
  </div>
</template>
