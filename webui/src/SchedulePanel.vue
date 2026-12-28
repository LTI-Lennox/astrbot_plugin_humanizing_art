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
type Calendar = {
  items: Schedule[]; page: number; total: number; month: string; day: string
  today: string; latest: string | null; days: Record<string, number>
}
const schedules = ref<Calendar>()
const query = ref('')
const appliedQuery = ref('')
const loading = ref(false)
const apiError = ref('')
const modelError = ref('')
const weekdays = ['一','二','三','四','五','六','日']
const monthLabel = computed(() => {
  if (!schedules.value) return ''
  const [year, month] = schedules.value.month.split('-')
  return year + ' 年 ' + Number(month) + ' 月'
})
const cells = computed(() => {
  const view = schedules.value
  if (!view) return []
  const first = new Date(view.month + '-01T00:00:00Z')
  const next = new Date(first)
  next.setUTCMonth(next.getUTCMonth()+1, 0)
  const heading = (first.getUTCDay()+6)%7
  const result: Array<{date:string; label:number; count:number} | null> = Array(heading).fill(null)
  for (let day=1;day<=next.getUTCDate();day++) {
    const date = view.month + '-' + String(day).padStart(2,'0')
    result.push({date,label:day,count:view.days[date] ?? 0})
  }
  while (result.length%7) result.push(null)
  return result
})
async function refresh(month?: string, day?: string, page = 1) {
  if (loading.value) return
  loading.value = true
  apiError.value = ''
  try {
    schedules.value = await call('schedule_calendar',{
      page, query:appliedQuery.value, ...(month?{month}:{}), ...(day?{day}:{}),
    })
  } catch (e) {
    apiError.value = message(e)
  } finally {
    loading.value = false
  }
}
function search() {
  appliedQuery.value = query.value
  void refresh(schedules.value?.month)
}
function navigate(offset: number) {
  if (!schedules.value) return
  const date = new Date(schedules.value.month+'-01T00:00:00Z')
  date.setUTCMonth(date.getUTCMonth()+offset)
  if (date.getUTCFullYear()>=1 && date.getUTCFullYear()<=9999) {
    void refresh(date.toISOString().slice(0,7))
  }
}
function selectDay(day: string) {
  void refresh(day.slice(0,7),day)
}
onMounted(() => {
  void refresh()
  void call<{llm:typeof models.value}>('memory_models')
    .then(result => models.value = result.llm)
    .catch(e => modelError.value = message(e))
})
</script>

<template>
  <div class="schedule">
    <section class="panel calendar">
      <h2>日程日历</h2>
      <div v-if="schedules" class="month-toolbar">
        <button type="button" aria-label="上个月" :disabled="loading" @click="navigate(-1)">‹</button>
        <strong aria-live="polite">{{monthLabel}}</strong>
        <button type="button" aria-label="下个月" :disabled="loading" @click="navigate(1)">›</button>
        <button type="button" :disabled="loading" @click="selectDay(schedules.today)">今天</button>
        <button v-if="schedules.latest" type="button" :disabled="loading" @click="selectDay(schedules.latest)">最近有日程</button>
      </div>
      <form @submit.prevent="search">
        <label>筛选日程<input v-model.trim="query" maxlength="256" placeholder="姓名、人格、会话或日期"></label>
        <button :disabled="loading">搜索或刷新</button>
      </form>
      <p v-if="apiError" class="error" role="alert">{{apiError}}</p>
      <div v-if="schedules" class="month-grid" aria-label="月历">
        <span v-for="weekday in weekdays" :key="weekday" class="weekday">周{{weekday}}</span>
        <template v-for="(cell,index) in cells" :key="cell?.date ?? 'empty-'+index">
          <button v-if="cell" type="button" class="calendar-day"
            :class="{ 'has-plans':cell.count>0, today:cell.date===schedules.today }"
            :aria-pressed="cell.date===schedules.day"
            :aria-label="cell.date+'，'+cell.count+' 条日程'"
            :disabled="loading" @click="selectDay(cell.date)">
            <span>{{cell.label}}</span>
            <small v-if="cell.count">{{cell.count}} 条</small>
          </button>
          <span v-else class="empty-day" aria-hidden="true"></span>
        </template>
      </div>
      <h3 v-if="schedules" class="selected-day">{{schedules.day}} · {{schedules.total}} 条日程</h3>
      <p v-if="schedules && !schedules.total">此日期暂无符合条件的日程。</p>
      <details v-for="(row,index) in schedules?.items" :open="index===0" :key="JSON.stringify([row.person_id,row.persona,row.origin,row.timezone,row.day])" class="plan">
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
        <button :disabled="loading || schedules.page===1" @click="refresh(schedules.month,schedules.day,schedules.page-1)">上一页</button>
        {{schedules.page}} / {{Math.ceil(schedules.total/10)}}
        <button :disabled="loading || schedules.page*10>=schedules.total" @click="refresh(schedules.month,schedules.day,schedules.page+1)">下一页</button>
      </div>
    </section>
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
      <p v-if="error || modelError" class="error" role="alert">{{error || modelError}}</p>
    </section>
  </div>
</template>

<style scoped>
.schedule {display:grid; grid-template-columns:minmax(0,3fr) minmax(0,2fr); gap:18px; align-items:start}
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
.month-toolbar {display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px}
.month-toolbar strong {min-width:7em;text-align:center}
.month-grid {display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;margin-top:16px}
.weekday {text-align:center;color:var(--sub);font-size:12px}
.calendar-day,.empty-day {min-height:48px;border-radius:6px}
.calendar-day {display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;padding:4px 1px}
.calendar-day small {margin:0;font-size:11px;color:inherit;white-space:nowrap}
.calendar-day.has-plans {background:var(--tint);color:var(--primary)}
.calendar-day.today {border-color:var(--primary)}
.calendar-day[aria-pressed="true"] {outline:2px solid var(--primary);outline-offset:-2px}
.selected-day {margin-top:18px}
@media(max-width:800px){.schedule {grid-template-columns:minmax(0,1fr)}}
</style>
