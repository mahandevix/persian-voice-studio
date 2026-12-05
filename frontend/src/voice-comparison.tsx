import { useEffect, useRef, useState, type SyntheticEvent } from "react"
import { api, type CalibrationJob, type Voice } from "./api"
import { Button, Select } from "./ui"

type Expression = "calm" | "neutral" | "expressive" | "angry"
type Segment = { text: string; expression: Expression; pause_ms: number }
type Plan = { interval: [number, number]; segments: Segment[] }
type Variant = "baseline" | "calibrated" | "suggested" | "tagged"
type Sample = { variant: Variant; duration: number; cosine: number | null; cer: number | null; transcript: string | null }
type Comparison = Plan & {
  run: string; samples: Sample[]; metric_warnings: Record<string, string>; preferred?: Variant
  calibration: { run: string; candidate: number }
  suggested_segments?: Segment[] | null
}
type Props = {
  voice: Voice; endpoint: string; ready: boolean; busy: boolean; job?: CalibrationJob
  t: (fa: string, en: string) => string; onRefresh: () => Promise<unknown>
}

export function VoiceComparison({ voice, endpoint, ready, busy, job, t, onRefresh }: Props) {
  const [text, setText] = useState("")
  const [plan, setPlan] = useState<Plan>()
  const [result, setResult] = useState<Comparison | null>()
  const [pending, setPending] = useState("")
  const [error, setError] = useState("")
  const editor = useRef<HTMLTextAreaElement>(null)
  const playing = useRef<HTMLAudioElement>(null)
  const playOne = (event: SyntheticEvent<HTMLAudioElement>) => {
    if (playing.current !== event.currentTarget) playing.current?.pause()
    playing.current = event.currentTarget
  }
  const working = job?.state === "running"
  useEffect(() => {
    if (working) return
    let disposed = false
    api<Comparison | null>(endpoint)
      .then(saved => { if (!disposed) setResult(saved) })
      .catch(reason => { if (!disposed) setError(String(reason.message ?? reason)) })
    return () => { disposed = true }
  }, [endpoint, job?.id, working])

  const perform = async (label: string, operation: () => Promise<unknown>) => {
    setPending(label)
    setError("")
    try { await operation() }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setPending("") }
  }
  const propose = async (value: string) => {
    setPlan(undefined)
    setPlan(await api<Plan>(`${endpoint}/plan`, "POST", { text: value }))
  }
  const expressions = {
    neutral: t("بدون تگ", "No tag"),
    calm: t("آرام", "Calm"),
    expressive: t("پرانرژی", "Expressive"),
    angry: t("خشمگین (آزمایشی)", "Angry (experimental)"),
  }
  const names = {
    baseline: t("پیش‌فرض با مرجع اولیه", "Default with original reference"),
    calibrated: t("کالیبره", "Calibrated"),
    suggested: t("کالیبره با تگ‌های پیشنهادی", "Calibrated with suggested tags"),
    tagged: result?.suggested_segments ? t("کالیبره با تگ‌های دستی", "Calibrated with edited tags") :
      t("کالیبره با تگ‌ها", "Calibrated with tags"),
  }
  const taggedText = (segment: Segment) =>
    `${segment.expression === "neutral" ? "" : `[${expressions[segment.expression]}] `}${segment.text}${segment.pause_ms ? ` [${t("مکث", "Pause")} ${segment.pause_ms} ms]` : ""}`
  const planDisabled = Boolean(pending) || busy
  const savedProfile = voice.fidelity
  return <section className="stack comparison-panel">
    <h3>{t("مقایسهٔ کالیبراسیون و تگ‌های لحن", "Compare calibration and expression tags")}</h3>
    {!savedProfile && <p>{t("ابتدا یکی از نمونه‌های کالیبراسیون را برای این صدا ذخیره کن.", "Save one calibration sample for this voice first.")}</p>}
    {savedProfile && <>
      <div>
        <p>{t("بخش مرجع برای پیشنهاد تگ", "Reference excerpt used to suggest tags")}</p>
        <audio controls preload="none" onPlay={playOne} src={`/api/${endpoint}/reference?v=${savedProfile.run}`}
          aria-label={t("پخش بخش مرجع", "Play reference excerpt")} />
      </div>
      <label>{t("متن مقایسه", "Comparison text")}
        <textarea ref={editor} rows={2} maxLength={180} dir="auto" value={text} disabled={Boolean(pending) || working}
          onChange={event => { setText(event.target.value); setPlan(undefined) }}
          placeholder={t("متن همین بخش را وارد کن تا واژه‌ها هم یکسان باشند.", "Enter the excerpt text to compare the same words.")} />
      </label>
      <div className="row">
        <Button variant="outline" disabled={!ready || planDisabled} onClick={() => void perform("transcribe", async () => {
          const recognized = await api<{ text: string }>(`${endpoint}/transcript`, "POST")
          const value = recognized.text
          setText(value)
          setPlan(undefined)
          if (value.length > 180) throw new Error(t("متن بازشناسی‌شده را به ۱۸۰ نویسه برسان.", "Shorten the transcription to 180 characters."))
          await propose(value)
        })}>{pending === "transcribe" ? t("در حال خواندن ضبط…", "Transcribing…") : t("بازشناسی متن مرجع و پیشنهاد تگ", "Transcribe reference and suggest tags")}</Button>
        <Button variant="outline" disabled={planDisabled || !text.trim() || text.length > 180}
          onClick={() => void perform("plan", () => propose(text))}>{t("پیشنهاد تگ برای این متن", "Suggest tags for this text")}</Button>
      </div>
      {plan && <>
        <ol className="calibration-samples">
          {plan.segments.map((segment, index) => <li className="stack" key={index}>
            <p dir="auto">{taggedText(segment)}</p>
            <div className="row">
              <label>{t("لحن", "Expression")}<Select value={segment.expression} disabled={planDisabled}
                onChange={event => setPlan({ ...plan, segments: plan.segments.map((item, position) => position === index ?
                  { ...item, expression: event.target.value as Expression } : item) })}>
                {Object.entries(expressions).map(([value, name]) => <option value={value} key={value}>{name}</option>)}
              </Select></label>
              {index < plan.segments.length - 1 && <label>{t("مکث پس از بخش، میلی‌ثانیه", "Pause after section, milliseconds")}
                <input type="number" min={0} max={900} step={10} value={segment.pause_ms} disabled={planDisabled}
                  onChange={event => setPlan({ ...plan, segments: plan.segments.map((item, position) => position === index ?
                    { ...item, pause_ms: Math.min(900, Math.max(0, Math.round(Number(event.target.value)))) } : item) })} />
              </label>}
            </div>
          </li>)}
        </ol>
        <div><Button variant="outline" disabled={planDisabled || !ready}
          onClick={() => void perform("generate", async () => {
            await api(endpoint, "POST", plan)
            await onRefresh()
          })}>{t("ساخت خوانش‌های مقایسه", "Generate comparison reads")}</Button></div>
      </>}
    </>}
    {working && <div role="status">
      <p>{job.phase === "scoring" ? t("در حال بررسی نمونه‌ها", "Scoring the samples") :
        t("در حال ساخت خوانش‌ها", "Generating the comparison")}
        {Boolean(job.total) && <bdi> · {job.completed ?? 0} / {job.total}</bdi>}</p>
      <progress aria-label={t("پیشرفت مقایسه", "Comparison progress")}
        value={job.total ? job.completed : undefined} max={job.total || undefined} />
      <Button variant="outline" disabled={Boolean(pending)} onClick={() => void perform("cancel", async () => {
        await api(`calibration/${job.id}/cancel`, "POST")
        await onRefresh()
      })}>{t("لغو مقایسه", "Cancel comparison")}</Button>
    </div>}
    {job?.state === "cancelled" && <p role="status">{t("مقایسه لغو شد.", "Comparison cancelled.")}</p>}
    {(error || job?.error) && <p className="error" role="alert" dir="auto">{error || job?.error}</p>}
    {result && <>
      <p dir="auto">{result.segments.map(segment => segment.text).join(" ")}</p>
      {savedProfile && <div><Button variant="outline" disabled={planDisabled} onClick={() => {
        setText(result.segments.map(segment => segment.text).join(" "))
        setPlan({ interval: result.interval, segments: result.segments })
        editor.current?.focus()
      }}>{t("ویرایش تگ‌های همین مقایسه", "Edit tags for this comparison")}</Button></div>}
      {savedProfile && (savedProfile.run !== result.calibration.run || savedProfile.candidate !== result.calibration.candidate) &&
        <p>{t("این نمونه‌ها با انتخاب کالیبراسیون قبلی ساخته شدند.", "These samples use an earlier calibration choice.")}</p>}
      <p>{t("کسینوس بر اساس همین بخش مرجع محاسبه شده و برای مقایسهٔ اولیه است.", "Cosine uses this reference excerpt and is exploratory.")}</p>
      {Object.keys(result.metric_warnings).length > 0 &&
        <p>{t("بعضی امتیازها در دسترس نبودند. فایل‌ها قابل پخش‌اند.", "Some scores were unavailable. The audio is ready to audition.")}</p>}
      <ol className="calibration-samples">
        <li className="stack">
          <strong>{t("ضبط اصلی", "Original recording")} · <bdi>{result.interval.join("–")} s</bdi></strong>
          <audio controls preload="none" onPlay={playOne} src={`/api/${endpoint}/${result.run}/original`}
            aria-label={t("پخش ضبط اصلی", "Play original recording")} />
        </li>
        {result.samples.map(sample => <li key={sample.variant} className="stack">
          <strong>{names[sample.variant]}{result.preferred === sample.variant && <> · {t("انتخاب من", "My preference")}</>}</strong>
          {sample.variant === "suggested" && result.suggested_segments &&
            <p dir="auto">{result.suggested_segments.map(taggedText).join(" ")}</p>}
          {sample.variant === "tagged" && <p dir="auto">{result.segments.map(taggedText).join(" ")}</p>}
          <audio controls preload="none" onPlay={playOne} src={`/api/${endpoint}/${result.run}/${sample.variant}`}
            aria-label={names[sample.variant]} />
          <p>
            <bdi>{sample.duration.toFixed(2)} s</bdi>
            {sample.cosine !== null && <> · {t("کسینوس", "Cosine")} <bdi>{sample.cosine.toFixed(4)}</bdi></>}
            {sample.cer !== null && <> · <bdi>CER {sample.cer.toFixed(3)}</bdi></>}
          </p>
          <div><Button variant="ghost" disabled={Boolean(pending) || result.preferred === sample.variant}
            onClick={() => void perform("select", async () => {
              setResult(await api<Comparison>(endpoint, "PUT", { run: result.run, variant: sample.variant }))
            })}>{t("این خوانش نزدیک‌تر است", "This read sounds closer")}</Button></div>
        </li>)}
      </ol>
    </>}
  </section>
}
