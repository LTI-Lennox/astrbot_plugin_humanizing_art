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
  settings: {
    creation_enabled: boolean; creation_group: boolean; creation_tools: boolean;
    creation_image_endpoint: string; creation_image_model: string; creation_sticker_model: string;
    creation_image_size: string; creation_image_quality: string; creation_video_model: string;
    creation_video_size: string; creation_video_ratio: string; creation_video_seconds: number;
    creation_timeout: number; appearance_enabled: boolean; appearance_group: boolean; appearance_tool: boolean; appearance_endpoint: string; appearance_model: string; schedule_enabled: boolean; schedule_timezone: string; schedule_region: string; schedule_provider: string; schedule_history: number; schedule_context: boolean; soul_enabled: boolean; soul_group_mode: string; soul_provider: string; soul_fallbacks: string[]; soul_private: boolean; soul_direct_reply: boolean; soul_allow_casual: boolean; soul_wake_words: string; soul_quiet_words: string; soul_origins: string; soul_ignore_senders: string; soul_cooldown: number; soul_followup: number; soul_mood_ttl: number; soul_reply_chars: number; soul_detail_chars: number; soul_detail_words: string; soul_memory_chars: number; soul_timeout: number; soul_guidance: string; soul_style: string; auto_register: boolean; nickname_check: boolean; nickname_contains: boolean; memory_enabled: boolean; memory_group: boolean; memory_limit: number; memory_provider: string; memory_rerank_provider: string; memory_llm_provider: string; memory_llm_fallbacks: string[] }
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
