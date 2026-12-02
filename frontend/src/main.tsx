import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react"
import { createRoot } from "react-dom/client"
import { AddIcon, BookIcon, CheckIcon, DownIcon, EditorIcon, FlagIcon, HistoryIcon, RepeatIcon, SettingsIcon, VoiceIcon, MusicIcon } from "./solar-icons"
import { api, ApiError, exportNarration, type Entry, type Options, type Page, type Prefs, type Status, type Voice } from "./api"
import { NarrationOutput, updateNarration, type Paragraph } from "./narration"
import { PronunciationDialog, PronunciationPage, selectedPronunciationWord } from "./pronunciation"
import { Button, Select } from "./ui"
import "./style.css"

const defaults: Options = { exaggeration: .55, temperature: .60, cfg_weight: .50, repetition_penalty: 1.6, seed: null }
const presets = [
  ["Default", "پیش‌فرض", .55], ["Formal", "رسمی", .40], ["Conversational", "محاوره‌ای", .57],
  ["Documentary", "مستند", .44], ["Dramatic", "نمایشی", .67], ["News", "خبری", .37],
] as const
const pages = [
  ["studio", "استودیو", "Studio", EditorIcon],
  ["voices", "صداها", "Voices", VoiceIcon],
  ["dictionary", "واژه‌نامه", "Dictionary", BookIcon],
  ["history", "تاریخچه", "History", HistoryIcon],
  ["settings", "تنظیمات", "Settings", SettingsIcon],
  ["setup", "راه‌اندازی", "Setup", FlagIcon],
] as const
type Translate = (fa: string, en: string) => string
type Action = (path: string, method?: string, data?: object) => Promise<boolean>
const audioUrl = (entry: Entry) => `/api/history/${entry.id}/audio`
const size = (n: number) => n >= 1e9 ? `${(n / 1e9).toFixed(2)} GB` : `${(n / 1e6).toFixed(1)} MB`
const fallback: Prefs = { language: "fa", theme: "system", device: "auto" }
const editorCharacterLimit = 2000

function Panel({ title, icon, children, className = "" }: { title: string; icon?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><h2>{icon && <span className="panel-icon">{icon}</span>}{title}</h2>{children}</section>
}

function StartupDialog({ t, connectionLost }: { t: Translate; connectionLost: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const node = dialog.current
    node?.showModal()
    return () => node?.close()
  }, [])

  return <dialog ref={dialog} className="startup-dialog" aria-labelledby="startup-title"
    aria-describedby="startup-description" onCancel={event => event.preventDefault()}>
    <img className="startup-mark" src="/vajin-icon-180.png" width={52} height={52} alt="" />
    <h2 id="startup-title">{t("در حال بررسی آمادگی استودیو", "Checking studio readiness")}</h2>
    <p id="startup-description" role="status">{connectionLost
      ? t("سرور محلی هنوز در دسترس نیست. دوباره در حال اتصال هستیم.", "The local server is unavailable. Reconnecting…")
      : t("داریم محیط پردازش و فایل‌های مدل را بررسی می‌کنیم.", "We’re checking the processing environment and model files.")}</p>
    <div className="startup-progress" aria-hidden="true" />
  </dialog>
}

function Setup({ status, t, action, openStudio }: { status: Status; t: Translate; action: Action; openStudio: () => void }) {
  const [folder, setFolder] = useState("")
  const { model, runtime, generation, runtime_installation: installation } = status
  const estimate = installation.estimate
  const job = model.job
  const transfer = model.download_progress
  const busy = job.state === "install" || job.state === "validate"
  const pending = runtime.state === "installing" || runtime.state === "checking"
  const ready = runtime.state === "ready" && model.ready
  return <div className="setup">
    <Panel title={t("محیط پردازش", "Processing runtime")} icon={<span className="step">1</span>}>
      <p>{t("PyTorch، Chatterbox و کتابخانه‌های صوتی در محیط جداگانهٔ Python نصب می‌شوند.", "PyTorch, Chatterbox and audio libraries install in an isolated Python environment.")}</p>
      <div className="facts"><span dir="ltr">{status.platform} · Python {status.python}</span><span>{runtime.state === "ready" ? t("آماده", "Ready") : pending ? t("در حال آماده‌سازی…", "Preparing…") : t("نیاز به نصب", "Installation required")}</span></div>
      {estimate && <dl className="metrics">
        <div><dt>{t("دانلود وابستگی‌ها", "Dependency download")}</dt><dd dir="ltr">~{estimate.download_mb.join("–")} MB</dd></div>
        <div><dt>{t("فضای آزاد پیشنهادی برای نصب", "Recommended free space for installation")}</dt><dd dir="ltr">~{estimate.workspace_gb} GB</dd></div>
      </dl>}
      <p>{t("این برآورد برای نصب تازهٔ موتور است. Python و فایل‌های مدل جداگانه حساب می‌شوند.", "This estimate covers a fresh engine install. Python and model files are separate.")}</p>
      <details>
        <summary>{t("نسخه‌ها و پیش‌نیازها", "Versions and prerequisites")}</summary>
        <p><bdi>Python {installation.python_supported}</bdi>
          {t(" پشتیبانی می‌شود.", " is supported.")}
          {estimate && <> {t("اگر Python نصب نیست، حجم نصب‌کنندهٔ مرجع", "If Python is missing, the reference installer is")} <bdi>{installation.python_installer_version} · {estimate.python_installer_mb} MB</bdi>. <a href="https://www.python.org/downloads/release/python-31210/" target="_blank" rel="noreferrer">{t("دریافت از Python.org", "Download from Python.org")}</a></>}
        </p>
        <ul>{installation.packages.map(dependency => <li key={dependency}><bdi>{dependency.replace("==", " ")}</bdi></li>)}</ul>
      </details>
      {runtime.state !== "ready" && <div className="row">
        <Button disabled={pending} onClick={() => action("runtime")}>{t("نصب وابستگی‌ها", "Install dependencies")}</Button>
        <details><summary>{t("نصب دستی", "Manual installation")}</summary><code dir="ltr">python -m pip install -r backend/requirements-engine.txt</code><p>{t("دستور را داخل محیط مجازی برنامه اجرا کنید و برنامه را دوباره راه‌اندازی کنید.", "Run inside the application virtual environment and restart the app.")}</p></details>
      </div>}
      {runtime.state === "error" && <p className="error" dir="auto">{runtime.error}</p>}
    </Panel>
    <Panel title={t("مدل گفتار فارسی", "Persian speech model")} icon={<span className="step">2</span>}>
      <div className="model-title" dir="ltr">Chatterbox Persian Expressive <span>V{model.version}</span></div>
      <p>{t("تبدیل متن و بازآفرینی صدای مرجع روی همین دستگاه انجام می‌شود.", "Synthesis and reference voice cloning run on this device.")}</p>
      <dl className="metrics">
        <div><dt>{t("حجم تقریبی دانلود", "Estimated download")}</dt><dd dir="ltr">{size(model.download_bytes)}</dd></div>
        <div><dt>{t("فضای پیشنهادی مدل", "Recommended model space")}</dt><dd dir="ltr">{size(model.required_bytes)}</dd></div>
        <div><dt>{t("فضای آزاد", "Available space")}</dt><dd dir="ltr">{size(model.free_bytes)}</dd></div>
      </dl>
      <p className="path" dir="ltr">{model.directory}</p>
      {!model.ready && transfer && (busy || transfer.saved > 0) && <div className="transfer">
        <div className="spread">
          <span>{t("پیشرفت کل دانلود مدل", "Overall model download")}</span>
          <span dir="ltr">{size(transfer.saved)} / {size(transfer.total)}</span>
        </div>
        <progress aria-label={t("پیشرفت کل دانلود مدل", "Overall model download")} value={transfer.saved} max={transfer.total} />
        {job.file && <p role="status">
          {job.phase === "checking_prefix" ? t("در حال تطبیق بخش ذخیره‌شده برای ادامهٔ دانلود", "Matching saved bytes before resuming") :
            job.phase === "verifying" ? t("در حال بررسی سلامت فایل", "Verifying file integrity") :
            job.phase === "connecting" ? t("در حال اتصال برای دریافت فایل", "Connecting to download file") :
            t("در حال دریافت فایل", "Downloading file")} · <bdi>{job.file}</bdi>
          {!!job.speed && <> · <bdi>{size(job.speed)}/s</bdi></>}
        </p>}
      </div>}
      {job.error && <p className="error" dir="auto">{job.error}</p>}
      <div className="row">
        {model.ready ? <span className="good"><CheckIcon size={17} />{t("فایل‌ها آماده‌اند", "Files verified")}</span> :
          <Button disabled={busy} onClick={() => action("model", "POST", {})}><DownIcon size={16} />{t("دانلود مدل", "Download model")}</Button>}
        {busy && <Button variant="outline" onClick={() => action("model/cancel")}>{t("لغو", "Cancel")}</Button>}
        {!model.ready && <details><summary>{t("دریافت دستی", "Manual download")}</summary>
          <p>{t("این فایل‌ها را در یک پوشه قرار دهید و مسیر کامل پوشه را وارد کنید. برنامه اسکریپت موتور و توکن‌ساز را از منبع رسمی می‌گیرد.", "Save these files in one folder and enter its full path. The app fetches the engine script and tokenizer from their official sources.")}</p>
          <ul>{model.files.map(file => <li key={file.name}><a href={file.url} target="_blank" rel="noreferrer" dir="ltr">{file.name}</a></li>)}</ul>
          <form className="row" onSubmit={event => { event.preventDefault(); void action("model", "POST", { directory: folder }) }}>
            <label>{t("مسیر پوشه", "Folder path")}<input dir="ltr" value={folder} onChange={event => setFolder(event.target.value)} required /></label>
            <Button type="submit" variant="outline" disabled={busy}>{t("بررسی و وارد کردن", "Validate and import")}</Button>
          </form>
        </details>}
      </div>
    </Panel>
    {ready && <div className="row">
      <Button variant="outline" disabled={generation.state === "running"} onClick={() => action("model/test")}>{t("آزمایش موتور", "Test the engine")}</Button>
      <Button onClick={openStudio}>{t("ورود به استودیو", "Open Studio")}</Button>
      {generation.state === "running" && <span role="status">{t("در حال آزمایش…", "Testing…")}</span>}
      {generation.checked && <span className="good">{t("آزمایش تولید صدا موفق بود", "Speech test passed")} · {generation.device}</span>}
      {generation.error && <span className="error" dir="auto">{generation.error}</span>}
    </div>}
  </div>
}

function AudioOutput({ entry, t }: { entry: Entry; t: Translate }) {
  return <div className="audio-output">
    <audio controls preload="metadata" src={audioUrl(entry)} aria-label={t("پخش صدای تولیدشده", "Play generated speech")} />
    <div className="spread">
      <span dir="ltr">{entry.duration.toFixed(1)} s · {entry.device.toUpperCase()}</span>
      <div className="row">
        <a className="download" href={audioUrl(entry) + "?download=true"} download>{t("دانلود WAV", "Download WAV")}</a>
        <a className="download" href={audioUrl(entry) + "?format=mp3"} download>{t("دانلود MP3", "Download MP3")}</a>
      </div>
    </div>
  </div>
}

function App() {
  const [status, setStatus] = useState<Status>()
  const [page, setPage] = useState<Page>()
  const [voices, setVoices] = useState<Voice[]>([])
  const [history, setHistory] = useState<Entry[]>([])
  const [{ text, paragraphs }, setSpeech] = useState({ text: "", paragraphs: [] as Paragraph[], nextKey: 0 })
  const [selectedWord, setSelectedWord] = useState("")
  const [pronunciationSelection, setPronunciationSelection] = useState("")
  const [paragraphMode, setParagraphMode] = useState(false)
  const [narrationAudio, setNarrationAudio] = useState(() => new Map<string, string>())
  const [activeParagraph, setActiveParagraph] = useState<string>()
  const [exportingNarration, setExportingNarration] = useState(false)
  const [narrationDownload, setNarrationDownload] = useState<{ key: string; url: string }>()
  const [narrationExportError, setNarrationExportError] = useState("")
  const narrationDownloadLink = useRef<HTMLAnchorElement>(null)
  const [voice, setVoice] = useState("")
  const [options, setOptions] = useState(defaults)
  const [preset, setPreset] = useState("Default")
  const [query, setQuery] = useState("")
  const [oldest, setOldest] = useState(false)
  const [message, setMessage] = useState("")
  const [connectionLost, setConnectionLost] = useState(false)
  const [stopped, setStopped] = useState(false)
  const [elapsedClock, setElapsedClock] = useState(() => Date.now())
  const [editing, setEditing] = useState<Voice>()
  const [referencePreview, setReferencePreview] = useState("")
  const [voiceError, setVoiceError] = useState("")
  const [savingVoice, setSavingVoice] = useState(false)
  const pref = status?.preferences ?? fallback
  const t: Translate = (fa, en) => pref.language === "fa" ? fa : en
  const editorOverLimit = text.length > editorCharacterLimit
  const pronunciationShortcut = status?.platform.startsWith("Darwin") ? "Option + Shift + D" : "Alt + Shift + D"
  const characterLimitLabel = editorCharacterLimit.toLocaleString(pref.language)
  const setText = (next: string) => {
    setSelectedWord("")
    setSpeech(current => updateNarration(current, next))
  }
  const refresh = async () => {
    const next = await api<Status>("status")
    setStatus(next)
    setElapsedClock(Date.now())
    setPage(current => current ?? next.startup_page ?? undefined)
    return next
  }
  const refreshItems = async () => {
    const [savedVoices, savedHistory] = await Promise.all([api<Voice[]>("voices"), api<Entry[]>("history")])
    setVoices(savedVoices)
    setHistory(savedHistory)
  }
  const showError = (error: unknown) => setMessage(error instanceof Error ? error.message : String(error))
  useEffect(() => {
    if (stopped) return
    void refreshItems().catch(showError)
    let ended = false
    let timer: ReturnType<typeof setTimeout>
    let generation = ""
    async function poll() {
      try {
        const next = await refresh()
        if (ended) return
        setConnectionLost(false)
        const id = next.generation.item?.id ?? ""
        if (id && id !== generation) {
          generation = id
          await refreshItems().catch(showError)
        }
      } catch {
        if (!ended) setConnectionLost(true)
      } finally {
        if (!ended) timer = setTimeout(poll, 1200)
      }
    }
    void poll()
    return () => { ended = true; clearTimeout(timer) }
  }, [stopped])
  useEffect(() => {
    document.documentElement.lang = pref.language
    document.documentElement.dir = pref.language === "fa" ? "rtl" : "ltr"
    document.documentElement.dataset.theme = pref.theme
    const title = pref.language === "fa" ? "واجین – استودیوی هوشمند گفتار فارسی" : "Vajin – Persian AI Voice Studio"
    const slogan = pref.language === "fa" ? "به واژه‌ها صدا بده." : "Give words a voice."
    document.title = title
    document.querySelector('meta[name="description"]')?.setAttribute("content", slogan)
    document.querySelector('meta[property="og:title"]')?.setAttribute("content", title)
    document.querySelector('meta[property="og:description"]')?.setAttribute("content", slogan)
  }, [pref.language, pref.theme])
  useEffect(() => () => { if (referencePreview) URL.revokeObjectURL(referencePreview) }, [referencePreview])
  useEffect(() => {
    if (narrationDownload) return () => URL.revokeObjectURL(narrationDownload.url)
  }, [narrationDownload])

  const action: Action = async (path, method = "POST", data) => {
    setMessage("")
    try {
      await api(path, method, data)
      if (path === "stop") setStopped(true)
      else await Promise.all([refresh(), refreshItems()])
      return true
    } catch (error) {
      showError(error)
      return false
    }
  }
  const saveVoice = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = event.currentTarget
    setVoiceError("")
    setSavingVoice(true)
    try {
      const saved = await api<Voice>("voices", "POST", new FormData(form))
      setVoices(current => [saved, ...current.filter(item => item.id !== saved.id)])
      form.reset()
      setReferencePreview("")
    } catch (error) {
      const detail = error instanceof ApiError ? error.detail as { code?: string; seconds?: number } | null : null
      switch (detail?.code) {
        case "voice_duration": {
          const duration = detail.seconds?.toLocaleString(pref.language, { maximumFractionDigits: 2 })
          setVoiceError(t(`مدت فایل ${duration} ثانیه است. یک نمونهٔ ۵ تا ۳۰ ثانیه‌ای وارد کن.`, `The recording is ${duration} seconds. Choose a 5–30 second clip.`))
          break
        }
        case "voice_silent":
          setVoiceError(t("فایل انتخاب‌شده صدای قابل‌تشخیص ندارد.", "No audible sound was found in the recording."))
          break
        case "voice_format":
          setVoiceError(t("فایل باید نرخ نمونه‌برداری ۸ تا ۹۶ کیلوهرتز و حداکثر ۸ کانال داشته باشد.", "Use a recording at 8–96 kHz with up to 8 channels."))
          break
        case "voice_decode":
          setVoiceError(t("فایل خوانده نشد. یک فایل صوتی سالم با فرمت WAV، MP3، FLAC یا OGG وارد کن.", "The file could not be read. Choose a valid WAV, MP3, FLAC, or OGG recording."))
          break
        case "voice_form":
          setVoiceError(t("نام صدا را وارد کن و اجازهٔ استفاده از نمونه را تأیید کن.", "Enter a name and confirm permission to use the recording."))
          break
        default:
          setVoiceError(error instanceof Error ? error.message : String(error))
      }
    } finally {
      setSavingVoice(false)
    }
  }
  const generate = (draft: string, selected: string, settings: Options) =>
    action("generate", "POST", { text: draft, voice_id: selected || null, options: settings })
  const generateParagraph = async (paragraph: Paragraph) => {
    setActiveParagraph(paragraph.key)
    setMessage("")
    try {
      const { id } = await api<Status["generation"]>("generate", "POST", {
        text: paragraph.text, voice_id: voice || null, options,
      })
      if (!id) throw new Error(t("شناسهٔ تولید صدا دریافت نشد.", "The generation ID is missing."))
      let job = (await api<Status>("status")).generation
      while (job.id === id && job.state === "running") {
        await new Promise(resolve => setTimeout(resolve, 1200))
        job = (await api<Status>("status")).generation
      }
      if (job.id === id && job.state === "cancelled") return
      if (job.id === id && job.error) throw new Error(job.error)
      const clip = job.id === id ? job.item : (await api<Entry[]>("history")).find(item => item.id === id)
      if (!clip) throw new Error(t("صدای این پاراگراف ساخته نشد.", "This paragraph did not produce audio."))
      setNarrationAudio(current => new Map(current).set(paragraph.key, clip.id))
      setHistory(current => [clip, ...current.filter(item => item.id !== clip.id)])
    } catch (error) {
      showError(error)
    } finally {
      setActiveParagraph(undefined)
    }
  }
  const downloadNarration = async (clips: string[]) => {
    setExportingNarration(true)
    setNarrationDownload(undefined)
    setNarrationExportError("")
    try {
      const file = await exportNarration(clips)
      if (!file.size || file.type !== "audio/wav") {
        throw new Error(t("فایل صوتی قابل دانلود دریافت نشد.", "The server did not return a downloadable WAV."))
      }
      setNarrationDownload({ key: clips.join(","), url: URL.createObjectURL(file) })
    } catch (error) {
      setNarrationExportError(error instanceof Error ? error.message : String(error))
    } finally {
      setExportingNarration(false)
    }
  }
  const reuse = (entry: Entry) => {
    setText(entry.text)
    setParagraphMode(false)
    setVoice(entry.voice_id && voices.some(item => item.id === entry.voice_id) ? entry.voice_id : "")
    setPreset("")
    setOptions(entry.options)
    setPage("studio")
  }
  const ready = status?.model.ready && status?.runtime.state === "ready"
  const running = status?.generation.state === "running"
  const entry = status?.generation.item
  const audioById = useMemo(() => new Map(history.map(item => [item.id, item])), [history])
  const clips = paragraphs.map(paragraph => audioById.get(narrationAudio.get(paragraph.key) ?? ""))
  const clipIds = clips.flatMap(clip => clip ? [clip.id] : [])
  const downloadUrl = clipIds.length === paragraphs.length && narrationDownload?.key === clipIds.join(",")
    ? narrationDownload.url : undefined
  useEffect(() => {
    if (downloadUrl) narrationDownloadLink.current?.click()
  }, [downloadUrl])
  const filtered = history.filter(item => `${item.text} ${item.voice ?? ""}`.toLowerCase().includes(query.toLowerCase()))
  if (oldest) filtered.reverse()
  const currentPage = pages.find(item => item[0] === page)
  const description = {
    studio: t("متن فارسی را به گفتار تبدیل کن.", "Turn Persian text into speech."),
    setup: t("محیط پردازش و مدل گفتار را روی این دستگاه آماده کن.", "Prepare the runtime and speech model on this device."),
    voices: t("نمونه‌های صدای مرجع را اضافه و مدیریت کن.", "Add and manage reference recordings."),
    dictionary: "",
    history: "",
    settings: "",
  }
  return <div className="shell">
    {!page && <StartupDialog t={t} connectionLost={connectionLost} />}
    <aside className="rail">
      <div className="brand"><img className="brand-mark" src="/vajin-icon-180.png" width={42} height={42} alt="" /><div><strong>{t("واجین", "Vajin")}</strong><small>{t("به واژه‌ها صدا بده.", "Give words a voice.")}</small></div></div>
      <nav aria-label={t("بخش‌های برنامه", "Application sections")}>{pages.map(([id, fa, en, Icon]) =>
        <button key={id} disabled={!page} aria-current={page === id ? "page" : undefined} onClick={() => {
          if (page !== id) setSelectedWord("")
          setPage(id)
        }}><Icon size={18} weight="line-duotone" />{t(fa, en)}</button>)}</nav>
      <div className="local"><span />{t("پردازش روی این دستگاه", "On-device processing")}</div>
    </aside>
    <main>
      <div className="content">
        {page !== "dictionary" && <header className="page-header">
          {currentPage && <h1>{t(currentPage[1], currentPage[2])}</h1>}
          {page && description[page] && <p>{description[page]}</p>}
        </header>}
        {message && <div role="alert" className="error note" dir="auto">{message}</div>}
        {page && connectionLost && <p role="status" className="note">{t("اتصال به سرور محلی قطع شده. دوباره در حال اتصال هستیم.", "Connection to the local server was lost. Reconnecting…")}</p>}
        {stopped ? <p>{t("سرور متوقف شد. برای ادامه برنامه را دوباره اجرا کنید.", "The server stopped. Launch the application again to continue.")}</p> :
          status && page && <>
          {page === "setup" && <Setup status={status} t={t} action={action} openStudio={() => setPage("studio")} />}
          {page === "dictionary" && <PronunciationPage t={t} />}
          {page === "studio" && <>

            {!ready && <p className="note">{t("برای تولید صدا، راه‌اندازی را کامل کنید.", "Complete setup to generate speech.")} <Button variant="outline" onClick={() => setPage("setup")}>{t("راه‌اندازی", "Setup")}</Button></p>}
            <div className="studio-grid">
              <Panel className="editor-panel" title={t("متن گفتار", "Speech text")} icon={<EditorIcon size={18} />}>
                  <div className="editor-modes" role="group" aria-label={t("حالت ویرایش متن", "Text editor mode")}>
                    <Button variant="ghost" aria-pressed={!paragraphMode} onClick={() => setParagraphMode(false)}>{t("متن یکپارچه", "Single text")}</Button>
                    <Button variant="ghost" aria-pressed={paragraphMode} onClick={() => setParagraphMode(true)}>{t("نریشن پاراگرافی", "Paragraph narration")}</Button>
                  </div>
                  {paragraphMode && <p id="narration-hint">{t("بین پاراگراف‌ها یک سطر خالی بگذارید. صدای هر پاراگراف را در بخش‌های نریشن بسازید.", "Leave a blank line between paragraphs. Generate each paragraph in the narration sections.")}</p>}
                  <textarea className="editor" dir="auto" aria-label={t("متن گفتار", "Speech text")} aria-describedby={paragraphMode ? "narration-hint editor-count pronunciation-hint" : "editor-count pronunciation-hint"} aria-invalid={editorOverLimit || undefined} maxLength={editorCharacterLimit} value={text}
                    onChange={event => setText(event.target.value)}
                    onSelect={event => setSelectedWord(selectedPronunciationWord(event.currentTarget))}
                    onKeyDown={event => {
                      if (event.code !== "KeyD" || !event.altKey || !event.shiftKey || event.metaKey || event.ctrlKey || event.nativeEvent.isComposing) return
                      const word = selectedPronunciationWord(event.currentTarget)
                      if (!word) return
                      event.preventDefault()
                      setPronunciationSelection(word)
                    }}
                    placeholder={t("متن فارسی را اینجا بنویسید…", "Write your Persian text here…")} />
                  {selectedWord && <div className="row">
                    <Button variant="outline" className="pronunciation-action" aria-haspopup="dialog" aria-keyshortcuts="Alt+Shift+D" onClick={() => setPronunciationSelection(selectedWord)}>
                      {t("ثبت تلفظ", "Save pronunciation")} <kbd dir="ltr" aria-hidden="true">{pronunciationShortcut}</kbd>
                    </Button>
                  </div>}
                  {pronunciationSelection && <PronunciationDialog selection={pronunciationSelection} t={t} onClose={() => setPronunciationSelection("")} />}
                  <div className="spread"><span id="editor-count">{text.length.toLocaleString(pref.language)} / {characterLimitLabel} {t("نویسه", "characters")} · {text.trim().split(/\s+/).filter(Boolean).length.toLocaleString(pref.language)} {t("واژه", "words")}</span><Button variant="ghost" disabled={!text} onClick={() => setText("")}>{t("پاک کردن", "Clear")}</Button></div>
                  {editorOverLimit && <p className="error">{t(`برای تولید صدا، متن را به ${characterLimitLabel} نویسه یا کمتر برسانید.`, `Shorten the text to ${characterLimitLabel} characters or fewer to generate speech.`)}</p>}
                </Panel>
              <div className="studio-controls">
                <Panel title={t("تنظیمات صدا", "Voice controls")} icon={<SettingsIcon size={18} />}>
                  <div className="voice-field">
                    <label>
                      {t("صدا", "Voice")}
                      <Select value={voice} onChange={event => setVoice(event.target.value)}>
                        <option value="">{t("صدای پیش‌فرض مدل", "Model default voice")}</option>
                        {voices.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
                      </Select>
                    </label>
                    {voice && <audio className="voice-preview" controls preload="metadata"
                      aria-label={t("پیش‌نمایش صدای مرجع", "Reference voice preview")} src={`/api/voices/${voice}/audio`} />}
                  </div>
                  <Button variant="ghost" className="reference-action" onClick={() => setPage("voices")}><AddIcon size={18} />{t("افزودن صدای مرجع", "Add reference voice")}</Button>
                  <label>{t("پیش‌تنظیم", "Preset")}<Select value={preset} onChange={event => { setPreset(event.target.value); setOptions({ ...defaults, exaggeration: presets.find(item => item[0] === event.target.value)?.[2] ?? defaults.exaggeration }) }}><option value="" disabled>{t("سفارشی", "Custom")}</option>{presets.map(([en, fa]) => <option key={en} value={en}>{t(fa, en)}</option>)}</Select></label>
                  <details className="advanced"><summary>{t("تنظیمات پیشرفته", "Advanced settings")}</summary>
                    {([
                      ["exaggeration", "شدت بیان", "Exaggeration", .25, .70, "لهجه و فراز و فرود بیان", "Controls expressiveness and prosody."],
                      ["temperature", "تنوع بیان", "Temperature", .10, 1, "تنوع نمونه‌گیری", "Controls sampling variation."],
                      ["cfg_weight", "وزن هدایت", "Guidance weight", 0, 1, "میزان هدایت حین تولید", "Controls classifier-free guidance."],
                      ["repetition_penalty", "جریمهٔ تکرار", "Repetition penalty", 1, 3, "میزان جلوگیری از تکرار توکن", "Discourages repeated tokens."],
                    ] as const).map(([key, fa, en, min, max, faInfo, enInfo]) =>
                      <label className="range" key={key}><span className="spread">{t(fa, en)} <output dir="ltr">{options[key].toFixed(2)}</output></span><input type="range" min={min} max={max} step=".01" value={options[key]} onChange={event => { setOptions({ ...options, [key]: Number(event.target.value) }); setPreset("") }} /><small>{t(faInfo, enInfo)}</small></label>)}
                    <label>Seed<input type="number" min="0" max="4294967295" dir="ltr" value={options.seed ?? ""} onChange={event => { setOptions({ ...options, seed: event.target.value === "" ? null : Number(event.target.value) }); setPreset("") }} /></label>
                    <Button variant="outline" onClick={() => { setOptions(defaults); setPreset("Default") }}>{t("بازنشانی", "Reset")}</Button>
                  </details>
                  {running ? <Button className="w-full generate-action" variant="outline" onClick={() => action("generate/cancel")}>{t("لغو تولید", "Cancel generation")}</Button> :
                    !paragraphMode && <Button className="w-full generate-action" disabled={!ready || !text.trim() || editorOverLimit || Boolean(activeParagraph)} onClick={() => generate(text, voice, options)}>{t("تولید صدا", "Generate speech")}</Button>}
                </Panel>
                <Panel title={t("راهنمای ثبت تلفظ", "Pronunciation help")}>
                  <p id="pronunciation-hint" className="pronunciation-hint">
                    {t("روی یک واژه در متن دوبار کلیک کن یا آن را انتخاب کن تا دکمهٔ «ثبت تلفظ» ظاهر شود. دکمه را بزن یا از",
                      "Double-click or select a word in the text to show the Save pronunciation button. Click it or press")}{" "}
                    <kbd dir="ltr">{pronunciationShortcut}</kbd>{t(" استفاده کن.", ".")}
                  </p>
                </Panel>
              </div>
              <Panel className="output-panel" title={paragraphMode ? t("بخش‌های نریشن", "Narration sections") : t("خروجی صدا", "Audio output")} icon={<MusicIcon size={18} />}>
                  {paragraphMode ? <NarrationOutput paragraphs={paragraphs} clips={clips} active={activeParagraph} t={t}
                    busy={running || Boolean(activeParagraph)} canGenerate={Boolean(ready) && !editorOverLimit} exporting={exportingNarration} language={pref.language}
                    downloadUrl={downloadUrl} downloadLink={narrationDownloadLink} exportError={narrationExportError}
                    onGenerate={generateParagraph} onExport={() => downloadNarration(clipIds)} /> :
                    running ? <div role="status"><p>{t("در حال تولید صدا…", "Generating speech…")} · {status.generation.device?.toUpperCase()} · {Math.max(0, Math.floor(elapsedClock / 1000 - (status.generation.started ?? elapsedClock / 1000)))} s</p><progress aria-label={t("وضعیت تولید صدا", "Speech generation status")} /></div> : entry ?
                    <><AudioOutput entry={entry} t={t} /><div className="row"><Button variant="outline" onClick={() => generate(entry.text, entry.voice_id ?? "", entry.options)}><RepeatIcon size={16} />{t("تولید دوباره", "Regenerate")}</Button><Button variant="ghost" onClick={() => { if (confirm(t("این خروجی حذف شود؟", "Delete this audio?"))) void action(`history/${entry.id}`, "DELETE") }}>{t("حذف", "Delete")}</Button></div></> :
                    <div className="empty-state"><MusicIcon size={24} /><p>{t("خروجی پس از تولید در اینجا نمایش داده می‌شود.", "Generated audio appears here.")}</p></div>}
                  {!paragraphMode && status.generation.error && <p className="error" dir="auto">{status.generation.error}</p>}
                </Panel>
            </div>
          </>}
          {page === "voices" && <>

            <div className="stack page-stack">
              <Panel className="reference-voice-panel" title={t("افزودن صدای مرجع", "Add a reference voice")} icon={<AddIcon size={18} />}>
                <p>{t("از فایل‌هایی استفاده کن که اجازهٔ استفاده از صدای ضبط‌شده را داری.", "Use recordings you have permission to use.")}</p>
                <form className="stack" onSubmit={saveVoice}>
                  <label>{t("نام صدا", "Voice name")}<input name="name" required maxLength={80}/></label>
                  <label>{t("توضیحات", "Description")}<input name="description" maxLength={400}/></label>
                  <label>{t("نمونهٔ صوتی", "Reference recording")}<input name="audio" type="file" accept=".wav,.mp3,.flac,.ogg" required onChange={event => { const file = event.target.files?.[0]; setReferencePreview(file ? URL.createObjectURL(file) : "") }} /></label>
                  {referencePreview && <audio className="voice-preview" controls src={referencePreview} />}
                  <p>{t("WAV، MP3، FLAC یا OGG، از ۵ تا ۳۰ ثانیه و حداکثر ۲۵ مگابایت.", "WAV, MP3, FLAC, or OGG, 5–30 seconds and up to 25 MB.")}</p>
                  <label className="check"><input name="consent" type="checkbox" required value="true" />{t("برای استفاده از این صدا اجازه دارم.", "I have permission to use this voice.")}</label>
                  {voiceError && <p className="error" role="alert" dir="auto">{voiceError}</p>}
                  <Button type="submit" disabled={savingVoice || status.runtime.state !== "ready"}>
                    {savingVoice ? t("در حال ذخیره…", "Saving…") : t("ذخیرهٔ صدا", "Save voice")}
                  </Button>
                </form>
              </Panel>
              {voices.length === 0 && <div className="empty-state"><VoiceIcon size={24} /><p>{t("هنوز صدایی ذخیره نشده است.", "No voices saved yet.")}</p></div>}
              {voices.map(item => <Panel key={item.id} className="saved-voice-panel" title={item.name}>
                {editing?.id === item.id ? <form className="stack" onSubmit={async event => { event.preventDefault(); if (await action(`voices/${item.id}`, "PUT", { name: editing.name, description: editing.description })) setEditing(undefined) }}>
                  <label>{t("نام صدا", "Voice name")}<input value={editing.name} onChange={event => setEditing({ ...editing, name: event.target.value })} required maxLength={80} /></label>
                  <label>{t("توضیحات", "Description")}<input value={editing.description} onChange={event => setEditing({ ...editing, description: event.target.value })} maxLength={400} /></label>
                  <div className="row"><Button type="submit">{t("ذخیره", "Save")}</Button><Button variant="ghost" onClick={() => setEditing(undefined)}>{t("لغو", "Cancel")}</Button></div>
                </form> : item.description && <p>{item.description}</p>}
                <audio className="voice-preview" controls preload="none" src={`/api/voices/${item.id}/audio`}
                  aria-label={t(`پخش صدای ${item.name}`, `Play ${item.name}`)} />
                <div className="row">
                  <Button variant="outline" onClick={() => { setVoice(item.id); setPage("studio") }}>{t("استفاده در استودیو", "Use in Studio")}</Button>
                  <Button variant="ghost" onClick={() => setEditing(item)}>{t("ویرایش", "Edit")}</Button>
                  <Button variant="ghost" onClick={async () => { if (confirm(t("این صدا حذف شود؟", "Delete this voice?")) && await action(`voices/${item.id}`, "DELETE") && voice === item.id) setVoice("") }}>{t("حذف", "Delete")}</Button>
                </div>
              </Panel>)}
            </div>
          </>}
          {page === "history" && <>

            <div className="row search page-stack"><label>{t("جست‌وجو", "Search")}<input value={query} onChange={event => setQuery(event.target.value)} /></label><label>{t("ترتیب", "Sort")}<Select value={oldest ? "old" : "new"} onChange={event => setOldest(event.target.value === "old")}><option value="new">{t("جدیدترین", "Newest")}</option><option value="old">{t("قدیمی‌ترین", "Oldest")}</option></Select></label></div>
            <div className="stack page-stack">
              {!filtered.length && <div className="empty-state"><HistoryIcon size={24} /><p>{query ? t("نتیجه‌ای پیدا نشد.", "No matching results.") : t("هنوز خروجی‌ای ذخیره نشده است.", "No generated audio yet.")}</p></div>}
              {filtered.map(item => <Panel key={item.id} title={item.voice || t("صدای پیش‌فرض", "Default voice")}>
                <p>{new Date(item.created).toLocaleString(pref.language)} · {item.elapsed.toFixed(1)} s · V{item.model}</p>
                <details><summary>{t("متن و تنظیمات", "Text and settings")}</summary><p dir="auto" className="original">{item.text}</p><pre dir="ltr">{JSON.stringify(item.options, null, 2)}</pre></details>
                <AudioOutput entry={item} t={t} />
                <div className="row"><Button variant="outline" onClick={() => reuse(item)}>{t("باز کردن در استودیو", "Reuse in Studio")}</Button>
                  <Button variant="outline" disabled={!ready || running || Boolean(item.voice_id && !voices.some(saved => saved.id === item.voice_id))} onClick={() => { reuse(item); void generate(item.text, item.voice_id ?? "", item.options) }}>{t("تولید دوباره", "Regenerate")}</Button>
                  <Button variant="ghost" onClick={() => { if (confirm(t("این خروجی حذف شود؟", "Delete this audio?"))) void action(`history/${item.id}`, "DELETE") }}>{t("حذف", "Delete")}</Button></div>
              </Panel>)}
            </div>
          </>}
          {page === "settings" && <>

            <div className="stack page-stack">
              <Panel title={t("ظاهر و زبان", "Appearance and language")}>
                <label>{t("زبان", "Language")}<Select value={pref.language} onChange={event => action("preferences", "PUT", { ...pref, language: event.target.value })}><option value="fa">فارسی</option><option value="en">English</option></Select></label>
                <label>{t("پوسته", "Theme")}<Select value={pref.theme} onChange={event => action("preferences", "PUT", { ...pref, theme: event.target.value })}><option value="system">{t("سیستم", "System")}</option><option value="light">{t("روشن", "Light")}</option><option value="dark">{t("تیره", "Dark")}</option></Select></label>
              </Panel>
              <Panel title={t("مدل و پردازش", "Model and processing")}>
                <p dir="ltr">Chatterbox Persian Expressive V{status.model.version}</p>
                <label>{t("دستگاه پردازش", "Processing device")}<Select value={pref.device} onChange={event => action("preferences", "PUT", { ...pref, device: event.target.value })}><option value="auto">{t("خودکار", "Auto")}</option>{[...new Set([...status.runtime.devices, pref.device])].filter(item => item !== "auto").map(item => <option key={item} value={item}>{item.toUpperCase()}</option>)}</Select></label>
                <p>{t("دستگاه فعال", "Active device")} · {status.active_device?.toUpperCase() ?? "—"}</p>
                <div className="row"><Button variant="outline" onClick={() => setPage("setup")}>{t("مدیریت راه‌اندازی", "Manage setup")}</Button><Button variant="outline" disabled={running} onClick={() => action("model/unload")}>{t("آزادسازی مدل از حافظه", "Unload model")}</Button></div>
              </Panel>
              <Panel title={t("داده‌ها و برنامه", "Data and application")}>
                <p className="path" dir="ltr">{status.data}</p>
                <p>{t("واجین – استودیوی هوشمند گفتار فارسی", "Vajin – Persian AI Voice Studio")} · <bdi>{status.version}</bdi></p>
                <div className="row"><a href="https://huggingface.co/ramin-mahmoodi/Chatterbox-Persian-Expressive" target="_blank" rel="noreferrer">{t("منبع و مجوز مدل", "Model source and license")}</a><Button variant="outline" onClick={() => { if (confirm(t("سرور متوقف می‌شود. برای ادامه باید برنامه را دوباره اجرا کنید.", "Stopping the server requires relaunching the application to continue."))) void action("stop") }}>{t("توقف سرور", "Stop server")}</Button></div>
              </Panel>
            </div>
          </>}
        </>}
      </div>
    </main>
  </div>
}

createRoot(document.getElementById("root")!).render(<App />)
