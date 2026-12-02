import { useRef, useState, type FormEvent, type RefObject } from "react"
import { api } from "./api"
import { Button } from "./ui"

type Rule = { id: string; word: string; pronunciation: string }
type Translate = (fa: string, en: string) => string
const vowelMarks = /[\u064b-\u0652\u0670]/g

export function PronunciationDictionary({ editor, t }: {
  editor: RefObject<HTMLTextAreaElement | null>
  t: Translate
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const wordInput = useRef<HTMLInputElement>(null)
  const pronunciationInput = useRef<HTMLInputElement>(null)
  const [rules, setRules] = useState<Rule[]>([])
  const [word, setWord] = useState("")
  const [pronunciation, setPronunciation] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const title = t("واژه‌نامهٔ تلفظ", "Pronunciation dictionary")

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

  function open() {
    const textarea = editor.current
    const selected = textarea?.value.slice(textarea.selectionStart, textarea.selectionEnd).trim() ?? ""
    const spelling = selected.replace(vowelMarks, "")
    const selectedWord = spelling.length <= 80 && selected.length <= 120 && !/\s/.test(selected) ? spelling : ""
    const marked = Boolean(selectedWord) && selectedWord !== selected
    const initialPronunciation = selectedWord && /\p{Script=Arabic}/u.test(selected) ? selected : ""
    setRules([])
    setWord(selectedWord)
    setPronunciation(initialPronunciation)
    dialog.current?.showModal()
    if (selectedWord) pronunciationInput.current?.focus()
    else wordInput.current?.focus()
    void update(async () => {
      const saved = await api<Rule[]>("pronunciations")
      setRules(saved)
      const existing = saved.find(rule => rule.word.toLowerCase() === selectedWord.toLowerCase())
      if (existing && !marked) {
        setPronunciation(current => current === initialPronunciation ? existing.pronunciation : current)
      }
    })
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void update(async () => {
      const saved = await api<Rule>("pronunciations", "POST", { word: word.trim(), pronunciation: pronunciation.trim() })
      setRules(current => [saved, ...current.filter(rule => rule.id !== saved.id)])
      setWord("")
      setPronunciation("")
    })
  }

  return <>
    <Button variant="outline" aria-haspopup="dialog" disabled={busy} onClick={open}>{title}</Button>
    <dialog ref={dialog} className="pronunciation-dialog" aria-labelledby="pronunciation-title">
      <div className="spread">
        <h2 id="pronunciation-title">{title}</h2>
        <Button variant="ghost" onClick={() => dialog.current?.close()}>{t("بستن", "Close")}</Button>
      </div>
      <p>{t("واژه را از متن انتخاب کنید یا اینجا بنویسید. برای تلفظ می‌توانید املای فارسیِ اعراب‌دار یا نوشتار آواییِ لاتین ذخیره کنید.",
        "Select a word in the editor or enter it here. Save a vowel-marked Persian spelling or a Latin phonetic spelling.")}</p>
      <form className="stack" onSubmit={save}>
        <label>{t("واژه در متن", "Word in text")}
          <input ref={wordInput} dir="auto" required maxLength={80} value={word} onChange={event => setWord(event.target.value)} />
        </label>
        <label>{t("این‌طور بخوان", "Read as")}
          <input ref={pronunciationInput} dir="auto" required maxLength={120} value={pronunciation}
            onChange={event => setPronunciation(event.target.value)} />
        </label>
        <Button type="submit" disabled={busy || !word.trim() || !pronunciation.trim()}>{t("ذخیرهٔ تلفظ", "Save pronunciation")}</Button>
      </form>
      {error && <p className="error" dir="auto" role="alert">{error}</p>}
      {rules.length > 0 && <ul className="pronunciation-rules" aria-label={t("تلفظ‌های ذخیره‌شده", "Saved pronunciations")}>
        {rules.map(rule => <li className="spread" key={rule.id}>
          <span><strong><bdi>{rule.word}</bdi></strong><br /><bdi>{rule.pronunciation}</bdi></span>
          <div className="row">
            <Button variant="ghost" disabled={busy} onClick={() => {
              setWord(rule.word)
              setPronunciation(rule.pronunciation)
              pronunciationInput.current?.focus()
            }}>{t("ویرایش", "Edit")}</Button>
            <Button variant="ghost" disabled={busy} onClick={() => {
              void update(async () => {
                await api(`pronunciations/${encodeURIComponent(rule.id)}`, "DELETE")
                setRules(current => current.filter(item => item.id !== rule.id))
              })
            }}>{t("حذف", "Remove")}</Button>
          </div>
        </li>)}
      </ul>}
    </dialog>
  </>
}
