<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue"
import { HISTORY_BUCKETS, WaveformTimeline, type Envelope } from "../waveform"

const props = defineProps<{ label: string; color: string; value?: number; envelope?: Envelope }>()
const canvas = ref<HTMLCanvasElement>()
const motion = matchMedia("(prefers-reduced-motion: reduce)")
let timeline = new WaveformTimeline()
let ctx: CanvasRenderingContext2D | null = null
let width = 0
let height = 0
let dpi = 1
let frame = 0
let observer: ResizeObserver

function draw(now: number) {
  frame = 0
  if (!ctx || !width || !height || document.hidden) return
  const readings = timeline.heights
  const position = timeline.position(now, motion.matches)
  const spacing = width / HISTORY_BUCKETS
  ctx.clearRect(0, 0, width, height)
  ctx.strokeStyle = props.color
  ctx.lineWidth = Math.min(1.45, spacing * .6)
  ctx.lineCap = "round"
  if (!readings.length) {
    ctx.globalAlpha = .35
    ctx.beginPath()
    ctx.moveTo(0, height * .5)
    ctx.lineTo(width, height * .5)
    ctx.stroke()
    ctx.globalAlpha = 1
  }
  ctx.beginPath()
  const first = timeline.end - readings.length
  for (let index = 0; index < readings.length; index++) {
    const x = width + (first + index + .5 - position) * spacing
    if (x < 0) continue
    if (x > width) break
    const half = Math.max(spacing * .06, readings[index] * height * .46)
    ctx.moveTo(x, height / 2 - half)
    ctx.lineTo(x, height / 2 + half)
  }
  ctx.stroke()
  if (readings.length && position < timeline.end && !motion.matches) schedule()
}

function schedule() {
  if (!frame && !document.hidden) frame = requestAnimationFrame(draw)
}

function resize() {
  const element = canvas.value
  if (!element || !ctx) return
  width = element.clientWidth
  height = element.clientHeight
  dpi = Math.min(2, devicePixelRatio)
  element.width = Math.round(width * dpi)
  element.height = Math.round(height * dpi)
  ctx.setTransform(dpi, 0, 0, dpi, 0, 0)
  schedule()
}

function resume() {
  cancelAnimationFrame(frame)
  frame = 0
  if (timeline.heights.length && !motion.matches) timeline.resume(performance.now())
  schedule()
}

watch(() => props.envelope, envelope => {
  if (!envelope) {
    timeline = new WaveformTimeline()
    schedule()
  } else if (timeline.ingest(envelope, performance.now())) {
    schedule()
  }
}, { immediate: true })
onMounted(() => {
  ctx = canvas.value?.getContext("2d") ?? null
  observer = new ResizeObserver(resize)
  if (canvas.value) observer.observe(canvas.value)
  motion.addEventListener("change", resume)
  document.addEventListener("visibilitychange", resume)
  resize()
})
onUnmounted(() => {
  observer.disconnect()
  motion.removeEventListener("change", resume)
  document.removeEventListener("visibilitychange", resume)
  cancelAnimationFrame(frame)
})
</script>

<template>
  <div class="track">
    <div class="track-label"><span class="track-name"><i :class="color === '#79a9ff' ? 'input-mark' : 'output-mark'" aria-hidden="true"></i>{{ label }}</span><strong>{{ value?.toFixed(1) ?? "—" }} <small>dBFS</small></strong></div>
    <canvas ref="canvas" aria-hidden="true"></canvas>
  </div>
</template>
