export type Binding = { platform: string; uid: string; umo: string }
export type Person = {
  person_id: string
  name: string
  automatic: boolean
  revision?: number
  aliases: string[]
  bindings: Binding[]
}
export type Records = {
  profiles: Person[]
  count: number
  total: number
  manual: number
  bindings: number
  page: number
  size: number
  settings: { soul_enabled: boolean; soul_group_mode: string; soul_provider: string; auto_register: boolean; nickname_check: boolean; nickname_contains: boolean; memory_enabled: boolean; memory_group: boolean; memory_limit: number; memory_provider: string; memory_rerank_provider: string; memory_llm_provider: string; memory_llm_fallbacks: string[] }
}
export type Match = { person_id: string | null; match: string; warning: string; uid?: string }
type Context = { isDark?: boolean }
interface Bridge {
  ready(): Promise<Context>
  onContext(handler: (c: Context) => void): () => void
  apiPost<T>(endpoint: string, payload: unknown): Promise<T>
}
export const bridge = (window as Window & { AstrBotPluginView?: Bridge }).AstrBotPluginView
export function call<T>(action: string, data: object = {}) {
  if (!bridge) throw new Error('请从 AstrBot 的扩展功能打开「活人术」')
  return bridge.apiPost<T>('identity', { action, ...data })
}
export function sources(b: Binding) {
  return b.umo ? b.umo + (b.uid ? ' · UID ' + b.uid : '') : b.platform + ' · ' + b.uid
}
export const modes: Record<string, string> = {
  auto: '自动档案',
  account: '平台账号',
  origin: '私聊 UMO',
  combined: 'UMO + UID',
  conflict: '绑定冲突，已暂停归类',
  unknown: '未匹配已有档案',
}
export const message = (e: unknown) => (e instanceof Error ? e.message : String(e))
