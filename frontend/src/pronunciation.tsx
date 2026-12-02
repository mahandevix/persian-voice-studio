import { useEffect, useRef, useState, type FormEvent } from "react"
import { api } from "./api"
import { Button } from "./ui"

type Rule = { id: string; word: string; pronunciation: string }
type Translate = (fa: string, en: string) => string
const vowelMarks = /[\u064b-\u0652\u0670]/g

export function selectedPronunciationWord(editor: HTMLTextAreaElement) {
  const selected = editor.value.slice(editor.selectionStart, editor.selectionEnd).trim()
  const unmarked = selected.replace(vowelMarks, "")
  return unmarked.length <= 80 && selected.length <= 120 &&
    /\p{L}/u.test(unmarked) && /^[\p{L}\p{M}\p{N}_\u200c]+$/u.test(selected) ? selected : ""
}

export function PronunciationDialog({ selection, onClose, t }: {
  selection: string
  onClose: () => void
  t: Translate
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])

  return <dialog ref={dialog} className="pronunciation-dialog" aria-labelledby="pronunciation-title" onClose={onClose}>
    <div className="spread">
      <h2 id="pronunciation-title">{t("ثبت تلفظ", "Save pronunciation")}</h2>
      <Button variant="ghost" onClick={() => dialog.current?.close()}>{t("بستن", "Close")}</Button>
    </div>
    <PronunciationDictionary t={t} selection={selection} onSave={() => dialog.current?.close()} />
  </dialog>
}

export function PronunciationDictionary({ selection, onSave, t }: {
  selection?: string
  onSave?: () => void
  t: Translate
}) {
  const selectedWord = selection?.replace(vowelMarks, "") ?? ""
  const marked = Boolean(selection && selection !== selectedWord)
  const initialPronunciation = selection && /\p{Script=Arabic}/u.test(selection) ? selection : ""
  const pronunciationInput = useRef<HTMLInputElement>(null)
  const [rules, setRules] = useState<Rule[]>([])
  const [word, setWord] = useState(selectedWord)
  const [pronunciation, setPronunciation] = useState(initialPronunciation)
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState("")

  useEffect(() => {
    let current = true
    api<Rule[]>("pronunciations").then(saved => {
      if (!current) return
      setRules(saved)
      const existing = saved.find(rule => rule.word.toLowerCase() === selectedWord.toLowerCase())
      if (existing && !marked) {
        setPronunciation(value => value === initialPronunciation ? existing.pronunciation : value)
      }
    }).catch(problem => {
      if (current) setError(problem instanceof Error ? problem.message : String(problem))
    }).finally(() => {
      if (current) setBusy(false)
    })
    return () => { current = false }
  }, [selectedWord, initialPronunciation, marked])

  async function update(operation: () => Promise<void>) {
    setBusy(true)
    setError("")
    try {
      await operation()
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem))
    } finally {
      setBusy(false)
    }
  }

  function reset() {
    setEditing(false)
    setWord("")
    setPronunciation("")
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void update(async () => {
      const saved = await api<Rule>("pronunciations", "POST", { word: word.trim(), pronunciation: pronunciation.trim() })
      setRules(current => [saved, ...current.filter(rule => rule.id !== saved.id)])
      reset()
      onSave?.()
    })
  }

  return <div className="stack">
    <form className="stack" onSubmit={save}>
      <label>{t("واژه در متن", "Word in text")}
        <input dir="auto" required maxLength={80} readOnly={editing} value={word} onChange={event => setWord(event.target.value)} />
      </label>
      <label>{t("این‌طور بخوان", "Read as")}
        <input ref={pronunciationInput} autoFocus={Boolean(selection)} dir="auto" required maxLength={120} value={pronunciation}
          onChange={event => setPronunciation(event.target.value)} />
      </label>
      <div className="row">
        <Button type="submit" disabled={busy || !word.trim() || !pronunciation.trim()}>{t("ذخیرهٔ تلفظ", "Save pronunciation")}</Button>
        {editing && <Button variant="ghost" disabled={busy} onClick={reset}>{t("لغو ویرایش", "Cancel edit")}</Button>}
      </div>
    </form>
    {error && <p className="error" dir="auto" role="alert">{error}</p>}
    {selection === undefined && (rules.length > 0
      ? <ul className="pronunciation-rules" aria-label={t("تلفظ‌های ذخیره‌شده", "Saved pronunciations")}>
        {rules.map(rule => <li className="spread" key={rule.id}>
          <span><strong><bdi>{rule.word}</bdi></strong><br /><bdi>{rule.pronunciation}</bdi></span>
          <div className="row">
            <Button variant="ghost" disabled={busy} onClick={() => {
              setEditing(true)
              setWord(rule.word)
              setPronunciation(rule.pronunciation)
              pronunciationInput.current?.focus()
            }}>{t("ویرایش", "Edit")}</Button>
            <Button variant="ghost" disabled={busy} onClick={() => {
              void update(async () => {
                await api(`pronunciations/${encodeURIComponent(rule.id)}`, "DELETE")
                setRules(current => current.filter(item => item.id !== rule.id))
                if (editing && word === rule.word) reset()
              })
            }}>{t("حذف", "Remove")}</Button>
          </div>
        </li>)}
      </ul>
      : !busy && !error && <p>{t("هنوز تلفظی ذخیره نشده است.", "No pronunciations saved yet.")}</p>)}
  </div>
}
