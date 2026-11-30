<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue"
import { invoke } from "@tauri-apps/api/core"
import brandIcon from "../../muter/assets/muter.png"
import MonitorPanel from "./components/MonitorPanel.vue"
import DevicePanel from "./components/DevicePanel.vue"
import AudioWorkspace from "./components/AudioWorkspace.vue"
import { useEngine, type Mode } from "./engine"

const pages = [
  { id: "monitor", label: "会议控制台" },
  { id: "voice", label: "我的声音" },
  { id: "comparison", label: "对比录音" },
  { id: "devices", label: "音频设备" },
  { id: "metrics", label: "性能诊断" },
] as const

const { status, inputId, pending, problem, send, refresh } = useEngine()
interface StartupSettings { enabled: boolean; automatic: boolean; current: boolean }
const startup = ref<StartupSettings>()
const startupPending = ref(false)
const page = ref<typeof pages[number]["id"]>("monitor")
const theme = ref(localStorage.getItem("clearmic-theme") === "dark" ? "dark" : "light")
watch(theme, value => {
  document.documentElement.dataset.theme = value
  localStorage.setItem("clearmic-theme", value)
}, { immediate: true })
const active = computed(() => !!status.value && status.value.session !== "idle")
const input = computed(() => status.value?.inventory.inputs.find(device => device.id === inputId.value)?.name)
const metrics = computed(() => status.value?.meters)
const recording = computed(() => status.value?.kind === "monitor")
const modes = [
  { id: "int8", label: "人声隔离", tip: "VoxLock INT8 · 默认模式，适合日常会议。" },
  { id: "strong", label: "加强人声隔离", tip: "进一步压低非本人语音，额外前视约 160 ms。" },
  { id: "focus", label: "声纹复核（实验）", tip: "用声纹复核提取结果，额外前视约 160 ms。" },
  { id: "fp32", label: "人声隔离 · FP32", tip: "使用浮点模型，通常占用更多 CPU。" },
] as const
const selected = ref<Mode>("int8")
const buffer = ref(80)
const busy = computed(() => active.value || pending.value || !!status.value?.job)
const mode = computed(() => modes.find(item => item.id === (status.value?.mode ?? selected.value)) ?? modes[0])
const canStart = computed(() => !!status.value?.profilePresent && inputId.value !== undefined)

function start(conference: boolean) {
  if (inputId.value !== undefined) {
    void send({ name: conference ? "start_conference" : "start_monitor", inputId: inputId.value,
      mode: selected.value, buffer: buffer.value })
  }
}

function toggleMeeting() {
  if (status.value?.kind === "conference") {
    void send({ name: "conference_source", original: !status.value.original })
  } else start(true)
}

function toggleMonitor() {
  if (recording.value) void send({ name: "stop_monitor" })
  else start(false)
}

async function readStartup() {
  if (startupPending.value) return
  try {
    startup.value = await invoke<StartupSettings>("audio_engine", { command: { name: "startup_get" } })
  } catch (error) {
    problem.value = String(error)
  }
}

async function saveStartup(enabled: boolean, automatic: boolean) {
  if (startupPending.value || !startup.value) return
  startupPending.value = true
  problem.value = ""
  try {
    startup.value = await invoke<StartupSettings>("audio_engine", {
      command: { name: "startup_save", enabled, automatic: enabled && automatic },
    })
  } catch (error) {
    problem.value = String(error)
  } finally {
    startupPending.value = false
  }
}

function trayAction(event: Event) {
  const action = (event as CustomEvent<string>).detail
  switch (action) {
    case "meeting": toggleMeeting(); break
    case "mute": void send({ name: "conference_pause", paused: !status.value?.paused }); break
    case "disconnect": void send({ name: "stop_monitor" }); break
    case "monitor": toggleMonitor(); break
    case "original":
    case "clean": void send({ name: "monitor_source", original: action === "original" }); break
    case "settings": page.value = "devices"; break
    case "refresh": void refresh(); break
    case "diagnostics": page.value = "metrics"; void send({ name: "diagnostics_export" }); break
    case "startup": void saveStartup(!startup.value?.enabled, false); break
    case "automatic":
      if (startup.value?.enabled) void saveStartup(true, !startup.value.automatic);
      break
    case "int8":
    case "focus":
    case "strong":
    case "fp32": if (!busy.value) selected.value = action; break
  }
}

const trayState = computed(() => JSON.stringify({
  idle: status.value?.session === "idle" && !status.value.job,
  canStart: canStart.value,
  cableReady: !!status.value?.inventory.cablePresent,
  meeting: status.value?.kind === "conference",
  listening: recording.value,
  paused: !!status.value?.paused,
  original: !!status.value?.original,
  mode: mode.value.id,
  startupReady: !!startup.value && !startupPending.value,
  startupEnabled: !!startup.value?.enabled,
  startupAutomatic: !!startup.value?.automatic,
  available: !!status.value && !status.value.job &&
    (status.value.session === "idle" || status.value.session === "monitoring"),
}))
watch(trayState, state => {
  void invoke("tray_update", { state: JSON.parse(state) }).catch(error => console.warn("Tray state update failed", error))
}, { immediate: true })
onMounted(() => {
  window.addEventListener("clearmic-tray", trayAction)
  window.addEventListener("focus", readStartup)
  void readStartup()
})
onUnmounted(() => {
  window.removeEventListener("clearmic-tray", trayAction)
  window.removeEventListener("focus", readStartup)
})
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand"><img :src="brandIcon" alt="" width="40" height="40"><strong>ClearMic</strong></div>
      <nav aria-label="主导航">
        <button v-for="item in pages" :key="item.id" class="nav-item"
          :aria-current="page === item.id ? 'page' : undefined" @click="page = item.id">
          <svg v-if="item.id === 'monitor'" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18m-12 4H6m8 0v4m4-4v4"/></svg>
          <svg v-else-if="item.id === 'voice'" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1m-7 8v3m-3 0h6"/></svg>
          <svg v-else-if="item.id === 'comparison'" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3h6l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm6 0v5h5M9 14h6m-6 3h6"/></svg>
          <svg v-else-if="item.id === 'devices'" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3v5m6-5v5M6 8h10v3a5 5 0 0 1-10 0zm5 8v1a4 4 0 0 0 4 4h5"/></svg>
          <svg v-else viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4v16h16M7 15l4-5 4 2 5-7"/></svg>
          {{ item.label }}
        </button>
      </nav>
    </aside>
    <div class="workspace">
      <header class="toolbar">
        <div v-if="status?.job" class="notice toolbar-message"><span role="status" :title="status.job">{{ status.job }}</span><button :disabled="pending" @click="send({ name: 'job_cancel' })">取消</button></div>
        <div v-else-if="problem || status?.error" class="notice error toolbar-message" role="alert">
          <span :title="problem || status?.error || undefined">{{ problem || status?.error }}</span>
          <button v-if="!status" @click="refresh">重新连接</button>
        </div>
        <div v-else-if="status?.notice && page !== 'monitor'" class="notice toolbar-message" role="status"><span :title="status.notice">{{ status.notice }}</span></div>
        <div v-else class="breadcrumb"><strong>{{ pages.find(item => item.id === page)?.label }}</strong></div>
        <div class="toolbar-actions">
          <span class="badge"><span class="status-dot"></span>桌面预览</span>
          <button class="theme-button" :aria-label="theme === 'dark' ? '浅色外观' : '深色外观'" :title="theme === 'dark' ? '浅色外观' : '深色外观'" @click="theme = theme === 'dark' ? 'light' : 'dark'">
            <svg v-if="theme === 'light'" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.7 15.2A8.8 8.8 0 0 1 8.8 3.3 9 9 0 1 0 20.7 15.2Z"/></svg>
            <svg v-else viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>
          </button>
        </div>
      </header>
      <main>
        <Transition name="page" mode="out-in">
          <section :key="page">
            <template v-if="page === 'monitor'">
              <header class="page-title dashboard-title"><h1>会议控制台</h1><p>先戴上耳机试听，再把处理后的声音送进会议。</p></header>
              <div class="dashboard">
                <MonitorPanel :ready="!!status" :kind="status?.kind ?? null" :session="status?.session ?? 'idle'"
                  :pending="pending || !!status?.job" :can-start="canStart"
                  :meters="metrics" :original="status?.original ?? false" :paused="status?.paused ?? false" :recovering="status?.recovering ?? false"
                  @meeting="toggleMeeting" @pause="send({ name: 'conference_pause', paused: !status?.paused })"
                  @stop="send({ name: 'stop_monitor' })"/>
                <article class="card path">
                  <div class="panel-head"><h2>信号路径</h2><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3v5m6-5v5M6 8h10v3a5 5 0 0 1-10 0zm5 8v1a4 4 0 0 0 4 4h5"/></svg></div>
                  <dl>
                    <div><span class="step-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1m-7 8v3m-3 0h6"/></svg></span><dt>麦克风输入</dt><dd :title="input">{{ input || "—" }}</dd></div>
                    <div><span class="step-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12h2m2-4v8m4-13v18m4-15v12m4-9v6m2-3h2"/></svg></span><dt>ClearMic 处理</dt><dd>{{ status?.original ? "原声直通" : mode.label }}</dd></div>
                    <div><span class="step-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3v5m6-5v5M6 8h10v3a5 5 0 0 1-10 0zm5 8v1a4 4 0 0 0 4 4h5"/></svg></span><dt>{{ recording ? "试听输出" : "会议软件的麦克风" }}</dt><dd :title="status?.monitorOutput || undefined">{{ status?.monitorOutput || (status?.inventory.cablePresent ? "CABLE Output" : "虚拟设备未就绪") }}</dd></div>
                  </dl>
                  <button class="quiet" @click="page = 'devices'">管理音频设备 <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg></button>
                </article>
                <article class="card mode-card">
                  <div class="panel-head"><div><h2>声音处理</h2><p>{{ status?.profilePresent ? "本人声音样本已就绪" : "需要本人声音样本" }}</p></div><button class="quiet" @click="page = 'voice'">管理样本 <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg></button></div>
                  <div class="mode-grid" role="group" aria-label="处理模式">
                    <button v-for="item in modes" :key="item.id" :aria-pressed="item.id === mode.id" :disabled="busy" @click="selected = item.id"><span class="radio-mark" aria-hidden="true"></span>{{ item.label }}</button>
                  </div>
                  <p class="mode-tip">{{ active ? "停止当前会话后可切换处理模式。" : mode.tip }}</p>
                </article>
                <article class="card listening">
                  <div class="panel-head"><div><h2>实时试听</h2><p>用耳机比较原声与处理后。</p></div><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 15v-3a9 9 0 0 1 18 0v3M8 20H5a2 2 0 0 1-2-2v-2a2 2 0 0 1 2-2h3zm8 0h3a2 2 0 0 0 2-2v-2a2 2 0 0 0-2-2h-3z"/></svg></div>
                  <button class="primary" :disabled="pending || !!status?.job || (recording ? status?.session !== 'monitoring' : active || !canStart)" @click="toggleMonitor"><svg class="button-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 15v-3a9 9 0 0 1 18 0v3M8 20H5a2 2 0 0 1-2-2v-2a2 2 0 0 1 2-2h3zm8 0h3a2 2 0 0 0 2-2v-2a2 2 0 0 0-2-2h-3z"/></svg>{{ recording ? "停止实时试听" : "开启实时试听" }}</button>
                  <div class="listen-source" role="group" aria-label="试听来源">
                    <button :aria-pressed="recording && !!status?.original" :disabled="pending || !recording || status?.session !== 'monitoring'" @click="send({ name: 'monitor_source', original: true })">原声</button>
                    <button :aria-pressed="recording && !status?.original" :disabled="pending || !recording || status?.session !== 'monitoring'" @click="send({ name: 'monitor_source', original: false })">处理后</button>
                  </div>
                </article>
              </div>
              <footer class="dashboard-foot"><span>{{ status?.inventory.cablePresent ? "虚拟麦克风就绪" : "虚拟麦克风未就绪" }}</span><span>{{ status && !status.profilePresent ? "请先录入或导入本人声音" : "实时音频在本机处理" }}</span></footer>
            </template>
            <template v-else-if="page === 'voice' || page === 'comparison'">
              <header class="page-title"><h1>{{ page === "voice" ? "我的声音" : "对比录音" }}</h1><p>{{ page === "voice" ? "准备一段只有你讲话的声音样本。" : "用同一段录音比较原声与处理后的声音。" }}</p></header>
              <AudioWorkspace :page="page" :input="inputId" :mode="mode.id" :busy="busy || !status"
                :profile="!!status?.profilePresent" :saved="status?.comparison" :report="status?.voiceReport" @command="send"/>
            </template>
            <template v-else-if="page === 'devices'">
              <header class="page-title"><h1>音频设备</h1><p>管理用于实时试听的 Windows 设备。</p></header>
              <DevicePanel v-model="inputId" :inputs="status?.inventory.inputs ?? []"
                :outputs="status?.inventory.outputs ?? []" :cable="status?.inventory.cablePresent"
                :disabled="busy" @refresh="refresh">
                <section class="startup-controls" aria-labelledby="startup-heading">
                  <h2 id="startup-heading">登录启动</h2>
                  <button class="startup-switch" role="switch" :aria-checked="!!startup?.enabled" :disabled="!startup || startupPending"
                    @click="saveStartup(!startup?.enabled, false)">登录 Windows 时启动 ClearMic</button>
                  <button class="startup-switch" role="switch" :aria-checked="!!startup?.automatic" :disabled="!startup?.enabled || startupPending"
                    @click="saveStartup(true, !startup?.automatic)">登录后自动开启会议降噪</button>
                  <p v-if="startup?.enabled && !startup.current">当前由另一版本启动。<button class="quiet" :disabled="startupPending" @click="saveStartup(true, !!startup?.automatic)">改由此版本启动</button></p>
                  <p v-else>只开第一项会在托盘待命。两项都开，样本和设备就绪后会自动连接会议麦克风。</p>
                </section>
              </DevicePanel>
            </template>
            <template v-else>
              <header class="page-title"><h1>性能诊断</h1><p>实时试听期间显示音频引擎的测量值。</p></header>
              <div class="diagnose-layout"><div><div class="metrics">
                <article class="card"><h2>推理 P95</h2><strong>{{ metrics?.p95.toFixed(1) ?? "—" }}</strong><small>ms</small></article>
                <article class="card"><h2>当前输出缓冲</h2><strong>{{ metrics?.buffer_ms.toFixed(1) ?? "—" }}</strong><small>ms</small></article>
                <article class="card"><h2>输出欠载</h2><strong>{{ metrics?.underruns ?? "—" }}</strong><small>次</small></article>
              </div>
              <p class="footnote">推理和缓冲各自计量，不代表端到端延迟。</p></div>
              <article class="card action-card">
                <h2>缓冲与诊断报告</h2>
                <label class="field">输出缓冲<select v-model.number="buffer" :disabled="busy"><option :value="60">低延迟 · 60 ms</option><option :value="80">均衡 · 80 ms</option><option :value="160">稳健 · 160 ms</option></select></label>
                <button :disabled="pending || !!status?.job" @click="send({ name: 'diagnostics_export' })">导出诊断</button>
              </article>
              </div>
            </template>
          </section>
        </Transition>
      </main>
    </div>
  </div>
</template>
