export interface Envelope {
  end: number
  peaks: number[]
}

export const HISTORY_BUCKETS = 160
const BUCKET_MS = 25
const BUFFER_BUCKETS = 16
const STORED_BUCKETS = HISTORY_BUCKETS + BUFFER_BUCKETS * 2

function toHeight(peak: number) {
  const db = 20 * Math.log10(Math.max(peak / 10000, .0001))
  return Math.max(0, Math.min(1, (db + 70) / 70)) ** 1.35
}

export class WaveformTimeline {
  heights: number[] = []
  end = 0
  cursor = 0
  private receivedAt = 0
  private paintedAt = 0

  ingest(envelope: Envelope, now: number) {
    if (!envelope.peaks.length || envelope.end === this.end) return false
    const first = envelope.end - envelope.peaks.length
    if (!this.heights.length || envelope.end < this.end || first > this.end) {
      this.heights = envelope.peaks.map(toHeight)
      this.cursor = envelope.end - BUFFER_BUCKETS
      this.paintedAt = now
    } else {
      for (let position = this.end; position < envelope.end; position++) {
        this.heights.push(toHeight(envelope.peaks[position - first]))
      }
      if (this.heights.length > STORED_BUCKETS) {
        this.heights.splice(0, this.heights.length - STORED_BUCKETS)
      }
    }
    this.end = envelope.end
    this.receivedAt = now
    return true
  }

  resume(now: number) {
    this.paintedAt = now
    this.cursor = this.end - BUFFER_BUCKETS
  }

  position(now: number, reducedMotion: boolean) {
    if (reducedMotion) return this.end
    if (now - this.paintedAt > BUFFER_BUCKETS * BUCKET_MS && now - this.receivedAt < 225) {
      this.resume(now)
    }
    const elapsed = Math.max(0, Math.min(50, now - this.paintedAt))
    this.paintedAt = now
    // A continuous playhead absorbs IPC jitter. Short variation in arrival
    // time nudges its speed and never resets the position on each packet.
    const predictedEnd = this.end + Math.min(225, Math.max(0, now - this.receivedAt)) / BUCKET_MS
    const error = predictedEnd - BUFFER_BUCKETS - this.cursor
    const speed = 1 + Math.max(-.12, Math.min(.12, error * .012))
    this.cursor = Math.min(this.end, this.cursor + elapsed / BUCKET_MS * speed)
    return this.cursor
  }
}
