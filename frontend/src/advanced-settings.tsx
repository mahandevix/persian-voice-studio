import { useEffect, useRef, useState } from "react"
import type { Options } from "./api"
import { DownIcon, HelpIcon } from "./solar-icons"
import { Button } from "./ui"

const settings = [
  {
    key: "exaggeration", min: .25, max: .70, title: ["شدت بیان", "Exaggeration"],
    help: [
      "فراز و فرود و تأکیدهای صدا را تنظیم می‌کند. مقدار کمتر معمولاً خوانش آرام‌تر و یکنواخت‌تری می‌دهد. مقدار بیشتر می‌تواند تأکیدها و حالت احساسی را پررنگ‌تر کند. برای نریشن رسمی مقدار پایین‌تر و برای دیالوگ نمایشی مقدار بالاتر را امتحان کن.",
      "Controls how expressive the delivery is. Lower values tend to sound calmer and more even. Higher values can add stronger emphasis and emotion. Try a lower value for formal narration or a higher one for expressive dialogue.",
    ],
  },
  {
    key: "temperature", min: .10, max: 1, title: ["تنوع بیان", "Temperature"],
    help: [
      "تعیین می‌کند مدل هنگام انتخاب صداهای بعدی چقدر به گزینه‌های محتمل‌تر نزدیک بماند. مقدار کمتر خوانش را قابل‌پیش‌بینی‌تر می‌کند. مقدار بیشتر می‌تواند خوانش‌های متنوع‌تری بدهد، ولی احتمال مکث یا تلفظ غیرمنتظره هم بالاتر می‌رود.",
      "Controls how freely the model samples possible next sounds. Lower values favor more predictable readings. Higher values can produce more variation and make unexpected pauses or pronunciations more likely.",
    ],
  },
  {
    key: "cfg_weight", min: 0, max: 1, title: ["وزن هدایت", "Guidance weight"],
    help: [
      "شدت اثر هدایت مدل با متن و شرایط صدا را تنظیم می‌کند. صفر یعنی این هدایتِ اضافه خاموش است. مقدار بالاتر اثر آن را بیشتر می‌کند و ممکن است سرعت و ریتم خواندن هم تغییر کند. اگر خروجی عجولانه به گوش می‌رسد، کمی مقدار را کم کن و همان متن را دوباره گوش بده.",
      "Controls how strongly the text and voice conditioning guide generation. Zero turns off the extra guidance. Higher values strengthen it and may also change pacing. If the reading feels rushed, lower it a little and compare the same text.",
    ],
  },
  {
    key: "repetition_penalty", min: 1, max: 3, title: ["جریمهٔ تکرار", "Repetition penalty"],
    help: [
      "احتمال تکرار الگوهای صوتیِ تولیدشده را کم می‌کند. روی ۱ جریمه‌ای اعمال نمی‌شود. اگر مدل روی یک هجا یا کلمه گیر می‌کند، مقدار را کمی بالا ببر. اگر تکرارهای عمدی متن بد ادا می‌شوند، مقدار پایین‌تر را امتحان کن.",
      "Makes already generated sound patterns less likely to repeat. A value of 1 applies no penalty. Raise it a little if the model loops over a syllable or word. Try a lower value if intentional repetitions sound wrong.",
    ],
  },
  {
    key: "seed", min: 0, max: 4294967295, title: ["عدد تولید (Seed)", "Seed"],
    help: [
      "نقطهٔ شروع انتخاب‌های تصادفی مدل است. اگر خالی باشد، اجراهای بعدی می‌توانند خوانش متفاوتی بدهند. برای مقایسه، یک عدد ثابت مثل ۴۲ بگذار و متن، صدا و دستگاه پردازش را ثابت نگه دار. عوض کردن عدد معمولاً خوانش تازه‌ای می‌دهد، حتی اگر بقیهٔ تنظیمات ثابت باشند.",
      "Sets the starting point for the model’s random choices. Leave it empty to allow readings to vary. For comparisons, use a fixed number such as 42 and keep the text, voice, and processing device the same. A different number can give another reading with the same settings.",
    ],
  },
] as const

export function AdvancedSettings({ options, onChange, onReset, t }: {
  options: Options
  onChange: (options: Options) => void
  onReset: () => void
  t: (fa: string, en: string) => string
}) {
  const [step, setStep] = useState<number>()
  const guideButton = useRef<HTMLButtonElement>(null)
  const guide = useRef<HTMLElement>(null)

  useEffect(() => {
    guide.current?.focus({ preventScroll: true })
    guide.current?.parentElement?.scrollIntoView({ block: "nearest" })
  }, [step])

  function closeGuide() {
    setStep(undefined)
    guideButton.current?.focus()
  }

  return <details className="advanced"
    onToggle={event => { if (!event.currentTarget.open) setStep(undefined) }}
    onKeyDown={event => {
      if (event.key === "Escape" && step !== undefined) {
        event.preventDefault()
        closeGuide()
      }
    }}>
    <summary className="advanced-summary">
      <span>{t("تنظیمات پیشرفته", "Advanced settings")}</span>
      <DownIcon className="advanced-chevron" size={18} />
    </summary>
    <div className="advanced-content">
      {settings.map(({ key, min, max, title, help }, index) => {
        const active = step === index
        const name = t(title[0], title[1])
        return <div className="advanced-control" data-guided={active || undefined} key={key}>
          <label>
            <span className="spread"><span>{name}</span>{key !== "seed" && <output dir="ltr" aria-hidden="true">{options[key].toFixed(2)}</output>}</span>
            {key === "seed"
              ? <input type="number" min={min} max={max} dir="ltr" value={options.seed ?? ""} aria-describedby={active ? "advanced-guide-copy" : undefined}
                onChange={event => onChange({ ...options, seed: event.target.value === "" ? null : Number(event.target.value) })} />
              : <input type="range" min={min} max={max} step=".01" value={options[key]} aria-describedby={active ? "advanced-guide-copy" : undefined}
                onChange={event => onChange({ ...options, [key]: Number(event.target.value) })} />}
          </label>
          {active && <section ref={guide} className="advanced-guide" tabIndex={-1} aria-labelledby="advanced-guide-title">
            <div className="spread">
              <h3 id="advanced-guide-title">{name}</h3>
              <span>{t(`${(index + 1).toLocaleString("fa")} از ${settings.length.toLocaleString("fa")}`, `${index + 1} of ${settings.length}`)}</span>
            </div>
            <p id="advanced-guide-copy">{t(help[0], help[1])}</p>
            <div className="row">
              <Button variant="ghost" onClick={closeGuide}>{t("بستن راهنما", "Close guide")}</Button>
              <Button variant="outline" disabled={index === 0} onClick={() => setStep(index - 1)}>{t("قبلی", "Back")}</Button>
              {index === settings.length - 1
                ? <Button onClick={closeGuide}>{t("پایان", "Done")}</Button>
                : <Button onClick={() => setStep(index + 1)}>{t("بعدی", "Next")}</Button>}
            </div>
          </section>}
        </div>
      })}
      <div className="row advanced-footer">
        <Button variant="outline" onClick={onReset}>{t("بازنشانی", "Reset")}</Button>
        <Button ref={guideButton} variant="ghost" className="advanced-guide-action" aria-expanded={step !== undefined}
          onClick={() => step === undefined ? setStep(0) : closeGuide()}>
          <HelpIcon size={16} />{t("راهنمای تنظیمات", "Settings guide")}
        </Button>
      </div>
    </div>
  </details>
}
