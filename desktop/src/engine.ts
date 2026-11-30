import { invoke } from "@tauri-apps/api/core"
import { onMounted, onUnmounted, ref } from "vue"
import type { Envelope } from "./waveform"

export type Mode = "int8" | "focus" | "strong" | "fp32"

export type Command =
  | { name: "status" | "refresh" | "stop_monitor" | "job_cancel" | "voice_import" | "voice_report" | "voice_remove"
      | "comparison_raw" | "comparison_processed" | "comparison_folder" | "diagnostics_export" }
  | { name: "start_monitor" | "start_conference"; inputId: number; mode: Mode; buffer: number }
  | { name: "monitor_source" | "conference_source"; original: boolean }
  | { name: "conference_pause"; paused: boolean }
  | { name: "voice_enroll"; inputId: number }
  | { name: "comparison_record"; inputId: number; mode: Mode }
  | { name: "comparison_import" | "comparison_repeat"; mode: Mode }

export interface VoiceReport {
  active_audio_seconds: number
  selected_rms_dbfs: number
  warnings: string[]
}

export interface Endpoint {
  id: number
  name: string
  preferred: boolean
}

export interface Meters {
  sequence: number
  input: number
  output: number
  p95: number
  buffer_ms: number
  underruns: number
  inputEnvelope?: Envelope
  outputEnvelope?: Envelope
}

interface EngineStatus {
  appVersion: string
  profilePresent: boolean
  inventory: { inputs: Endpoint[]; outputs: Endpoint[]; cablePresent: boolean }
  session: "idle" | "starting" | "monitoring" | "stopping"
  kind: "conference" | "monitor" | null
  mode: Mode | null
  monitorOutput: string | null
  original: boolean
  paused: boolean
  recovering: boolean
  meters: Meters | null
  error: string | null
  job: string | null
  notice: string | null
  comparison: string | null
  voiceReport: VoiceReport | null
}

export function useEngine() {
  const status = ref<EngineStatus>()
  const inputId = ref<number>()
  const pending = ref(false)
  const problem = ref("")
  let current: Promise<void> | undefined
  let reachable = false
  let lastPoll = 0
  let interval: ReturnType<typeof setInterval>

  async function send(command: Command) {
    const action = command.name !== "status"
    if (pending.value || (!action && current)) return
    if (action) {
      pending.value = true
      problem.value = ""
      await current
    }
    current = request(command)
    await current
    current = undefined
    if (action) pending.value = false
  }

  async function request(command: Command) {
    try {
      const next = await invoke<EngineStatus | null>("audio_engine", { command })
      if (!next) return
      status.value = next
      reachable = true
      if (!next.inventory.inputs.some(device => device.id === inputId.value)) {
        inputId.value = (next.inventory.inputs.find(device => device.preferred) ?? next.inventory.inputs[0])?.id
      }
    } catch (error) {
      problem.value = String(error)
      if (command.name === "status") {
        reachable = false
        status.value = undefined
      }
    }
  }

  async function refresh() {
    await send({ name: "refresh" })
  }

  onMounted(() => {
    void send({ name: "status" })
    interval = setInterval(() => {
      const time = performance.now()
      const idle = status.value?.session === "idle" && !status.value?.job
      const visible = document.visibilityState === "visible"
      if (reachable && (visible && !idle || time - lastPoll >= 900)) {
        lastPoll = time
        void send({ name: "status" })
      }
    }, 180)
  })
  onUnmounted(() => clearInterval(interval))

  return { status, inputId, pending, problem, send, refresh }
}
