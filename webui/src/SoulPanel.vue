<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { call, message, type Records } from './api'

type State = {
  person_id: string; name: string; origin: string; persona: string
  mood: string; intent: string; style: string; decision: string; updated: number
}
const props = defineProps<{settings: Records['settings']; busy: boolean; error: string}>()
defineEmits<{change: [key: keyof Records['settings'], value: string | boolean]}>()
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
      <p>按身份、人格和会话保存 Bot 的情绪与回应方式。半小时后情绪回到平静。</p>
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
      <p v-if="error" class="error" role="alert">{{error}}</p>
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
@media(max-width:800px){.soul{grid-template-columns:minmax(0,1fr)}}
</style>
