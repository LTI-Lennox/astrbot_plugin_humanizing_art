<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Slot = {start: string; activity: string; outfit: string}
type Schedule = {
  person_id: string; name: string; persona: string; origin: string; timezone: string; day: string
  plan: {outfit: string; source: string; holiday: string; slots: Slot[]}
}
const props = defineProps<{settings: Settings; busy: boolean; error: string}>()
const emit = defineEmits<{change: [key: keyof Settings, value: string | boolean | number]}>()
const timezone = ref('')
const history = ref(3)
watch(() => props.settings, value => {
  timezone.value = value.schedule_timezone
  history.value = value.schedule_history
}, {immediate:true})
const regions = [
  ['', '不使用节日'], ['CN','中国大陆'], ['HK','中国香港'], ['TW','中国台湾'],
  ['JP','日本'], ['SG','新加坡'], ['US','美国'], ['GB','英国'],
].map(([value,label]) => ({value,label}))
const models = ref<{id:string;model:string}[]>([])
const providerOptions = computed(() => {
  const rows = models.value.map(({id,model}) => ({value:id,label:model && model !== id ? model+' · '+id:id}))
  const id = props.settings.schedule_provider
  if (id && !rows.some(row => row.value === id)) rows.push({value:id,label:id+' · 当前不可用'})
  return [{value:'',label:'本地规则'}, ...rows]
})
const schedules = ref<{items:Schedule[];page:number;total:number}>()
const query = ref('')
const loading = ref(false)
const apiError = ref('')
async function refresh(page = 1) {
  loading.value = true
  apiError.value = ''
  try {
    schedules.value = await call('schedule_list',{page,query:query.value})
  } catch (e) {
    apiError.value = message(e)
  } finally {
    loading.value = false
  }
}
onMounted(async () => {
  try {
    models.value = (await call<{llm:typeof models.value}>('memory_models')).llm
  } catch (e) {
    apiError.value = message(e)
    return
  }
  await refresh()
})
</script>

<template>
  <div class="schedule">
    <section class="panel">
      <h2>生成设置</h2>
      <div class="setting">启用日程
        <n-switch aria-label="启用日程" :value="settings.schedule_enabled" :disabled="busy"
          @update:value="value=>emit('change','schedule_enabled',value)" />
      </div>
      <div class="setting">参考当前会话
        <n-switch aria-label="参考当前会话" :value="settings.schedule_context" :disabled="busy"
          @update:value="value=>emit('change','schedule_context',value)" />
      </div>
      <p>配置模型并开启会话参考后，模型可收到当前发言和该范围内可见的近期资料。</p>
      <label>生成模型
        <n-select aria-label="日程生成模型" filterable :options="providerOptions" :value="settings.schedule_provider"
          :disabled="busy" @update:value="value=>emit('change','schedule_provider',value)" />
      </label>
      <label>节日地区
        <n-select aria-label="节日地区" :options="regions" :value="settings.schedule_region"
          :disabled="busy" @update:value="value=>emit('change','schedule_region',value)" />
      </label>
      <form @submit.prevent="emit('change','schedule_timezone',timezone.trim())">
        <label>时区<input v-model="timezone" required placeholder="Asia/Shanghai"></label>
        <button :disabled="busy || timezone===settings.schedule_timezone">保存时区</button>
      </form>
      <form @submit.prevent="emit('change','schedule_history',history)">
        <label>历史参考天数（0–7）<input v-model.number="history" required type="number" min="0" max="7"></label>
        <button :disabled="busy || history===settings.schedule_history">保存天数</button>
      </form>
      <p v-if="error" class="error" role="alert">{{error}}</p>
    </section>
    <section class="panel">
      <h2>日程记录</h2>
      <form @submit.prevent="refresh()">
        <label>筛选日程<input v-model.trim="query" maxlength="256" placeholder="姓名、人格、会话或日期"></label>
        <button :disabled="loading">搜索或刷新</button>
      </form>
      <p v-if="apiError" class="error" role="alert">{{apiError}}</p>
      <p v-if="schedules && !schedules.total">暂无日程。启用后，进入一次有明确身份和人格的模型对话。</p>
      <details v-for="row in schedules?.items" :key="JSON.stringify([row.person_id,row.persona,row.origin,row.timezone,row.day])" class="plan">
        <summary>{{row.day}} · {{row.persona}} · {{row.name}} <small>{{row.plan.source}}</small></summary>
        <p>{{row.origin}} · {{row.timezone}} <span v-if="row.plan.holiday">· {{row.plan.holiday}}</span></p>
        <p>今日穿搭 · {{row.plan.outfit}}</p>
        <ol>
          <li v-for="slot in row.plan.slots" :key="slot.start">
            <b>{{slot.start}}</b> {{slot.activity}}<p>{{slot.outfit}}</p>
          </li>
        </ol>
      </details>
      <div v-if="schedules && schedules.total>10" class="paging">
        <button :disabled="loading || schedules.page===1" @click="refresh(schedules.page-1)">上一页</button>
        {{schedules.page}} / {{Math.ceil(schedules.total/10)}}
        <button :disabled="loading || schedules.page*10>=schedules.total" @click="refresh(schedules.page+1)">下一页</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.schedule {display:grid; grid-template-columns:minmax(0,2fr) minmax(0,3fr); gap:18px; align-items:start}
.panel {padding:20px; min-width:0; overflow-wrap:anywhere}
label {display:grid; gap:6px; margin-top:14px}
form {display:flex; align-items:end; gap:8px; flex-wrap:wrap}
form label {flex:1; min-width:0}
input {width:100%; box-sizing:border-box}
p,small {font-size:13px; color:var(--sub); margin:8px 0}
summary {cursor:pointer}
.plan {border-top:1px solid var(--border); margin-top:14px; padding-top:14px}
.plan ol {padding-left:22px}
.paging {display:flex; align-items:center; gap:8px; margin-top:12px}
@media(max-width:800px){.schedule {grid-template-columns:minmax(0,1fr)}}
</style>
