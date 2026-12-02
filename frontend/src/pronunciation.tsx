import { useEffect, useRef, useState, type FormEvent } from "react"
import { api, ApiError } from "./api"
import { Button } from "./ui"

type Rule = { id: string; word: string; pronunciation: string }
type Translate = (fa: string, en: string) => string
const vowelMarks = /[\u064b-\u0652\u0670]/g

function pronunciationError(problem: unknown, t: Translate) {
  if (problem instanceof ApiError && problem.status === 404) {
    return t("سرور در حال اجرا از واژه‌نامه پشتیبانی نمی‌کند. واجین را با نسخهٔ به‌روز دوباره اجرا کنید.",
      "The running server does not support the dictionary. Restart Vajin with the updated version.")
  }
  return problem instanceof Error ? problem.message : String(problem)
}

export function selectedPronunciationWord(editor: HTMLTextAreaElement) {
  const selected = editor.value.slice(editor.selectionStart, editor.selectionEnd).trim()
  const unmarked = selected.replace(vowelMarks, "")
  return unmarked.length <= 80 && selected.length <= 120 &&
    /\p{L}/u.test(unmarked) && /^[\p{L}\p{M}\p{N}_\u200c]+$/u.test(selected) ? selected : ""
}

export function PronunciationDialog({ selection, entry, onClose, onSave, t }: {
  selection?: string
  entry?: Rule
  onClose: () => void
  onSave?: (rule: Rule) => void
  t: Translate
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const wordInput = useRef<HTMLInputElement>(null)
  const pronunciationInput = useRef<HTMLInputElement>(null)
  const selectedWord = selection?.replace(vowelMarks, "") ?? ""
  const marked = Boolean(selection && selection !== selectedWord)
  const enteredPronunciation = selection && /\p{Script=Arabic}/u.test(selection) ? selection : ""
  const [word, setWord] = useState(entry?.word ?? selectedWord)
  const [pronunciation, setPronunciation] = useState(entry?.pronunciation ?? enteredPronunciation)
  const [busy, setBusy] = useState(Boolean(selection && !marked))
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    dialog.current?.showModal()
    if (selection || entry) pronunciationInput.current?.focus()
    else wordInput.current?.focus()
  }, [selection, entry])

  useEffect(() => {
    if (!selection || marked) return
    let current = true
    api<Rule[]>("pronunciations").then(saved => {
      if (!current) return
      const existing = saved.find(rule => rule.word.toLowerCase() === selectedWord.toLowerCase())
      if (existing) setPronunciation(value => value === enteredPronunciation ? existing.pronunciation : value)
    }).catch(problem => {
      if (current) setError(problem)
    }).finally(() => {
      if (current) setBusy(false)
    })
    return () => { current = false }
  }, [selection, selectedWord, enteredPronunciation, marked])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const saved = await api<Rule>("pronunciations", "POST", { word: word.trim(), pronunciation: pronunciation.trim() })
      onSave?.(saved)
      dialog.current?.close()
    } catch (problem) {
      setError(problem)
    } finally {
      setBusy(false)
    }
  }

  return <dialog ref={dialog} className="pronunciation-dialog" aria-labelledby="pronunciation-title" onClose={onClose}>
    <div className="spread">
      <h2 id="pronunciation-title">{entry ? t("ویرایش تلفظ", "Edit pronunciation") : t("ثبت تلفظ", "Save pronunciation")}</h2>
      <Button variant="ghost" onClick={() => dialog.current?.close()}>{t("بستن", "Close")}</Button>
    </div>
    <form className="stack" onSubmit={save}>
      <label>{t("واژه در متن", "Word in text")}
        <input ref={wordInput} dir="auto" required maxLength={80} readOnly={Boolean(entry)} value={word}
          onChange={event => setWord(event.target.value)} />
      </label>
      <label>{t("این‌طور بخوان", "Read as")}
        <input ref={pronunciationInput} dir="auto" required maxLength={120} value={pronunciation}
          onChange={event => setPronunciation(event.target.value)} />
      </label>
      <div className="row">
        <Button type="submit" disabled={busy || !word.trim() || !pronunciation.trim()}>{t("ذخیرهٔ تلفظ", "Save pronunciation")}</Button>
      </div>
    </form>
    {error != null && <p className="error" dir="auto" role="alert">{pronunciationError(error, t)}</p>}
  </dialog>
}

export function PronunciationPage({ t }: { t: Translate }) {
  const [rules, setRules] = useState<Rule[]>([])
  const [draft, setDraft] = useState<Rule | null>()
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    let current = true
    api<Rule[]>("pronunciations").then(saved => {
      if (current) setRules(saved)
    }).catch(problem => {
      if (current) setError(problem)
    }).finally(() => {
      if (current) setBusy(false)
    })
    return () => { current = false }
  }, [])

  async function remove(rule: Rule) {
    setBusy(true)
    setError(null)
    try {
      await api(`pronunciations/${encodeURIComponent(rule.id)}`, "DELETE")
      setRules(current => current.filter(item => item.id !== rule.id))
    } catch (problem) {
      setError(problem)
    } finally {
      setBusy(false)
    }
  }

  return <>
    <header className="page-header dictionary-header">
      <div>
        <h1>{t("واژه‌نامه", "Dictionary")}</h1>
        <p>{t("تلفظ واژه‌ها را با اعراب فارسی یا نوشتار آوایی لاتین ذخیره کنید.", "Save vowel-marked Persian or phonetic Latin spellings.")}</p>
      </div>
      <Button aria-haspopup="dialog" disabled={busy} onClick={() => setDraft(null)}>{t("ثبت واژهٔ جدید", "Add a new word")}</Button>
    </header>
    <section className="panel" aria-labelledby="saved-pronunciations">
      <h2 id="saved-pronunciations">{t("واژه‌های ذخیره‌شده", "Saved words")}</h2>
      {error != null && <p className="error" dir="auto" role="alert">{pronunciationError(error, t)}</p>}
      {rules.length > 0
        ? <ul className="pronunciation-rules" aria-labelledby="saved-pronunciations">
          {rules.map(rule => <li className="spread" key={rule.id}>
            <span><strong><bdi>{rule.word}</bdi></strong><br /><bdi>{rule.pronunciation}</bdi></span>
            <div className="row">
              <Button variant="ghost" disabled={busy} onClick={() => setDraft(rule)}>{t("ویرایش", "Edit")}</Button>
              <Button variant="ghost" disabled={busy} onClick={() => void remove(rule)}>{t("حذف", "Remove")}</Button>
            </div>
          </li>)}
        </ul>
        : busy
          ? <p role="status">{t("در حال دریافت واژه‌ها…", "Loading words…")}</p>
          : error == null && <p>{t("هنوز واژه‌ای ذخیره نشده است.", "No words saved yet.")}</p>}
    </section>
    {draft !== undefined && <PronunciationDialog entry={draft ?? undefined} t={t}
      onClose={() => setDraft(undefined)} onSave={saved => {
        setError(null)
        setRules(current => [saved, ...current.filter(rule => rule.id !== saved.id)])
      }} />}
  </>
}
