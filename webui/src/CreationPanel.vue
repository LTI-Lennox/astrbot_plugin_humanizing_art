<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Job = { id: string; kind: string; status: string; progress: number | null; error: string }
type Overview = { jobs: Job[]; image_key_set: boolean; video_key_set: boolean }
const props = defineProps<{settings: Settings; busy: boolean; error: string}>()
const emit = defineEmits<{ change: [key: keyof Settings, value: string | boolean | number] }>()
const flags = [
  ['creation_enabled','启用创作'], ['creation_group','允许群聊创作'], ['creation_tools','允许 LLM 调用'],
] as const
const image = [
  ['creation_image_endpoint','图片 API 基础地址','https://api.openai.com/v1'],
  ['creation_image_model','图片模型','gpt-image-1'],
  ['creation_sticker_model','表情包模型','留空继承图片模型'],
] as const
const choices = [
  ['creation_image_size','图片尺寸',['auto','1024x1024','1536x1024','1024x1536']],
  ['creation_image_quality','图片质量',['auto','low','medium','high']],
] as const
const videoChoices = [
  ['creation_video_model','Agnes 视频模型',['agnes-video-2.5','agnes-video-2.5-flash']],
  ['creation_video_size','分辨率',['720P','1080P','2K']],
  ['creation_video_ratio','画幅',['16:9','9:16','1:1','4:3','3:4','21:9']],
] as const
const draft = ref<Partial<Record<keyof Settings,string | number>>>({})
const keys = ref({image:'',video:''})
const data = ref<Overview>()
const failure = ref(''), notice = ref(''), saving = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let mounted = false
let refreshing = false
function options(values: readonly string[]) {
  return values.map(value=>({value,label:value}))
}
function saveField(name: keyof Settings) {
  const value = draft.value[name]
  if (value !== undefined) emit('change',name,typeof value === 'string' ? value.trim() : value)
}
watch(() => props.settings, value => {
  for (const name of Object.keys(draft.value) as (keyof Settings)[]) {
    if (draft.value[name] === value[name]) delete draft.value[name]
  }
})
async function refresh() {
  if (refreshing) return
  refreshing = true
  try { data.value = await call<Overview>('creation_jobs'); failure.value = '' }
  catch (e) { failure.value = message(e) }
  finally {
    refreshing = false
    if (mounted) {
      clearTimeout(timer)
      timer = setTimeout(refresh,4000)
    }
  }
}
onMounted(() => { mounted = true; void refresh() })
onUnmounted(() => { mounted = false; clearTimeout(timer) })
async function saveKey(media: 'image' | 'video', clear = false) {
  saving.value = true
  notice.value = ''
  try {
    await call('creation_key',{media,key:clear ? '' : keys.value[media].trim()})
    keys.value[media] = ''
    notice.value = clear ? '密钥已清除' : '密钥已保存'
    await refresh()
  } catch (e) { notice.value = message(e) }
  finally { saving.value = false }
}
</script>

<template>
  <div class="creation">
    <section class="panel">
      <h2>生成设置</h2>
      <div v-for="[name,label] in flags" :key="name" class="setting">{{label}}
        <n-switch :aria-label="label" :value="settings[name]" :disabled="busy"
          @update:value="value=>emit('change',name,value)" />
      </div>
      <details open>
        <summary>图片与表情包</summary>
        <form v-for="[name,label,placeholder] in image" :key="name" @submit.prevent="saveField(name)">
          <label>{{label}}<input :value="draft[name] ?? settings[name]" :placeholder="placeholder"
            :maxlength="name === 'creation_image_endpoint' ? 512 : 128"
            @input="draft[name]=($event.target as HTMLInputElement).value"></label>
          <button :disabled="busy || draft[name]===undefined">保存</button>
        </form>
        <label v-for="[name,label,values] in choices" :key="name">{{label}}
          <n-select :aria-label="label" :options="options(values)" :value="settings[name]" :disabled="busy"
            @update:value="value=>emit('change',name,value)" />
        </label>
        <p>表情包使用方形画幅，发送 512 × 512 PNG。</p>
      </details>
      <details open>
        <summary>视频</summary>
        <label v-for="[name,label,values] in videoChoices" :key="name">{{label}}
          <n-select :aria-label="label" :options="options(values)" :value="settings[name]" :disabled="busy"
            @update:value="value=>emit('change',name,value)" />
        </label>
        <form @submit.prevent="saveField('creation_video_seconds')">
          <label>视频时长（秒）
            <input type="number" required min="4" max="12"
              :value="draft.creation_video_seconds ?? settings.creation_video_seconds"
              @input="draft.creation_video_seconds=($event.target as HTMLInputElement).valueAsNumber">
          </label>
          <button :disabled="busy || draft.creation_video_seconds===undefined">保存</button>
        </form>
      </details>
      <form @submit.prevent="saveField('creation_timeout')">
        <label>任务超时（秒）
          <input type="number" required min="30" max="900" :value="draft.creation_timeout ?? settings.creation_timeout"
            @input="draft.creation_timeout=($event.target as HTMLInputElement).valueAsNumber">
        </label>
        <button :disabled="busy || draft.creation_timeout===undefined">保存</button>
      </form>
      <form v-for="media in (['image','video'] as const)" :key="media" @submit.prevent="saveKey(media)">
        <label>{{media==='image' ? '图片 API Key' : 'Agnes API Key'}} · {{data?.[media==='image'?'image_key_set':'video_key_set']?'已配置':'未配置'}}
          <input v-model="keys[media]" type="password" placeholder="输入新密钥" autocomplete="new-password" maxlength="512">
        </label>
        <div class="actions">
          <button :disabled="saving || !keys[media].trim()">保存密钥</button>
          <button type="button" :disabled="saving || !data?.[media==='image'?'image_key_set':'video_key_set']"
            @click="saveKey(media,true)">清除</button>
        </div>
      </form>
      <p v-if="notice" role="status">{{notice}}</p>
      <p v-if="error" class="error" role="alert">{{error}}</p>
    </section>
    <section class="panel">
      <div class="heading"><h2>近期任务</h2><button @click="refresh">刷新任务</button></div>
      <p>在需要接收作品的聊天中发送命令。</p>
      <ul>
        <li><code>/活人生图 提示词</code></li>
        <li><code>/活人视频 提示词</code></li>
        <li><code>/活人表情 提示词</code></li>
      </ul>
      <p>用 <code>/活人创作状态 任务号</code> 查询进度，用 <code>/活人重试 任务号</code> 重试失败任务。</p>
      <p v-if="failure" role="alert" class="error">{{failure}}</p>
      <p v-else-if="data && !data.jobs.length">暂无创作任务。</p>
      <div v-for="job in data?.jobs" :key="job.id" class="job">
        <div class="heading"><b>{{job.kind}} · {{job.id}}</b><span>{{job.status}} <span v-if="job.progress!==null">{{job.progress}}%</span></span></div>
        <p v-if="job.error">{{job.error}}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.creation {display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px;align-items:start}
.panel {padding:20px;min-width:0;overflow-wrap:anywhere}
label {display:grid;gap:6px;margin-top:12px}
form {display:flex;align-items:end;gap:8px;flex-wrap:wrap}
form label {flex:1;min-width:0}
input {width:100%;box-sizing:border-box}
p {font-size:13px;color:var(--sub);margin:8px 0}
details,.job {border-top:1px solid var(--border);margin-top:14px;padding-top:14px}
summary {cursor:pointer;font-weight:600}
.heading,.actions {display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
@media(max-width:800px){.creation{grid-template-columns:minmax(0,1fr)}}
</style>
