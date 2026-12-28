<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { call, message, type Records } from './api'

type State = {
  person_id: string; name: string; origin: string; persona: string
  mood: string; intent: string; style: string; decision: string; updated: number
}
const props = defineProps<{settings: Records['settings']; busy: boolean; error: string}>()
const emit = defineEmits<{change: [key: keyof Records['settings'], value: string | boolean | number | string[]]}>()
const groups = [
  {title:'点名与生效范围', switches: [
    ['soul_private','私聊启用'], ['soul_direct_reply','明确唤醒优先回复'], ['soul_allow_casual','允许未提问时接话'],
  ], fields: [
    ['soul_wake_words','补充唤醒词','每行一项，匹配发言开头'],
    ['soul_quiet_words','本轮静默词','每行一项，优先于明确唤醒'],
    ['soul_origins','生效会话白名单','每行一个完整 UMO，留空对所有会话生效'],
    ['soul_ignore_senders','忽略群聊发言人','每行一个平台实例:UID，匹配时停止本轮请求'],
  ], numbers: []},
  {title:'回复节奏与情绪', switches:[], fields:[], numbers: [
    ['soul_cooldown','智能接话冷却（秒）',0,3600],
    ['soul_followup','陪聊窗口（秒）',0,86400],
    ['soul_mood_ttl','情绪保留（秒）',0,86400],
  ]},
  {title:'秘书与上下文', switches:[], fields: [
    ['soul_guidance','秘书补充规则','供决策模型参考'],
  ], numbers:[
    ['soul_timeout','单模型超时（秒）',1,60],
    ['soul_memory_chars','可见记忆长度（字符）',0,6000],
  ]},
  {title:'回复长度与风格', switches:[], fields: [
    ['soul_detail_words','详细回复关键词','每行一项'],
    ['soul_style','回复风格补充','附加至宿主当前人格的本轮提示'],
  ], numbers: [
    ['soul_reply_chars','日常回复建议字数',0,4000],
    ['soul_detail_chars','详细回复建议字数',0,8000],
  ]},
] as const
type DraftKey = (typeof groups)[number]['fields'][number][0] | (typeof groups)[number]['numbers'][number][0]
const drafts = ref<Partial<Record<DraftKey, string>>>({})
function saveField(key: DraftKey, numeric = false) {
  const value = drafts.value[key]
  if (value !== undefined) {
    emit('change', key, numeric ? Number(value) : value)
    delete drafts.value[key]
  }
}
const modes = [
  {value: 'host', label: '跟随宿主'},
  {value: 'smart', label: '智能判断'},
  {value: 'direct', label: '仅 @ 或唤醒词'},
  {value: 'silent', label: '群聊静默'},
]
const models = ref<{id: string; model: string}[]>([])
const options = computed(() => {
  const rows = models.value.map(m => ({value: m.id, label: [m.model,m.id].filter(Boolean).join(' · ')}))
  const id = props.settings.soul_provider
  if (id && !rows.some(m => m.value === id)) rows.push({value:id, label:id + ' · 当前不可用'})
  return [{value:'', label:'本地规则'}, ...rows]
})
const fallbackOptions = computed(() => {
  const rows = options.value.filter(option => option.value && option.value !== props.settings.soul_provider)
  for (const id of props.settings.soul_fallbacks) {
    if (!rows.some(row => row.value === id)) rows.push({value:id, label:id + ' · 当前不可用'})
  }
  return rows
})
const states = ref<{items: State[]; total: number; page: number}>()
const errorText = ref('')
const loading = ref(false)
async function refresh(page = 1) {
  loading.value = true
  errorText.value = ''
  try {
    states.value = await call('soul_states', {page})
    models.value = (await call<{llm: typeof models.value}>('memory_models')).llm
  } catch (e) {
    errorText.value = message(e)
  } finally {
    loading.value = false
  }
}
onMounted(() => refresh())
watch(() => props.settings, () => refresh())
</script>

<template>
  <div class="soul">
    <section class="panel">
      <h2>回复设置</h2>
      <div class="setting">启用魂模块
        <n-switch aria-label="启用魂模块" :value="settings.soul_enabled" :disabled="busy"
          @update:value="v => $emit('change', 'soul_enabled', v)" />
      </div>
      <p>按身份、人格和会话保存 Bot 的情绪与回应方式。情绪保留时间可在下方调整。</p>
      <label>群聊回复策略
        <n-select aria-label="群聊回复策略" :options="modes" :value="settings.soul_group_mode"
          :disabled="busy" @update:value="v => $emit('change','soul_group_mode',v)" />
      </label>
      <p>智能判断会考虑明确唤醒、当前发言和可见记忆。群聊静默会停止群内模型回复。</p>
      <label>决策模型
        <n-select aria-label="决策模型" :options="options" :value="settings.soul_provider"
          :disabled="busy || loading" filterable @update:value="v => $emit('change','soul_provider',v)" />
      </label>
      <p>选择 LLM 后会发送人格 ID、当前发言、上一轮状态和召回资料。调用失败时使用本地规则。</p>
      <label>备用秘书模型
        <n-select :options="fallbackOptions" :value="settings.soul_fallbacks"
          :disabled="busy || loading || !settings.soul_provider"
          aria-label="备用秘书模型" multiple filterable
          @update:value="v => $emit('change','soul_fallbacks',v)" />
      </label>
      <p>主模型未返回可用结果时按选择顺序尝试，最多三个。</p>
      <p v-if="error" class="error" role="alert">{{error}}</p>
      <details v-for="group in groups" :key="group.title" class="soul-group" open>
        <summary>{{ group.title }}</summary>
        <div v-for="[key,label] in group.switches" :key="key" class="setting">
          {{ label }}<n-switch :aria-label="label" :value="settings[key]" :disabled="busy"
            @update:value="v => $emit('change',key,v)" />
        </div>
        <p v-if="group.numbers.some(field => field[2] === 0)">填 0 可关闭对应限制、延续或记忆输入。</p>
        <form v-for="[key,label,min,max] in group.numbers" :key="key" @submit.prevent="saveField(key,true)">
          <label>{{label}}
            <input type="number" :min="min" :max="max" step="1" required
              :value="drafts[key] ?? settings[key]"
              @input="drafts[key] = ($event.target as HTMLInputElement).value" />
          </label>
          <button :disabled="busy || drafts[key] === undefined">保存</button>
        </form>
        <form v-for="[key,label,hint] in group.fields" :key="key" @submit.prevent="saveField(key)">
          <label>{{label}}
            <textarea rows="2" maxlength="2000" :placeholder="hint" :value="drafts[key] ?? settings[key]"
              @input="drafts[key] = ($event.target as HTMLTextAreaElement).value" />
          </label>
          <button :disabled="busy || drafts[key] === undefined">保存</button>
        </form>
      </details>
    </section>
    <section class="panel">
      <div class="row"><h2>最近状态</h2><button :disabled="loading" @click="refresh()">刷新状态与模型</button></div>
      <p v-if="errorText" class="error" role="alert">{{errorText}}</p>
      <p v-if="states && !states.total">暂无状态。启用后，在已识别的会话中触发一次模型请求。</p>
      <div v-for="s in states?.items" :key="JSON.stringify([s.person_id,s.persona,s.origin])" class="state">
        <div class="row"><b>{{s.name}} · {{s.persona}}</b><strong>{{s.decision}}</strong></div>
        <p>{{s.person_id}} · {{s.origin}}</p>
        <div>{{s.mood}} · {{s.intent}}　{{s.style}}</div>
        <p>{{new Date(s.updated * 1000).toLocaleString()}}</p>
      </div>
      <div class="row" v-if="states && states.total > 20">
        <button :disabled="loading || states.page === 1" @click="refresh(states.page-1)">上一页</button>
        {{states.page}} / {{Math.ceil(states.total/20)}}
        <button :disabled="loading || states.page*20 >= states.total" @click="refresh(states.page+1)">下一页</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.soul {display:grid; grid-template-columns:minmax(0,2fr) minmax(0,3fr); gap:18px; align-items:start}
.panel {padding:20px; min-width:0}
.row {display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap}
.state {border-top:1px solid var(--border); margin-top:15px; padding-top:14px}
strong {color:var(--primary); background:var(--tint); border-radius:8px; padding:2px 10px}
label {display:grid; gap:6px; margin-top:18px}
p {font-size:13px; color:var(--sub); margin:8px 0}
.soul-group {border-top:1px solid var(--border); margin-top:16px; padding-top:12px}
summary {font-weight:600; cursor:pointer}
form {display:flex; align-items:end; gap:8px}
form label {flex:1; min-width:0}
input,textarea {box-sizing:border-box; width:100%; padding:7px; border:1px solid var(--border); border-radius:7px; background:var(--panel); color:inherit; font:inherit}
@media(max-width:800px){.soul{grid-template-columns:minmax(0,1fr)}}
</style>
