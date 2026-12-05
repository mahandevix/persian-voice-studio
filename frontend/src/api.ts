export type Page = "setup" | "studio" | "voices" | "dictionary" | "history" | "settings"
export type Prefs = { language: "fa" | "en"; theme: "system" | "dark" | "light"; device: string }
export type Options = { exaggeration: number; temperature: number; cfg_weight: number; repetition_penalty: number; seed: number | null }
export type Voice = {
  id: string; name: string; description: string; duration: number; original_extension?: string
  fidelity?: { options: Options; interval: [number, number] | null; run: string; candidate: number }
}
export type CalibrationJob = {
  state: "idle" | "running" | "done" | "cancelled" | "error"
  mode?: "sweep" | "comparison"
  id?: string; voice_id?: string; phase?: string; completed?: number; total?: number; error?: string
}
export type Entry = { id: string; text: string; created: string; duration: number; elapsed: number; voice_id: string | null; voice: string | null; model: string; device: string; options: Options }
export type Status = {
  token: string; platform: string; python: string; data: string; version: string
  startup_page: "setup" | "studio" | null
  runtime_installation: {
    packages: string[]; python_supported: string; python_installer_version: string
    estimate: { download_mb: [number, number]; workspace_gb: number; python_installer_mb: number } | null
  }
  active_device: string | null; preferences: Prefs
  runtime: { state: string; devices: string[]; error?: string }
  model: {
    version: string; directory: string; ready: boolean; missing: string[]
    files: { name: string; url: string }[]
    download_bytes: number; required_bytes: number; free_bytes: number
    download_progress?: { saved: number; total: number }
    job: { state: string; error?: string; file?: string; phase?: string; speed?: number }
  }
  generation: { state: string; id?: string; checked?: boolean; item?: Entry; started?: number; device?: string; error?: string }
  calibration: CalibrationJob
}

let token = ""

export class ApiError extends Error {
  constructor(message: string, readonly detail: unknown, readonly status: number) {
    super(message)
  }
}

async function request(path: string, method: string, data?: FormData | object): Promise<Response> {
  const headers: Record<string, string> = {}
  if (method !== "GET") headers["x-studio-token"] = token
  if (data && !(data instanceof FormData)) headers["Content-Type"] = "application/json"
  const response = await fetch(`/api/${path}`, {
    method, headers, body: data instanceof FormData ? data : data ? JSON.stringify(data) : undefined,
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail = error?.detail
    throw new ApiError(typeof detail === "string" ? detail : (detail?.message ?? detail?.[0]?.msg ?? `HTTP ${response.status}`), detail, response.status)
  }
  return response
}

export async function api<T = unknown>(path: string, method = "GET", data?: FormData | object): Promise<T> {
  const response = await request(path, method, data)
  const value = await response.json()
  if (path === "status") token = value.token
  return value
}

export async function exportNarration(clips: string[]): Promise<Blob> {
  const response = await request("narration/export", "POST", { clips })
  return response.blob()
}
