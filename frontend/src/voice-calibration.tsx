import { useEffect, useState } from "react"
import { api, type CalibrationJob, type Options, type Voice } from "./api"
import { Button, Select } from "./ui"
import { VoiceComparison } from "./voice-comparison"

type Quality = { duration: number; speech_seconds: number; warnings: string[] }
type Candidate = {
  id: number; setting: string; interval: [number, number] | null; options: Options
  cosine: number | null; cer: number | null; transcript: string | null
  intelligibility: "unchecked" | "passed" | "failed"; usable_audio: boolean; error?: string
}
type Result = {
  run: string; passage: string; scope: "separate_recording" | "held_out_excerpt" | "same_recording"
  held_out: [number, number] | null; warning: string | null
  metric_warnings: Record<string, string>; candidates: Candidate[]; recommended: number | null
}
type Props = {
  voice: Voice; voices: Voice[]; job?: CalibrationJob; ready: boolean; busy: boolean
  t: (fa: string, en: string) => string
  onRefresh: () => Promise<unknown>; onSave: (voice: Voice) => void
}

export function VoiceCalibration({ voice, voices, job, ready, busy, t, onRefresh, onSave }: Props) {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<{ quality: Quality; result: Result | null }>()
  const [evaluation, setEvaluation] = useState("")
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  const endpoint = `voices/${voice.id}/fidelity`
  const voiceJob = job?.voice_id === voice.id ? job : undefined
  const current = voiceJob?.mode !== "comparison" ? voiceJob : undefined
  const working = current?.state === "running"
  useEffect(() => {
    if (!open || working) return
    let disposed = false
    api<{ quality: Quality; result: Result | null }>(endpoint)
      .then(value => { if (!disposed) setData(value) })
      .catch(reason => { if (!disposed) setError(String(reason.message ?? reason)) })
    return () => { disposed = true }
  }, [open, endpoint, working, current?.id])
  const perform = async (operation: () => Promise<unknown>) => {
    setPending(true)
    setError("")
    try { await operation() }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)) }
    finally { setPending(false) }
  }
  const warningText: Record<string, string> = {
    little_speech: t("گفتار کمی تشخیص داده شد.", "Little speech was detected."),
    short_recording: t("این ضبط برای برش ۶ ثانیه‌ای کوتاه است.", "This recording is too short for a six-second window."),
    quiet_recording: t("سطح صدا پایین است.", "The recording level is low."),
    clipping: t("بخش‌هایی از صدا بریده یا دچار اعوجاج شده‌اند.", "Parts of the recording reach the clipping level."),
    low_contrast: t("اختلاف سطح گفتار و پس‌زمینه کم است.", "Speech and background levels are close."),
  }
  const result = data?.result
  return <details className="voice-calibration" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{t("کالیبراسیون آزمایشی صدا", "Experimental voice calibration")}</summary>
    {open && <div className="stack">
      {data && <>
        <p>{t("گفتار تخمینی", "Estimated speech")} <bdi>{data.quality.speech_seconds.toFixed(1)} / {data.quality.duration.toFixed(1)} s</bdi></p>
        {data.quality.warnings.length > 0 && <ul>{data.quality.warnings.map(code => <li key={code}>{warningText[code]}</li>)}</ul>}
      </>}
      <label>{t("ضبط دوم از همین گوینده", "Second recording of the same speaker")}
        <Select disabled={working || pending} value={evaluation} onChange={event => setEvaluation(event.target.value)}>
          <option value="">{t("در صورت امکان بخشی از همین ضبط جدا شود", "Reserve part of this recording when possible")}</option>
          {voices.filter(item => item.id !== voice.id).map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
        </Select>
      </label>
      <div className="row">
        {working ? <Button variant="outline" disabled={pending} onClick={() => void perform(async () => {
          await api(`calibration/${current.id}/cancel`, "POST")
          await onRefresh()
        })}>{t("لغو کالیبراسیون", "Cancel calibration")}</Button> :
          <Button variant="outline" disabled={!ready || busy || pending} onClick={() => void perform(async () => {
            await api(endpoint, "POST", { evaluation_voice_id: evaluation || null })
            await onRefresh()
          })}>{t("ساخت نمونه‌های مقایسه", "Generate comparison samples")}</Button>}
        {voice.fidelity && <Button variant="ghost" disabled={busy || pending} onClick={() => void perform(async () =>
          onSave(await api<Voice>(endpoint, "DELETE"))
        )}>{t("بازگشت به مرجع اولیه", "Restore original reference")}</Button>}
      </div>
      {working && <div role="status">
        <p>{current.phase === "scoring" ? t("در حال ارزیابی نمونه", "Scoring sample") :
          current.phase === "synthesizing" ? t("در حال ساخت نمونه", "Generating sample") :
            t("در حال آماده‌سازی کالیبراسیون", "Preparing calibration")}
          {Boolean(current.total) && <bdi> · {current.completed ?? 0} / {current.total}</bdi>}</p>
        <progress aria-label={t("پیشرفت کالیبراسیون", "Calibration progress")}
          value={current.total ? current.completed : undefined} max={current.total || undefined} />
      </div>}
      {current?.state === "cancelled" && <p role="status">{t("کالیبراسیون لغو شد.", "Calibration cancelled.")}</p>}
      {(error || current?.error) && <p className="error" role="alert" dir="auto">{error || current?.error}</p>}
      <VoiceComparison voice={voice} endpoint={`${endpoint}/comparison`} busy={busy} ready={ready}
        job={voiceJob?.mode === "comparison" ? voiceJob : undefined} t={t} onRefresh={onRefresh} />
      {result && <>
        <p dir="auto" className="original">{result.passage}</p>
        <p>{result.scope === "separate_recording" ? t("مرجع ارزیابی، یک ضبط جداگانه است.", "Evaluation uses a separate recording.") :
          result.scope === "held_out_excerpt" ? t("مرجع ارزیابی، بخش جداشده‌ای از همین ضبط است.", "Evaluation uses a reserved excerpt of this recording.") :
            t("ارزیابی با همان صدای مرجع، صرفاً برای مقایسهٔ اولیه است.", "Evaluation uses the conditioning recording for exploration.")}
          {result.held_out && <bdi> · {result.held_out.join("–")} s</bdi>}</p>
        {result.warning && <p>{t("ضبط دوم برای ارزیابی مناسب نبود.", "The second recording could not be used for scoring.")}</p>}
        {Object.keys(result.metric_warnings).length > 0 && <details>
          <summary>{t("جزئیات امتیازهای در دسترس نبودۀ این آزمایش", "Scoring limitations and setup details")}</summary>
          <p>{t("برای نصب مدل‌های محلی به راهنمای برنچ مراجعه کنید. نمونه‌ها قابل شنیدن و انتخاب‌اند.", "See the branch README for local scorer setup. Samples can still be auditioned and selected.")}</p>
          {Object.entries(result.metric_warnings).map(([metric, detail]) => <p key={metric} dir="auto">{detail}</p>)}
        </details>}
        <p>{t("شباهت گوینده با کسینوس از ۱− تا ۱ اندازه‌گیری می‌شود. برای انتخاب، تلفظ و شباهت صدا را با گوش بررسی کنید.", "Speaker cosine ranges from −1 to 1. Listen for both likeness and pronunciation before selecting.")}</p>
        <ol className="calibration-samples">
          {result.candidates.map(candidate => {
            const selected = voice.fidelity?.run === result.run && voice.fidelity.candidate === candidate.id
            return <li key={candidate.id} className="stack">
              <strong>{candidate.interval ? <bdi>{candidate.interval.join("–")} s</bdi> : t("مرجع اولیه", "Original reference")}
                {" · "}{candidate.setting === "default" ? t("تنظیمات پیش‌فرض", "Default settings") : t("بیان و دمای کمتر", "Lower expression and temperature")}
                {result.recommended === candidate.id && <> · {t("پیشنهاد خودکار", "Recommended")}</>}
                {selected && <> · {t("انتخاب‌شده", "Selected")}</>}</strong>
              {!candidate.error && <audio controls preload="none" src={`/api/${endpoint}/${result.run}/samples/${candidate.id}`}
                aria-label={t(`پخش نمونهٔ ${candidate.id + 1}`, `Play sample ${candidate.id + 1}`)} />}
              <p>{candidate.cosine !== null ? <>{t("کسینوس", "Cosine")} <bdi>{candidate.cosine.toFixed(4)}</bdi> · </> :
                result.scope === "held_out_excerpt" && !candidate.interval &&
                  <>{t("مرجع اولیه شامل بخش ارزیابی است.", "The original reference includes the reserved excerpt.")}{" "}</>}
                {t("بررسی بازشناسی گفتار", "Transcription check")} {" "}
                {candidate.intelligibility === "passed" ? t("قبول", "Passed") :
                  candidate.intelligibility === "failed" ? t("ناموفق", "Failed") : t("انجام نشده", "Unchecked")}
                {candidate.cer !== null && <bdi> · CER {candidate.cer.toFixed(3)}</bdi>}</p>
              {candidate.transcript && <p dir="auto">{candidate.transcript}</p>}
              {candidate.error && <p className="error" dir="auto">{candidate.error}</p>}
              {candidate.usable_audio && <div><Button variant="outline" disabled={busy || pending || selected}
                onClick={() => void perform(async () => onSave(await api<Voice>(endpoint, "PUT", {
                  run: result.run, candidate: candidate.id,
                })))}>{t("ذخیره برای این صدا", "Use for this voice")}</Button></div>}
            </li>
          })}
        </ol>
      </>}
    </div>}
  </details>
}
