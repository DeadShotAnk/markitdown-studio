'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowDown,
  ArrowDownToLine,
  ArrowRight,
  Check,
  CheckCheck,
  ChevronDown,
  CircleHelp,
  Code2,
  Copy,
  ExternalLink,
  FileArchive,
  FileAudio,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  Files,
  Folder,
  FolderOpen,
  Globe,
  Layers,
  Link2,
  ListFilter,
  LoaderCircle,
  Plus,
  RotateCcw,
  Settings2,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react'
import { SettingsPanel, type StudioSettings } from './studio-settings'

type Status = 'done' | 'queued' | 'converting' | 'skipped' | 'error'

type Item = {
  id: string
  source?: string
  rootDir?: string | null
  file?: File
  isUrl?: boolean
  name: string
  type: string
  size: string
  status: Status
  time?: string
  markdown?: string
  outputPath?: string | null
  warning?: string | null
  error?: string | null
}

type BackendItemPayload = {
  source: string
  name: string
  type: string
  size: string
  rootDir?: string | null
  isUrl?: boolean
}

type MasterBundle = {
  markdown: string
  docCount: number
  rawChars: number
  compactChars: number
  rawTokensEst: number
  compactTokensEst: number
  savedPercent: number
  outputPath?: string | null
}

declare global {
  interface Window {
    __markitdownAddItems?: (items: BackendItemPayload[]) => void
  }
}

const DEFAULT_SETTINGS: StudioSettings = {
  outputMode: 'alongside',
  outputDir: '',
  preserveStructure: true,
  collisionPolicy: 'rename',
  enablePlugins: false,
  enhancedPdf: true,
  offlineOcr: true,
  cleanHtml: true,
  rules: ['PDF Layout Engine', 'Offline OCR', 'Clean HTML', 'Default MarkItDown'],
  exiftoolPath: '',
  autoSave: true,
  compactForAi: true,
}

const supported =
  'PDF (layout-aware + OCR), DOCX, PPTX, XLSX/XLS, EPUB, HTML, CSV, JSON, XML, IPYNB, MSG, ZIP archives, images (with offline RapidOCR), audio, web and YouTube URLs'

function fileType(name: string) {
  return name.split('.').pop()?.toUpperCase().slice(0, 5) || 'FILE'
}

function fileIcon(type: string) {
  if (['PNG', 'JPG', 'JPEG', 'WEBP', 'BMP', 'TIF', 'TIFF'].includes(type)) return FileImage
  if (['XLSX', 'XLS', 'CSV'].includes(type)) return FileSpreadsheet
  if (type === 'URL') return Globe
  if (type === 'ZIP') return FileArchive
  if (['MP3', 'WAV', 'M4A', 'MP4'].includes(type)) return FileAudio
  if (['HTML', 'HTM', 'JSON', 'XML', 'IPYNB'].includes(type)) return FileCode2
  return FileText
}

function formatSize(bytes: number) {
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`
}

function itemFromBrowserFile(file: File): Item {
  return {
    id: crypto.randomUUID(),
    file,
    name: file.name,
    type: fileType(file.name),
    size: formatSize(file.size),
    status: 'queued',
  }
}

type Entry = {
  isFile: boolean
  isDirectory: boolean
  file?: (resolve: (file: File) => void, reject: () => void) => void
  createReader?: () => { readEntries: (resolve: (entries: Entry[]) => void, reject: () => void) => void }
}

async function readEntry(entry: Entry): Promise<File[]> {
  if (entry.isFile && entry.file) {
    return new Promise((resolve) => entry.file!((file) => resolve([file]), () => resolve([])))
  }
  if (entry.isDirectory && entry.createReader) {
    const reader = entry.createReader()
    const all: File[] = []
    while (true) {
      const entries: Entry[] = await new Promise((resolve) =>
        reader.readEntries(resolve, () => resolve([]))
      )
      if (!entries.length) break
      all.push(...(await Promise.all(entries.map(readEntry))).flat())
    }
    return all
  }
  return []
}

export default function Studio() {
  const [desktopReady, setDesktopReady] = useState(false)
  const [items, setItems] = useState<Item[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [view, setView] = useState<'Rendered' | 'Raw' | 'Split'>('Split')
  const [url, setUrl] = useState('')
  const [dragging, setDragging] = useState(false)
  const [running, setRunning] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [formatsOpen, setFormatsOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const [studioSettings, setStudioSettings] = useState<StudioSettings>(DEFAULT_SETTINGS)
  const [masterBundle, setMasterBundle] = useState<MasterBundle | null>(null)
  const [combining, setCombining] = useState(false)
  const [exportingSeparate, setExportingSeparate] = useState(false)
  const [notice, setNotice] = useState('')

  const cancelRef = useRef(false)
  const noticeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const folderRef = useRef<HTMLInputElement>(null)

  const showToast = useCallback((msg: string, ms = 2600) => {
    setNotice(msg)
    if (noticeTimerRef.current) clearTimeout(noticeTimerRef.current)
    noticeTimerRef.current = setTimeout(() => setNotice(''), ms)
  }, [])

  const appendBackendItems = useCallback(
    (incoming: BackendItemPayload[]) => {
      if (!incoming.length) return
      let addedCount = 0
      let firstNewId = ''
      setItems((prev) => {
        const existingSources = new Set(prev.map((i) => i.source).filter(Boolean))
        const nextItems: Item[] = []
        for (const raw of incoming) {
          if (raw.source && existingSources.has(raw.source)) continue
          existingSources.add(raw.source)
          const id = crypto.randomUUID()
          if (!firstNewId) firstNewId = id
          addedCount += 1
          nextItems.push({
            id,
            source: raw.source,
            rootDir: raw.rootDir ?? null,
            isUrl: Boolean(raw.isUrl),
            name: raw.name,
            type: raw.type,
            size: raw.size,
            status: 'queued',
          })
        }
        return nextItems.length ? [...prev, ...nextItems] : prev
      })
      if (firstNewId) {
        setSelectedId((curr) => curr || firstNewId)
      }
      if (addedCount > 0) {
        showToast(`${addedCount} ${addedCount === 1 ? 'item' : 'items'} added to queue`)
      } else {
        showToast('Already in queue')
      }
    },
    [showToast]
  )

  useEffect(() => {
    window.__markitdownAddItems = appendBackendItems
    return () => {
      delete window.__markitdownAddItems
    }
  }, [appendBackendItems])

  useEffect(() => {
    let active = true
    async function boot() {
      try {
        const healthRes = await fetch('/api/health', { cache: 'no-store' })
        if (!healthRes.ok) return
        const settingsRes = await fetch('/api/settings', { cache: 'no-store' })
        if (settingsRes.ok && active) {
          const loaded = (await settingsRes.json()) as StudioSettings
          setStudioSettings({ ...DEFAULT_SETTINGS, ...loaded })
        }
        if (active) setDesktopReady(true)
      } catch {
        // Standalone browser preview without Python backend
      }
    }
    boot()
    return () => {
      active = false
    }
  }, [])

  const updateSettings = useCallback(async (patch: Partial<StudioSettings>) => {
    setStudioSettings((prev) => ({ ...prev, ...patch }))
    try {
      const res = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      if (res.ok) {
        const saved = (await res.json()) as StudioSettings
        setStudioSettings((prev) => ({ ...prev, ...saved }))
      }
    } catch {
      // ignore when running standalone
    }
  }, [])

  const isMasterSelected = selectedId === '__master__' && masterBundle !== null
  const selected = isMasterSelected ? undefined : items.find((item) => item.id === selectedId)
  const activeMarkdown = isMasterSelected ? masterBundle.markdown : selected?.markdown || ''
  const activeOutputPath = isMasterSelected
    ? masterBundle.outputPath || null
    : selected?.outputPath || null
  const done = items.filter((item) => item.status === 'done').length
  const queued = items.filter((item) => item.status === 'queued').length
  const progress = items.length ? Math.round((done / items.length) * 100) : 0

  const addBrowserFiles = (files: File[]) => {
    if (!files.length) return
    const newItems = files.map(itemFromBrowserFile)
    setItems((old) => [...old, ...newItems])
    setSelectedId((curr) => curr || newItems[0].id)
    showToast(`${files.length} ${files.length === 1 ? 'file' : 'files'} added to queue`)
  }

  const handlePickFiles = async () => {
    if (desktopReady) {
      try {
        const res = await fetch('/api/pick-files', { method: 'POST' })
        if (res.ok) {
          const data = (await res.json()) as { items?: BackendItemPayload[] }
          appendBackendItems(data.items || [])
          return
        }
      } catch {
        // fall back to HTML file input
      }
    }
    fileRef.current?.click()
  }

  const handlePickFolder = async () => {
    if (desktopReady) {
      try {
        const res = await fetch('/api/pick-folder', { method: 'POST' })
        if (res.ok) {
          const data = (await res.json()) as { items?: BackendItemPayload[] }
          appendBackendItems(data.items || [])
          return
        }
      } catch {
        // fall back to HTML folder input
      }
    }
    folderRef.current?.click()
  }

  const handlePickOutputFolder = async () => {
    if (!desktopReady) return
    try {
      const res = await fetch('/api/pick-output-folder', { method: 'POST' })
      if (res.ok) {
        const data = (await res.json()) as { outputDir?: string }
        if (data.outputDir) {
          setStudioSettings((prev) => ({
            ...prev,
            outputMode: 'directory',
            outputDir: data.outputDir || '',
          }))
          showToast('Output folder updated')
        }
      }
    } catch {
      showToast('Could not open folder picker')
    }
  }

  const addUrl = () => {
    try {
      const parsed = new URL(url.trim())
      if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Invalid scheme')
      appendBackendItems([
        {
          source: parsed.href,
          name: parsed.href,
          type: 'URL',
          size: 'Web page',
          isUrl: true,
        },
      ])
      setUrl('')
    } catch {
      showToast('Enter a valid http:// or https:// URL', 3000)
    }
  }

  const handleDrop = async (event: React.DragEvent) => {
    event.preventDefault()
    setDragging(false)
    const entries = Array.from(event.dataTransfer.items)
      .map((item) => item.webkitGetAsEntry?.())
      .filter(Boolean) as Entry[]
    const files = entries.length
      ? (await Promise.all(entries.map(readEntry))).flat()
      : Array.from(event.dataTransfer.files)
    addBrowserFiles(files)
  }

  const convert = async () => {
    if (running) return
    const pending = items.filter((item) => item.status === 'queued')
    if (!pending.length) return

    if (
      desktopReady &&
      studioSettings.outputMode === 'directory' &&
      studioSettings.autoSave &&
      !studioSettings.outputDir
    ) {
      showToast('Choose an output folder first or switch to "Save next to source"', 3200)
      return
    }

    cancelRef.current = false
    setRunning(true)

    for (const item of pending) {
      if (cancelRef.current) break

      setItems((old) =>
        old.map((i) => (i.id === item.id ? { ...i, status: 'converting', error: null } : i))
      )

      try {
        let payload: {
          status: Status
          markdown?: string
          outputPath?: string | null
          warning?: string | null
          error?: string | null
          durationMs?: number
        }

        if (item.source) {
          const res = await fetch('/api/convert', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              source: item.source,
              rootDir: item.rootDir ?? null,
              options: studioSettings,
            }),
          })
          payload = await res.json()
        } else if (item.file) {
          const res = await fetch('/api/convert-upload', {
            method: 'POST',
            headers: { 'X-Filename': encodeURIComponent(item.file.name) },
            body: item.file,
          })
          payload = await res.json()
        } else {
          payload = { status: 'error', error: 'No source path or file data available.' }
        }

        setItems((old) =>
          old.map((i) =>
            i.id === item.id
              ? {
                  ...i,
                  status: payload.status || 'done',
                  time:
                    typeof payload.durationMs === 'number' && payload.durationMs > 0
                      ? `${payload.durationMs} ms`
                      : undefined,
                  markdown: payload.markdown ?? '',
                  outputPath: payload.outputPath ?? null,
                  warning: payload.warning ?? null,
                  error: payload.error ?? null,
                }
              : i
          )
        )
        setSelectedId(item.id)
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Conversion request failed'
        setItems((old) =>
          old.map((i) => (i.id === item.id ? { ...i, status: 'error', error: msg } : i))
        )
      }
    }

    setRunning(false)
    showToast(cancelRef.current ? 'Conversion cancelled' : 'Batch conversion complete')
  }

  const cancelConversion = () => {
    if (!running) return
    cancelRef.current = true
    showToast('Stopping after current file...')
  }

  const copy = async () => {
    if (!activeMarkdown) return
    try {
      await navigator.clipboard.writeText(activeMarkdown)
      setCopied(true)
      setTimeout(() => setCopied(false), 2200)
    } catch {
      showToast('Clipboard access is unavailable')
    }
  }

  const exportSeparate = async () => {
    const doneItems = items.filter((i) => i.status === 'done' && (i.markdown || '').trim())
    if (!doneItems.length) {
      showToast('Convert at least one file before exporting')
      return
    }

    if (desktopReady) {
      setExportingSeparate(true)
      try {
        const res = await fetch('/api/export-separate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            items: doneItems.map((i) => ({
              id: i.id,
              name: i.name,
              source: i.source || '',
              rootDir: i.rootDir ?? null,
              markdown: i.markdown || '',
            })),
          }),
        })
        if (!res.ok) throw new Error('Export failed')
        const data = (await res.json()) as {
          cancelled?: boolean
          savedCount?: number
          skippedCount?: number
          outputDir?: string
          pathsById?: Record<string, string>
        }
        if (data.cancelled) return
        if (data.savedCount && data.pathsById) {
          setItems((old) =>
            old.map((item) =>
              data.pathsById && data.pathsById[item.id]
                ? { ...item, outputPath: data.pathsById[item.id] }
                : item
            )
          )
        }
        const skippedNote = data.skippedCount ? ` (${data.skippedCount} skipped)` : ''
        showToast(
          `Saved ${data.savedCount || 0} separate .md ${data.savedCount === 1 ? 'file' : 'files'}${skippedNote}`,
          3200
        )
        return
      } catch {
        showToast('Could not export separate .md files')
      } finally {
        setExportingSeparate(false)
      }
      return
    }

    for (const item of doneItems) {
      const link = document.createElement('a')
      link.href = URL.createObjectURL(new Blob([item.markdown || ''], { type: 'text/markdown' }))
      link.download = `${item.name.replace(/\.[^.]+$/, '').replace(/[^a-z0-9-_]/gi, '-') || 'document'}.md`
      link.click()
      URL.revokeObjectURL(link.href)
    }
    showToast(`Downloaded ${doneItems.length} separate .md files`)
  }

  const combineMaster = async (compactOverride?: boolean) => {
    const doneItems = items.filter((i) => i.status === 'done' && (i.markdown || '').trim())
    if (!doneItems.length) {
      showToast('Convert at least one file before combining')
      return
    }
    const useCompact =
      typeof compactOverride === 'boolean' ? compactOverride : studioSettings.compactForAi
    setCombining(true)
    try {
      const res = await fetch('/api/combine', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: doneItems.map((i) => ({
            name: i.name,
            source: i.source || i.name,
            markdown: i.markdown || '',
          })),
          compactForAi: useCompact,
        }),
      })
      if (!res.ok) throw new Error('Combine request failed')
      const data = (await res.json()) as MasterBundle
      setMasterBundle({ ...data, outputPath: null })
      setSelectedId('__master__')
      const savedNote = data.savedPercent > 0 ? ` (-${data.savedPercent}% tokens)` : ''
      showToast(
        `Combined ${data.docCount} ${data.docCount === 1 ? 'doc' : 'docs'} · ~${data.compactTokensEst.toLocaleString()} est. tokens${savedNote}`
      )
    } catch {
      showToast('Could not combine Markdown files')
    } finally {
      setCombining(false)
    }
  }

  const save = async () => {
    if (!activeMarkdown) return
    const suggested = isMasterSelected
      ? 'Master-Combined.md'
      : `${selected!.name.replace(/\.[^.]+$/, '').replace(/[^a-z0-9-_]/gi, '-') || 'document'}.md`

    if (desktopReady) {
      try {
        const res = await fetch('/api/save-as', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ suggestedName: suggested, markdown: activeMarkdown }),
        })
        if (res.ok) {
          const data = (await res.json()) as { savedPath?: string }
          if (data.savedPath) {
            if (isMasterSelected) {
              setMasterBundle((prev) => (prev ? { ...prev, outputPath: data.savedPath } : prev))
            } else if (selected) {
              setItems((old) =>
                old.map((i) => (i.id === selected.id ? { ...i, outputPath: data.savedPath } : i))
              )
            }
            showToast('Markdown saved')
          }
          return
        }
      } catch {
        // fallback to browser download
      }
    }

    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([activeMarkdown], { type: 'text/markdown' }))
    link.download = suggested
    link.click()
    URL.revokeObjectURL(link.href)
  }

  const openSavedFile = async () => {
    if (!activeOutputPath || !desktopReady) return
    await fetch('/api/open-path', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: activeOutputPath }),
    })
  }

  const folderLabel = studioSettings.outputDir
    ? studioSettings.outputDir.split(/[/\\]/).filter(Boolean).pop() || studioSettings.outputDir
    : 'Choose folder'

  return (
    <main
      className="app-shell"
      onDragOver={(e) => {
        if (Array.from(e.dataTransfer.types).includes('Files')) {
          e.preventDefault()
          setDragging(true)
        }
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false)
      }}
      onDrop={handleDrop}
    >
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <ArrowDown size={19} strokeWidth={2.8} />
            <span>M</span>
          </div>
          <div>
            <div className="brand-name">
              MarkItDown <span>Studio</span>
            </div>
            <div className="brand-sub">YOUR CONTENT, SIMPLIFIED</div>
          </div>
        </div>

        <div className="engine-badge">
          <span className="online-dot" />
          {studioSettings.enhancedPdf ? 'PyMuPDF4LLM' : 'MarkItDown'}
          {studioSettings.offlineOcr && (
            <>
              <span className="dot-divider">•</span> RapidOCR
            </>
          )}
        </div>

        <form
          className="url-bar"
          onSubmit={(e) => {
            e.preventDefault()
            addUrl()
          }}
        >
          <Link2 size={17} />
          <input
            aria-label="Webpage or YouTube URL"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="Paste webpage or YouTube URL..."
          />
          <button type="submit">
            Add URL <ArrowRight size={14} />
          </button>
        </form>

        <div className="top-actions">
          <button className="top-button" onClick={handlePickFiles}>
            <Plus size={17} /> <span>Add files</span>
          </button>
          <button
            className="icon-button folder-top"
            aria-label="Add folder"
            title="Add folder"
            onClick={handlePickFolder}
          >
            <FolderOpen size={18} />
          </button>
          <button
            className="icon-button"
            aria-label="Supported formats"
            title="Supported formats"
            onClick={() => setFormatsOpen(true)}
          >
            <CircleHelp size={19} />
          </button>
          <button
            className="icon-button"
            aria-label="Settings"
            title="Settings"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings2 size={19} />
          </button>
        </div>

        <input
          ref={fileRef}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            addBrowserFiles(Array.from(e.target.files || []))
            e.target.value = ''
          }}
        />
        <input
          ref={folderRef}
          type="file"
          multiple
          hidden
          {...({ webkitdirectory: '' } as React.InputHTMLAttributes<HTMLInputElement>)}
          onChange={(e) => {
            addBrowserFiles(Array.from(e.target.files || []))
            e.target.value = ''
          }}
        />
      </header>

      <div className="workspace-heading">
        <div>
          <div className="eyebrow">
            <span /> YOUR WORKSPACE
          </div>
          <h1>
            Make it Markdown<span>.</span>
          </h1>
          <p>Drop files, folders, or URLs to convert them into clean, structured Markdown.</p>
        </div>
        <div className="heading-note">
          <Sparkles size={15} />
          <span>Offline OCR · Layout PDF · Clean HTML</span>
        </div>
      </div>

      <div className="workspace-grid">
        <section className="panel queue-panel" aria-labelledby="queue-title">
          <div className="panel-heading">
            <div>
              <div className="section-kicker">YOUR FILES</div>
              <h2 id="queue-title">
                Conversion queue <span className="count-pill">{items.length}</span>
              </h2>
            </div>
            <button
              className="small-icon"
              title="Supported formats"
              aria-label="Supported formats"
              onClick={() => setFormatsOpen(true)}
            >
              <ListFilter size={17} />
            </button>
          </div>

          <button className={`dropzone ${dragging ? 'dragging' : ''}`} onClick={handlePickFiles}>
            <span className="upload-icon">
              <UploadCloud size={22} />
            </span>
            <span>
              <strong>
                Drop your files here, or <em>browse</em>
              </strong>
              <small>PDF, Office docs, HTML, ZIP, images, audio & more</small>
            </span>
            <span className="drop-plus">
              <Plus size={18} />
            </span>
          </button>

          <div className="queue-summary">
            <div>
              <span className="summary-label">QUEUE PROGRESS</span>
              <div className="summary-details">
                <strong>
                  {done} of {items.length} converted
                </strong>
                <span>·</span>
                <span>{queued} queued</span>
              </div>
            </div>
            <div className="progress-side">
              <span>{progress}%</span>
              <div className="progress-track">
                <motion.div animate={{ width: `${progress}%` }} />
              </div>
            </div>
          </div>

          <div className="queue-list-header">
            <span>NAME</span>
            <span>STATUS</span>
          </div>

          <div className="queue-list">
            <AnimatePresence initial={false}>
              {items.map((item) => {
                const Icon = fileIcon(item.type)
                const iconClass =
                  item.type === 'PDF'
                    ? 'pdf'
                    : ['XLSX', 'XLS', 'CSV'].includes(item.type)
                      ? 'sheet'
                      : item.type === 'URL'
                        ? 'url'
                        : 'image'
                return (
                  <motion.div
                    layout
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, x: -12 }}
                    key={item.id}
                    className={`queue-row ${selectedId === item.id ? 'selected' : ''}`}
                  >
                    <button
                      className="row-main"
                      onClick={() => setSelectedId(item.id)}
                      aria-label={`Preview ${item.name}`}
                    >
                      <span className={`file-icon ${iconClass}`}>
                        <Icon size={19} />
                      </span>
                      <span className="file-info">
                        <strong title={item.source || item.name}>{item.name}</strong>
                        <small>
                          <span>{item.type}</span>
                          <span className="meta-dot">•</span>
                          {item.size}
                        </small>
                      </span>
                    </button>

                    <div className="row-status">
                      <span className={`status ${item.status}`}>
                        {item.status === 'done' ? (
                          <Check size={13} />
                        ) : item.status === 'converting' ? (
                          <LoaderCircle className="spin" size={13} />
                        ) : (
                          <span className="status-dot" />
                        )}
                        {item.status === 'done'
                          ? 'Done'
                          : item.status === 'converting'
                            ? 'Converting'
                            : item.status === 'skipped'
                              ? 'Skipped'
                              : item.status === 'error'
                                ? 'Error'
                                : 'Queued'}
                      </span>
                      <small>{item.time || '—'}</small>
                    </div>

                    <div className="row-actions">
                      <button
                        aria-label={`Re-queue ${item.name}`}
                        title="Re-queue"
                        onClick={() =>
                          setItems((old) =>
                            old.map((i) =>
                              i.id === item.id
                                ? {
                                    ...i,
                                    status: 'queued',
                                    markdown: undefined,
                                    time: undefined,
                                    warning: null,
                                    error: null,
                                  }
                                : i
                            )
                          )
                        }
                      >
                        <RotateCcw size={14} />
                      </button>
                      <button
                        aria-label={`Remove ${item.name}`}
                        title="Remove"
                        onClick={() => setItems((old) => old.filter((i) => i.id !== item.id))}
                      >
                        <X size={15} />
                      </button>
                    </div>
                  </motion.div>
                )
              })}
            </AnimatePresence>
            {!items.length && (
              <div className="empty-queue">
                Your queue is clear. Drop files, add a folder, or paste a URL to get started.
              </div>
            )}
          </div>

          <div className="queue-footer">
            <div className="footer-actions">
              <button
                className="primary-button"
                disabled={running || !queued}
                onClick={convert}
              >
                {running ? <LoaderCircle className="spin" size={17} /> : <Sparkles size={17} />}
                {running ? 'Converting...' : 'Convert all'}
                {queued > 0 && <span>{queued}</span>}
              </button>

              {running && (
                <button className="cancel-button" onClick={cancelConversion}>
                  <X size={14} /> Cancel
                </button>
              )}

              <button
                className="combine-button"
                disabled={running || exportingSeparate || done === 0}
                title="Export each converted file as its own separate .md file into a chosen folder"
                onClick={exportSeparate}
              >
                {exportingSeparate ? (
                  <LoaderCircle className="spin" size={15} />
                ) : (
                  <Files size={15} />
                )}
                Separate .md
                {done > 0 && <span>{done}</span>}
              </button>

              <button
                className="combine-button"
                disabled={running || combining || done === 0}
                title="Combine all converted files into one token-compact master .md file"
                onClick={() => combineMaster()}
              >
                {combining ? <LoaderCircle className="spin" size={15} /> : <Layers size={15} />}
                Combine master .md
                {done > 0 && <span>{done}</span>}
              </button>

              <button
                className="text-button"
                disabled={running}
                onClick={() =>
                  setItems((old) =>
                    old.map((i) =>
                      i.status === 'error' ? { ...i, status: 'queued', error: null } : i
                    )
                  )
                }
              >
                <RotateCcw size={15} /> Retry failed
              </button>

              <button
                className="text-button"
                disabled={running}
                onClick={() =>
                  setItems((old) =>
                    old.filter((i) => i.status !== 'done' && i.status !== 'skipped')
                  )
                }
              >
                <Trash2 size={15} /> Clear done
              </button>
            </div>

            <div className="output-setting">
              <div className="output-title">
                <Folder size={16} />
                <span>OUTPUT LOCATION</span>
              </div>
              <div className="output-options">
                <button
                  className={studioSettings.outputMode === 'alongside' ? 'active' : ''}
                  onClick={() => updateSettings({ outputMode: 'alongside' })}
                >
                  <span className="radio-dot" />
                  Save next to source
                </button>
                <button
                  className={studioSettings.outputMode === 'directory' ? 'active' : ''}
                  onClick={() => updateSettings({ outputMode: 'directory' })}
                >
                  <span className="radio-dot" />
                  Export to folder
                </button>
                {studioSettings.outputMode === 'directory' && (
                  <button
                    className="folder-picker"
                    title={studioSettings.outputDir || 'Choose output folder'}
                    onClick={handlePickOutputFolder}
                  >
                    {folderLabel} <ChevronDown size={14} />
                  </button>
                )}
              </div>
              <p>
                {studioSettings.autoSave
                  ? studioSettings.outputMode === 'alongside'
                    ? 'Auto-saving separate .md files next to each source — or use Separate .md / Combine master .md above.'
                    : studioSettings.outputDir
                      ? `Auto-saving separate .md files to ${studioSettings.outputDir}`
                      : 'Choose an output folder for auto-saved separate .md files.'
                  : 'Auto-save is off — use Separate .md or Combine master .md above to export.'}
              </p>
            </div>
          </div>
        </section>

        <section className="panel inspector-panel" aria-labelledby="inspector-title">
          <div className="panel-heading inspector-heading">
            <div>
              <div className="section-kicker">THE RESULT</div>
              <h2 id="inspector-title">
                Markdown inspector{' '}
                <span className="live-pill">
                  <span /> LIVE PREVIEW
                </span>
              </h2>
            </div>
            <Code2 size={19} className="heading-icon" />
          </div>

          <div className="inspector-toolbar">
            <div className="current-file">
              <span className="mini-file">
                <FileText size={17} />
              </span>
              <div>
                <strong>
                  {isMasterSelected
                    ? 'Master-Combined.md'
                    : selected?.name || 'No file selected'}
                </strong>
                <small>
                  {isMasterSelected
                    ? `${masterBundle.docCount} ${masterBundle.docCount === 1 ? 'file' : 'files'} combined · ~${masterBundle.compactTokensEst.toLocaleString()} est. tokens${
                        masterBundle.outputPath ? ` · Saved: ${masterBundle.outputPath}` : ''
                      }`
                    : selected?.outputPath
                      ? `Saved: ${selected.outputPath}`
                      : selected?.status === 'done'
                        ? 'Ready to export'
                        : selected?.status === 'error'
                          ? 'Conversion failed'
                          : selected
                            ? 'Waiting for conversion'
                            : 'Select a file from your queue'}
                </small>
              </div>
            </div>

            <div className="inspector-actions">
              {masterBundle && !isMasterSelected && (
                <button
                  title="Switch back to Master Combined Markdown"
                  onClick={() => setSelectedId('__master__')}
                >
                  <Layers size={15} /> <span>Master .md</span>
                </button>
              )}
              {activeOutputPath && desktopReady && (
                <button title="Open saved .md file" onClick={openSavedFile}>
                  <ExternalLink size={16} /> <span>Open .md</span>
                </button>
              )}
              <button
                title="Copy Markdown"
                aria-label="Copy Markdown"
                disabled={!activeMarkdown}
                onClick={copy}
              >
                {copied ? <CheckCheck size={16} /> : <Copy size={16} />}
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>
              <button className="save-button" disabled={!activeMarkdown} onClick={save}>
                <ArrowDownToLine size={16} /> <span>Save .md</span>
              </button>
            </div>
          </div>

          {isMasterSelected && (
            <div className="master-stats-bar">
              <span>
                <strong>{masterBundle.compactChars.toLocaleString()}</strong> chars ·{' '}
                <strong>~{masterBundle.compactTokensEst.toLocaleString()}</strong> est. tokens
                {masterBundle.savedPercent > 0 && (
                  <>
                    {' '}
                    (down from ~{masterBundle.rawTokensEst.toLocaleString()} ·{' '}
                    <em className="saved-pill">-{masterBundle.savedPercent}% saved</em>)
                  </>
                )}
              </span>
              <button
                className={`compact-toggle ${studioSettings.compactForAi ? 'on' : ''}`}
                onClick={() => {
                  const next = !studioSettings.compactForAi
                  updateSettings({ compactForAi: next })
                  combineMaster(next)
                }}
              >
                AI Compact: {studioSettings.compactForAi ? 'ON' : 'OFF'}
              </button>
            </div>
          )}

          {!isMasterSelected && selected?.error && (
            <div className="inspector-banner error">{selected.error}</div>
          )}
          {!isMasterSelected && !selected?.error && selected?.warning && (
            <div className="inspector-banner warning">{selected.warning}</div>
          )}

          <div className="view-bar">
            <div className="view-tabs" role="group" aria-label="Preview mode">
              {(['Rendered', 'Raw', 'Split'] as const).map((tab) => (
                <button
                  key={tab}
                  aria-pressed={view === tab}
                  className={view === tab ? 'active' : ''}
                  onClick={() => setView(tab)}
                >
                  {tab}
                </button>
              ))}
            </div>
            <div className="preview-label">
              <span /> MARKDOWN PREVIEW
            </div>
          </div>

          <div className={`preview-content ${view === 'Split' ? 'split' : ''}`}>
            {activeMarkdown ? (
              <>
                {view !== 'Raw' && (
                  <article className="markdown-body">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {activeMarkdown}
                    </ReactMarkdown>
                  </article>
                )}
                {view !== 'Rendered' && (
                  <pre className="raw-content">
                    <code>{activeMarkdown}</code>
                  </pre>
                )}
              </>
            ) : (
              <div className="preview-empty">
                <FileText size={28} />
                <strong>Nothing to preview yet</strong>
                <span>Convert this item to see its Markdown here.</span>
              </div>
            )}
          </div>

          <div className="inspector-footer">
            <span>
              <Check size={14} />{' '}
              {isMasterSelected
                ? `Master bundle ready (${masterBundle.docCount} docs)`
                : selected?.status === 'done'
                  ? 'Conversion complete'
                  : selected?.status === 'error'
                    ? 'Conversion error'
                    : 'Ready when you are'}
            </span>
            <span>
              UTF-8 <span className="footer-dot">•</span> Markdown
            </span>
          </div>
        </section>
      </div>

      <footer className="app-footer">
        <span>
          <span className="online-dot" />{' '}
          {desktopReady ? 'Local MarkItDown engine connected' : 'Static preview mode'}
        </span>
        <span>
          MarkItDown Studio <span className="footer-dot">·</span> PyMuPDF4LLM + RapidOCR
        </span>
      </footer>

      <AnimatePresence>
        {settingsOpen && (
          <SettingsPanel
            settings={studioSettings}
            onUpdate={updateSettings}
            close={() => setSettingsOpen(false)}
          />
        )}
      </AnimatePresence>

      <AnimatePresence>
        {formatsOpen && (
          <motion.div
            className="modal-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setFormatsOpen(false)}
          >
            <motion.div
              className="formats-modal"
              role="dialog"
              aria-modal="true"
              aria-labelledby="formats-title"
              initial={{ opacity: 0, scale: 0.96 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.96 }}
              onClick={(e) => e.stopPropagation()}
            >
              <button
                className="modal-close"
                aria-label="Close supported formats"
                onClick={() => setFormatsOpen(false)}
              >
                <X size={19} />
              </button>
              <div className="section-kicker">WORKS WITH YOUR FILES</div>
              <h2 id="formats-title">Supported formats</h2>
              <p>{supported}.</p>
              <div className="format-tags">
                {[
                  'PDF',
                  'DOCX',
                  'PPTX',
                  'XLSX / XLS',
                  'EPUB',
                  'HTML',
                  'CSV / JSON / XML',
                  'ZIP',
                  'Images (OCR)',
                  'Audio',
                  'Web / YouTube',
                ].map((f) => (
                  <span key={f}>{f}</span>
                ))}
              </div>
              <p className="modal-footnote">
                All conversions run locally on your machine via Microsoft MarkItDown, PyMuPDF4LLM,
                and RapidOCR.
              </p>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {notice && (
          <motion.div
            className="toast"
            role="status"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
          >
            {notice}
          </motion.div>
        )}
      </AnimatePresence>
    </main>
  )
}
