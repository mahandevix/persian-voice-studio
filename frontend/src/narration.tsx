import type { Ref } from "react"
import type { Entry } from "./api"
import { MusicIcon, RepeatIcon } from "./solar-icons"
import { Button } from "./ui"

export type Paragraph = { key: string; text: string }
type NarrationDraft = { text: string; paragraphs: Paragraph[]; nextKey: number }
type Translate = (fa: string, en: string) => string

export const MAX_NARRATION_PARAGRAPHS = 256

export function updateNarration(previous: NarrationDraft, text: string): NarrationDraft {
  const before = previous.paragraphs
  const parts = text.split(/\r?\n(?:[^\S\r\n]*\r?\n)+/).map(part => part.trim()).filter(Boolean)
  let start = 0
  while (start < parts.length && parts[start] === before[start]?.text) start++
  let oldEnd = before.length
  let newEnd = parts.length
  // Match edits from both ends before matching repeated text inside the edit.
  while (oldEnd > start && newEnd > start && before[oldEnd - 1].text === parts[newEnd - 1]) {
    oldEnd--
    newEnd--
  }
  const available = new Map<string, Paragraph[]>()
  for (const paragraph of before.slice(start, oldEnd).reverse()) {
    const sameText = available.get(paragraph.text) ?? []
    sameText.push(paragraph)
    available.set(paragraph.text, sameText)
  }
  let nextKey = previous.nextKey
  const edited = parts.slice(start, newEnd).map(part =>
    available.get(part)?.pop() ?? { key: String(nextKey++), text: part },
  )
  return { text, paragraphs: [...before.slice(0, start), ...edited, ...before.slice(oldEnd)], nextKey }
}

type Props = {
  paragraphs: Paragraph[]
  clips: (Entry | undefined)[]
  active: string | undefined
  busy: boolean
  canGenerate: boolean
  exporting: boolean
  downloadUrl: string | undefined
  downloadLink: Ref<HTMLAnchorElement>
  exportError: string
  language: string
  t: Translate
  onGenerate: (paragraph: Paragraph) => void
  onExport: () => void
}

export function NarrationOutput({ paragraphs, clips, active, busy, canGenerate, exporting, downloadUrl, downloadLink, exportError, language, t, onGenerate, onExport }: Props) {
  if (!paragraphs.length) return <p>{t("متن نریشن را وارد کنید.", "Enter narration text.")}</p>
  if (paragraphs.length > MAX_NARRATION_PARAGRAPHS) {
    return <p role="status">{t("طول نریشن را به حداکثر ۲۵۶ پاراگراف کاهش دهید.", "Shorten the narration to 256 paragraphs or fewer.")}</p>
  }
  const complete = clips.filter(Boolean).length
  return <>
    <div className="narration-summary row" aria-busy={exporting}>
      <p role="status">{complete.toLocaleString(language)} / {paragraphs.length.toLocaleString(language)} {t("بخش آماده", "paragraphs ready")}</p>
      <Button disabled={busy || exporting || complete !== paragraphs.length} onClick={onExport}>
        {exporting && <span className="activity-spinner" aria-hidden="true" />}
        {exporting ? t("در حال آماده‌سازی فایل…", "Preparing audio file…") : t("دانلود نریشن کامل", "Download full narration")}
      </Button>
    </div>
    <div className="narration-export-status" aria-live="polite">
      {exporting && <p>{t("در حال ترکیب صدای پاراگراف‌ها…", "Combining paragraph audio…")}</p>}
      {downloadUrl && <p>{t("فایل آماده است.", "Your audio file is ready.")}{" "}
        <a ref={downloadLink} href={downloadUrl} download="vajin-narration.wav">{t("دانلود فایل WAV", "Download WAV file")}</a>
      </p>}
    </div>
    {exportError && <p className="error" role="alert" dir="auto">{exportError}</p>}
    <ol className="narration-list">
      {paragraphs.map((paragraph, index) => {
        const clip = clips[index]
        const number = (index + 1).toLocaleString(language)
        const label = t(`پاراگراف ${number}`, `Paragraph ${number}`)
        const generating = active === paragraph.key
        const action = clip ? t("تولید دوباره", "Regenerate") : t("تولید صدا", "Generate")
        const buttonLabel = generating ? t("در حال تولید…", "Generating…") : action
        return <li className="narration-part" key={paragraph.key}>
          <div className="narration-row">
            <div className="narration-caption"><h3>{label}</h3><p dir="auto">{paragraph.text}</p></div>
            <Button variant="outline" aria-label={`${buttonLabel} · ${label}`} disabled={!canGenerate || busy || exporting} onClick={() => onGenerate(paragraph)}>
              {generating ? <span className="activity-spinner" aria-hidden="true" /> : clip ? <RepeatIcon size={16} /> : <MusicIcon size={16} />}
              {buttonLabel}
            </Button>
          </div>
          {clip && <audio key={clip.id} controls preload="none" aria-label={label} src={`/api/history/${clip.id}/audio`} />}
        </li>
      })}
    </ol>
  </>
}
