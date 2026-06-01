import { useEffect, useMemo, useRef, useState } from "react"
import {
  AlertCircle,
  Copy,
  Download,
  LoaderCircle,
  RefreshCcw,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react"

import logoPath from "@/assets/auranote-logo.png"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Progress } from "@/components/ui/progress"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { cn } from "@/lib/utils"

type JobFile = { name: string; size: number }

type Job = {
  id: string
  source_file: string
  status: string
  stage: string
  progress: number
  model: string
  language: string
  created_at: string
  transcript_preview?: string
  files?: JobFile[]
  download?: {
    source?: string
    downloaded?: number
    total?: number | null
    percent?: number
  }
}

type Health = {
  default_model: string
  default_language: string
  device: string
  ffmpeg_available: boolean
}

type LogLine = { text: string; error?: boolean }

const STAGE_LABELS: Record<string, string> = {
  downloading: "Tải file",
  queued: "Chờ xử lý",
  starting: "Chuẩn bị",
  transcribing: "Nhận diện",
  done: "Hoàn tất",
  cancelled: "Đã hủy",
  error: "Lỗi",
}

const OUTPUT_FORMATS = ["txt", "srt", "vtt", "json"] as const
const ACTIVE_STATES = new Set(["downloading", "queued", "running"])

function formatBytes(size = 0) {
  if (!size) return "0 B"
  const units = ["B", "KB", "MB", "GB", "TB"]
  let value = size
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options)
  const data = await response.json()
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`)
  }
  return data as T
}

function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [activeJob, setActiveJob] = useState<Job | null>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [driveUrl, setDriveUrl] = useState("")
  const [model, setModel] = useState("large-v3")
  const [language, setLanguage] = useState("vi")
  const [formats, setFormats] = useState<Record<string, boolean>>({
    txt: true,
    srt: true,
    vtt: true,
    json: true,
  })
  const [logs, setLogs] = useState<LogLine[]>([])
  const [uploading, setUploading] = useState(false)
  const [driveLoading, setDriveLoading] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Job | null>(null)
  const [cancelModalOpen, setCancelModalOpen] = useState(false)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [cancelBusy, setCancelBusy] = useState(false)
  const [isDragging, setDragging] = useState(false)

  const eventSourceRef = useRef<EventSource | null>(null)
  const transcriptRef = useRef<HTMLPreElement | null>(null)

  const stage = activeJob?.stage || activeJob?.status || "queued"
  const progress = activeJob?.progress ?? 0
  const isActiveJobRunning = activeJob ? ACTIVE_STATES.has(activeJob.status) : false

  const selectedFormats = useMemo(
    () => Object.entries(formats).filter(([, checked]) => checked).map(([key]) => key).join(","),
    [formats]
  )

  const downloadPercent = Math.max(0, Math.min(100, activeJob?.download?.percent || activeJob?.progress || 0))
  const showDownloadProgress = stage === "downloading" || activeJob?.status === "downloading"
  const downloadDetail = activeJob?.download?.total
    ? `${formatBytes(activeJob.download.downloaded || 0)} / ${formatBytes(activeJob.download.total)}`
    : activeJob?.download?.downloaded
      ? `${formatBytes(activeJob.download.downloaded)} đã tải`
      : "Đang kết nối..."

  function addLog(text: string, error = false) {
    setLogs((prev) => [...prev, { text, error }])
  }

  function closeEvents() {
    eventSourceRef.current?.close()
    eventSourceRef.current = null
  }

  async function loadJob(jobId: string) {
    const data = await fetchJson<{ job: Job }>(`/api/jobs/${jobId}`)
    setActiveJob(data.job)
    return data.job
  }

  async function loadJobs() {
    const data = await fetchJson<{ jobs: Job[] }>("/api/jobs")
    setJobs(data.jobs)
    if (!activeJob && data.jobs.length > 0) {
      await loadJob(data.jobs[0].id)
    }
  }

  async function refreshEverything() {
    await loadJobs()
    if (activeJob?.id) {
      await loadJob(activeJob.id)
    }
  }

  function watchJob(jobId: string) {
    closeEvents()
    const source = new EventSource(`/api/jobs/${jobId}/events`)
    eventSourceRef.current = source
    source.onmessage = async (message) => {
      const event = JSON.parse(message.data) as Record<string, unknown>

      if (event.type === "segment") {
        setActiveJob((prev) => {
          if (!prev || prev.id !== jobId) return prev
          const line = `[${event.start} --> ${event.end}] ${event.text}\n`
          const old = prev.transcript_preview || ""
          return {
            ...prev,
            stage: "transcribing",
            progress: Number(event.progress) || prev.progress,
            transcript_preview: `${old}${line}`,
          }
        })
      } else if (event.type === "progress") {
        setActiveJob((prev) =>
          prev && prev.id === jobId
            ? {
                ...prev,
                stage: String(event.stage || prev.stage),
                progress: Number(event.progress || prev.progress),
              }
            : prev
        )
      } else if (event.type === "download") {
        setActiveJob((prev) =>
          prev && prev.id === jobId
            ? {
                ...prev,
                status: "downloading",
                stage: String(event.stage || "downloading"),
                progress: Number(event.progress || prev.progress),
                download: {
                  source: String(event.source || "Google Drive"),
                  downloaded: Number(event.downloaded || 0),
                  total: event.total ? Number(event.total) : null,
                  percent: Number(event.progress || 0),
                },
              }
            : prev
        )
      } else if (event.type === "log") {
        addLog(String(event.message || ""))
      } else if (event.type === "cancelled") {
        addLog(String(event.message || "Job đã được hủy."), true)
        setActiveJob((prev) => (prev && prev.id === jobId ? { ...prev, status: "cancelled", stage: "cancelled" } : prev))
      } else if (event.type === "error") {
        addLog(String(event.message || "Có lỗi xảy ra."), true)
        setActiveJob((prev) => (prev && prev.id === jobId ? { ...prev, status: "error", stage: "error" } : prev))
      } else if (event.type === "done") {
        closeEvents()
        await loadJobs()
        await loadJob(jobId)
      }
    }

    source.onerror = () => {
      addLog("Mất kết nối realtime, hãy bấm Làm mới để cập nhật.", true)
      closeEvents()
    }
  }

  async function createUploadJob() {
    if (!selectedFile) {
      addLog("Bạn cần chọn file trước khi chuyển đổi.", true)
      return
    }
    if (!selectedFormats) {
      addLog("Bạn cần chọn ít nhất 1 định dạng đầu ra.", true)
      return
    }

    setUploading(true)
    setLogs([])
    try {
      const form = new FormData()
      form.append("file", selectedFile)
      form.append("model", model)
      form.append("language", language)
      form.append("formats", selectedFormats)

      const data = await fetchJson<{ job: Job }>("/api/jobs", { method: "POST", body: form })
      setActiveJob(data.job)
      await loadJobs()
      watchJob(data.job.id)
    } catch (error) {
      addLog((error as Error).message, true)
    } finally {
      setUploading(false)
    }
  }

  async function createDriveJob() {
    if (!driveUrl.trim()) {
      addLog("Bạn cần dán link Google Drive công khai trước.", true)
      return
    }
    if (!selectedFormats) {
      addLog("Bạn cần chọn ít nhất 1 định dạng đầu ra.", true)
      return
    }

    setDriveLoading(true)
    setLogs([])
    try {
      const form = new URLSearchParams()
      form.set("drive_url", driveUrl.trim())
      form.set("model", model)
      form.set("language", language)
      form.set("formats", selectedFormats)

      const data = await fetchJson<{ job: Job }>("/api/jobs/drive", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: form,
      })
      setActiveJob(data.job)
      await loadJobs()
      watchJob(data.job.id)
    } catch (error) {
      addLog((error as Error).message, true)
    } finally {
      setDriveLoading(false)
    }
  }

  async function cancelJob() {
    if (!activeJob) return
    setCancelBusy(true)
    try {
      const data = await fetchJson<{ job: Job }>(`/api/jobs/${activeJob.id}/cancel`, { method: "POST", body: "" })
      setActiveJob(data.job)
      setCancelModalOpen(false)
      addLog("Đã gửi yêu cầu hủy job.")
      await loadJobs()
    } catch (error) {
      addLog((error as Error).message, true)
    } finally {
      setCancelBusy(false)
    }
  }

  async function deleteJob() {
    if (!deleteTarget) return
    setDeleteBusy(true)
    try {
      await fetchJson<{ deleted: boolean }>(`/api/jobs/${deleteTarget.id}`, { method: "DELETE" })
      if (activeJob?.id === deleteTarget.id) {
        setActiveJob(null)
        closeEvents()
      }
      setDeleteTarget(null)
      await loadJobs()
    } catch (error) {
      addLog((error as Error).message, true)
    } finally {
      setDeleteBusy(false)
    }
  }

  async function copyTranscript() {
    const text = activeJob?.transcript_preview || ""
    if (!text.trim()) return
    await navigator.clipboard.writeText(text)
    addLog("Đã copy transcript vào clipboard.")
  }

  useEffect(() => {
    let active = true
    fetchJson<Health>("/api/health")
      .then((data) => {
        if (active) setHealth(data)
      })
      .catch(() => {
        if (active) setHealth(null)
      })

    fetchJson<{ jobs: Job[] }>("/api/jobs")
      .then(async (data) => {
        if (!active) return
        setJobs(data.jobs)
        if (data.jobs.length > 0) {
          const first = await fetchJson<{ job: Job }>(`/api/jobs/${data.jobs[0].id}`)
          if (active) setActiveJob(first.job)
        }
      })
      .catch((error) => addLog((error as Error).message, true))

    return () => {
      active = false
      closeEvents()
    }
  }, [])

  useEffect(() => {
    transcriptRef.current?.scrollTo({ top: transcriptRef.current.scrollHeight, behavior: "smooth" })
  }, [activeJob?.transcript_preview])

  const healthText = health
    ? `${health.default_model} · ${health.device} · ffmpeg ${health.ffmpeg_available ? "OK" : "Thiếu"}`
    : "Không đọc được môi trường"

  return (
    <div className="min-h-screen bg-[#f7f7f4] text-slate-900">
      <header className="border-b border-slate-200 bg-white/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1680px] items-center justify-between gap-3 px-4 py-3 md:px-6">
          <div className="flex items-center gap-3">
            <img src={logoPath} alt="AuraNote logo" className="size-8 rounded-md object-cover" />
            <div>
              <p className="text-xl font-semibold leading-tight">AuraNote Whisper</p>
              <p className="text-xs text-slate-500">Chuyển giọng nói tiếng Việt thành văn bản</p>
            </div>
          </div>
          <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-600">{healthText}</span>
        </div>
      </header>

      <div className="mx-auto grid w-full max-w-[1680px] grid-cols-1 gap-4 p-4 md:grid-cols-[360px_minmax(0,1fr)] md:p-4">
        <aside className="grid content-start gap-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle>Tệp mới</CardTitle>
                <span className="text-xs text-slate-500">CPU local</span>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <label
                className={cn(
                  "grid cursor-pointer justify-items-center gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center",
                  isDragging && "border-emerald-600 bg-emerald-50"
                )}
                onDragOver={(event) => {
                  event.preventDefault()
                  setDragging(true)
                }}
                onDragLeave={(event) => {
                  event.preventDefault()
                  setDragging(false)
                }}
                onDrop={(event) => {
                  event.preventDefault()
                  setDragging(false)
                  const file = event.dataTransfer.files?.[0]
                  if (file) setSelectedFile(file)
                }}
              >
                <input
                  type="file"
                  className="hidden"
                  accept="audio/*,video/*"
                  onChange={(event) => setSelectedFile(event.target.files?.[0] || null)}
                />
                <span className="grid size-9 place-items-center rounded-full bg-slate-900 text-white">
                  <Upload className="size-4" />
                </span>
                <strong className="text-base">{selectedFile?.name || "Chọn hoặc kéo thả file"}</strong>
                <span className="text-xs text-slate-500">mp3, wav, m4a, mp4, flac</span>
              </label>

              <div className="space-y-2 border-t border-slate-200 pt-4">
                <label className="text-xs text-slate-500">Google Drive link công khai</label>
                <Input value={driveUrl} onChange={(event) => setDriveUrl(event.target.value)} placeholder="https://drive.google.com/file/d/..." />
                <Button variant="secondary" className="w-full" disabled={driveLoading} onClick={createDriveJob}>
                  {driveLoading ? <LoaderCircle className="size-4 animate-spin" /> : null}
                  Lấy từ Google Drive
                </Button>
              </div>

              <div className="space-y-3">
                <div className="space-y-1">
                  <label className="text-xs text-slate-500">Model</label>
                  <Select value={model} onValueChange={setModel}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="large-v3">large-v3 - ưu tiên chất lượng</SelectItem>
                      <SelectItem value="medium">medium - cân bằng tốc độ</SelectItem>
                      <SelectItem value="turbo">turbo - nhanh hơn</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <label className="text-xs text-slate-500">Ngôn ngữ</label>
                  <Select value={language} onValueChange={setLanguage}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="vi">Tiếng Việt</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="space-y-2">
                <p className="text-xs text-slate-500">File xuất</p>
                <div className="grid grid-cols-4 gap-2">
                  {OUTPUT_FORMATS.map((type) => (
                    <label key={type} className="flex items-center gap-2 rounded-lg border border-slate-300 bg-slate-50 px-2 py-2 text-xs uppercase">
                      <Checkbox
                        checked={formats[type]}
                        onCheckedChange={(checked) => setFormats((prev) => ({ ...prev, [type]: Boolean(checked) }))}
                      />
                      {type}
                    </label>
                  ))}
                </div>
              </div>

              <Button className="w-full" disabled={uploading} onClick={createUploadJob}>
                {uploading ? <LoaderCircle className="size-4 animate-spin" /> : null}
                Bắt đầu chuyển đổi
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle>Thư mục kết quả</CardTitle>
                <Button size="sm" variant="outline" onClick={() => refreshEverything().catch((error) => addLog((error as Error).message, true))}>
                  <RefreshCcw className="size-4" />
                  Làm mới
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              <div className="grid max-h-80 gap-2 overflow-auto">
                {jobs.length === 0 ? <p className="text-sm text-slate-500">Chưa có thư mục kết quả.</p> : null}
                {jobs.map((job) => (
                  <div key={job.id} className="grid grid-cols-[1fr_auto] gap-2">
                    <button
                      className={cn(
                        "rounded-lg border px-3 py-2 text-left",
                        activeJob?.id === job.id ? "border-emerald-600 bg-emerald-50" : "border-slate-200 bg-slate-50"
                      )}
                      onClick={() => {
                        closeEvents()
                        loadJob(job.id).catch((error) => addLog((error as Error).message, true))
                      }}
                    >
                      <p className="text-sm font-semibold">{job.source_file || job.id}</p>
                      <p className="mt-1 text-xs text-slate-500">{job.status} · {job.model} · {job.created_at}</p>
                    </button>
                    <Button
                      size="icon"
                      variant="outline"
                      title="Xóa job"
                      disabled={ACTIVE_STATES.has(job.status)}
                      onClick={() => setDeleteTarget(job)}
                    >
                      <Trash2 className="size-4 text-red-700" />
                    </Button>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </aside>

        <main className="grid content-start gap-4">
          <Card className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs text-slate-500">{STAGE_LABELS[stage] || "Chưa có job"}</p>
                <h1 className="mt-1 text-3xl font-semibold leading-tight">{activeJob?.source_file || "Chọn file để bắt đầu"}</h1>
              </div>
              <div className="flex items-center gap-2">
                {isActiveJobRunning ? (
                  <Button variant="destructive" onClick={() => setCancelModalOpen(true)}>
                    <XCircle className="size-4" />
                    Hủy job
                  </Button>
                ) : null}
                <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-600">{activeJob?.status || "Sẵn sàng"}</span>
              </div>
            </div>

            <div className="mt-4 grid grid-cols-[1fr_auto] items-center gap-3">
              <Progress value={progress} />
              <strong className="text-xl font-semibold">{Math.round(progress)}%</strong>
            </div>

            {showDownloadProgress ? (
              <div className="mt-4 flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div
                  className="grid size-16 place-items-center rounded-full text-sm font-semibold text-slate-900"
                  style={{
                    background: `radial-gradient(circle closest-side, #fff 72%, transparent 73%), conic-gradient(#10a37f ${downloadPercent}%, #e7e7df 0)`,
                  }}
                >
                  {activeJob?.download?.total ? `${Math.round(downloadPercent)}%` : "..."}
                </div>
                <div>
                  <p className="text-sm font-semibold">{stage === "downloaded" ? "Đã tải xong file" : "Đang tải file"}</p>
                  <p className="text-xs text-slate-500">Nguồn: {activeJob?.download?.source || "Google Drive"} · {downloadDetail}</p>
                </div>
              </div>
            ) : null}

            <div className="mt-3 grid grid-cols-4 gap-2 text-xs text-slate-500">
              {["downloading", "starting", "transcribing", "done"].map((value) => (
                <span key={value} className={cn("rounded px-1 py-0.5", stage === value && "font-semibold text-emerald-700")}>
                  {STAGE_LABELS[value]}
                </span>
              ))}
            </div>
          </Card>

          <section className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Card className="min-h-[520px]">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle>Review realtime</CardTitle>
                  <Button variant="outline" size="sm" onClick={() => copyTranscript().catch((error) => addLog((error as Error).message, true))}>
                    <Copy className="size-4" />
                    Copy
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                <pre
                  ref={transcriptRef}
                  className="min-h-[430px] max-h-[64vh] overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm leading-7 text-slate-800 whitespace-pre-wrap"
                >
                  {activeJob?.transcript_preview || "Transcript sẽ xuất hiện tại đây khi Whisper bắt đầu nhận diện."}
                </pre>
              </CardContent>
            </Card>

            <Card className="min-h-[520px]">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle>Tải kết quả</CardTitle>
                  {activeJob ? (
                    <Button asChild size="sm" variant="outline">
                      <a href={`/api/jobs/${activeJob.id}/download.zip`}>
                        <Download className="size-4" />
                        Tải tất cả
                      </a>
                    </Button>
                  ) : null}
                </div>
              </CardHeader>
              <CardContent>
                <div className="grid gap-2">
                  {!activeJob?.files?.length ? <p className="text-sm text-slate-500">Chưa có file kết quả.</p> : null}
                  {activeJob?.files?.map((file) => (
                    <a
                      key={file.name}
                      href={`/api/jobs/${activeJob.id}/files/${encodeURIComponent(file.name)}`}
                      className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 p-2 text-sm"
                    >
                      <span className="font-medium">{file.name}</span>
                      <span className="text-xs text-slate-500">{formatBytes(file.size)}</span>
                    </a>
                  ))}
                </div>
                <div className="mt-4 max-h-[220px] overflow-auto border-t border-slate-200 pt-3 text-xs leading-5 text-slate-500">
                  {logs.length === 0 ? <p className="text-slate-400">Không có log.</p> : null}
                  {logs.map((line, index) => (
                    <p key={`${line.text}-${index}`} className={cn(line.error && "text-red-700")}>
                      {line.error ? <AlertCircle className="mr-1 inline size-3" /> : null}
                      {line.text}
                    </p>
                  ))}
                </div>
              </CardContent>
            </Card>
          </section>
        </main>
      </div>

      <Dialog open={Boolean(deleteTarget)} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Xóa thư mục kết quả?</DialogTitle>
            <DialogDescription>
              Bạn sắp xóa vĩnh viễn "{deleteTarget?.source_file || deleteTarget?.id}" và toàn bộ file trong thư mục kết quả.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>Hủy</Button>
            <Button variant="destructive" disabled={deleteBusy} onClick={deleteJob}>
              {deleteBusy ? <LoaderCircle className="size-4 animate-spin" /> : null}
              Xóa vĩnh viễn
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={cancelModalOpen} onOpenChange={setCancelModalOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Hủy job đang chạy?</DialogTitle>
            <DialogDescription>
              Job sẽ dừng lại và chuyển sang trạng thái cancelled. File kết quả đang ghi có thể chưa hoàn chỉnh.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCancelModalOpen(false)}>Không hủy</Button>
            <Button variant="destructive" disabled={cancelBusy} onClick={cancelJob}>
              {cancelBusy ? <LoaderCircle className="size-4 animate-spin" /> : null}
              Hủy job
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

export default App
