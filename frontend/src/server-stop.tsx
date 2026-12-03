import { useRef, useState } from "react"
import { api } from "./api"
import { Button } from "./ui"

type Translate = (fa: string, en: string) => string
export type StopResult = { restart_command: string; terminal_failed: boolean }

export function StopServerButton({ terminal, onStop, t }: {
  terminal?: string
  onStop: (result: StopResult) => void
  t: Translate
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")

  async function stop(openTerminal: boolean) {
    setPending(true)
    setError("")
    try {
      const result = await api<StopResult>("stop", "POST", { open_terminal: openTerminal })
      dialog.current?.close()
      onStop(result)
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error))
    } finally {
      setPending(false)
    }
  }

  return <>
    <Button variant="outline" aria-haspopup="dialog" onClick={() => {
      setError("")
      dialog.current?.showModal()
    }}>{t("توقف سرور", "Stop server")}</Button>
    <dialog ref={dialog} className="form-dialog" aria-labelledby="stop-server-title"
      onCancel={event => { if (pending) event.preventDefault() }}>
      <h2 id="stop-server-title">{t("توقف سرور", "Stop server")}</h2>
      <p>{t("سرور محلی و موتور گفتار متوقف می‌شوند. بعد از توقف، دستور اجرای دوباره نمایش داده می‌شود.",
        "The local server and speech engine will stop. The restart command will appear after shutdown.")}</p>
      {error && <p className="error" role="alert" dir="auto">{error}</p>}
      <div className="row">
        <Button variant="ghost" autoFocus disabled={pending} onClick={() => dialog.current?.close()}>{t("انصراف", "Cancel")}</Button>
        <Button variant={terminal ? "outline" : "default"} disabled={pending} onClick={() => void stop(false)}>
          {t("توقف سرور", "Stop server")}
        </Button>
        {terminal && <Button disabled={pending} onClick={() => void stop(true)}>
          {t(`توقف و باز کردن ${terminal}`, `Stop and open ${terminal}`)}
        </Button>}
      </div>
    </dialog>
  </>
}

export function RestartInstructions({ result, terminal, t }: {
  result: StopResult
  terminal: string
  t: Translate
}) {
  const field = useRef<HTMLTextAreaElement>(null)
  const [copyState, setCopyState] = useState<"copied" | "selected">()

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(result.restart_command)
      setCopyState("copied")
    } catch {
      field.current?.focus()
      field.current?.select()
      setCopyState("selected")
    }
  }

  return <>
    {result.terminal_failed && <p role="status">{t(`باز کردن ${terminal} ممکن نشد. آن را از منوی سیستم باز کنید.`,
      `Could not open ${terminal}. Open it from your system menu.`)}</p>}
    <label>
      {t(`برای اجرای دوبارهٔ واجین، این دستور را در ${terminal} وارد کنید و Enter بزنید.`,
        `To restart Vajin, paste this command into ${terminal} and press Enter.`)}
      <textarea className="restart-command" ref={field} dir="ltr" readOnly rows={3} value={result.restart_command} />
    </label>
    <div className="row">
      <Button variant="outline" onClick={() => void copyCommand()}>{t("کپی دستور", "Copy command")}</Button>
      <p role="status">{copyState === "copied" ? t("دستور کپی شد.", "Command copied.")
        : copyState === "selected" ? t("دستور انتخاب شد. آن را کپی کنید.", "Command selected. Copy it to continue.") : ""}</p>
    </div>
  </>
}
