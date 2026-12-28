<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Reference = { revision: number; description: string; image: string }
type Overview = { personas: string[]; references: {persona: string}[]; key_set: boolean }
const props = defineProps<{ settings: Settings; busy: boolean; error: string }>()
const emit = defineEmits<{ change: [key: keyof Settings, value: string | boolean] }>()
const configFields = [
  ['appearance_enabled','启用自拍'], ['appearance_group','允许群聊自拍'],
  ['appearance_tool','允许模型主动调用'],
] as const
const endpoint = ref(''), model = ref('')
watch(() => props.settings, value => {
  endpoint.value = value.appearance_endpoint
  model.value = value.appearance_model
}, {immediate:true})
const overview = ref<Overview>()
const selection = ref('')
const profile = ref<Reference>()
const description = ref(''), upload = ref('')
const key = ref('')
const loading = ref(false), failure = ref(''), status = ref('')
const deletePending = ref(false)
const choices = computed(() => [
  {value:'',label:'Bot 默认形象'},
  ...Array.from(new Set([
    ...(overview.value?.personas ?? []),
    ...(overview.value?.references ?? []).map(row => row.persona).filter(Boolean),
  ])).sort().map(persona => ({value:persona,label:persona})),
])
const preview = computed(() => upload.value || profile.value?.image || '')
const ownReference = computed(() => !!profile.value?.revision)

async function perform(work: () => Promise<void>) {
  loading.value = true
  failure.value = ''
  status.value = ''
  try { await work() }
  catch (e) { failure.value = message(e) }
  finally { loading.value = false }
}

async function loadReference() {
  upload.value = ''
  deletePending.value = false
  profile.value = undefined
  profile.value = await call<Reference>('appearance_get',{persona:selection.value})
  description.value = profile.value.description
}
onMounted(() => perform(async () => {
  overview.value = await call<Overview>('appearance_list')
  await loadReference()
}))

function select(value: string) {
  selection.value = value
  void perform(loadReference)
}

async function uploadPhoto(event: Event) {
  const field = event.target as HTMLInputElement
  const file = field.files?.[0]
  field.value = ''
  if (!file) return
  await perform(async () => {
    if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 20*1024*1024) {
      throw new Error('请选择 20 MB 以下的 JPEG、PNG 或 WebP 图片')
    }
    const bitmap = await createImageBitmap(file)
    try {
      const scale = Math.min(1,1024/Math.max(bitmap.width,bitmap.height))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1,Math.round(bitmap.width*scale))
      canvas.height = Math.max(1,Math.round(bitmap.height*scale))
      const context = canvas.getContext('2d')
      if (!context) throw new Error('浏览器无法处理参考图')
      context.fillStyle = 'white'
      context.fillRect(0,0,canvas.width,canvas.height)
      context.drawImage(bitmap,0,0,canvas.width,canvas.height)
      upload.value = canvas.toDataURL('image/jpeg',0.86).split(',')[1]
    } finally { bitmap.close() }
  })
}

function save() {
  if (!profile.value) return
  const revision = profile.value.revision
  void perform(async () => {
    await call('appearance_save',{persona:selection.value,revision,description:description.value.trim(),
      ...(upload.value ? {image:upload.value} : {})})
    overview.value = await call<Overview>('appearance_list')
    await loadReference()
    status.value = '参考形象已保存'
  })
}

function remove() {
  if (!profile.value) return
  const revision = profile.value.revision
  void perform(async () => {
    await call('appearance_delete',{persona:selection.value,revision})
    overview.value = await call<Overview>('appearance_list')
    await loadReference()
    status.value = '参考形象已移除'
  })
}

function saveKey(clear = false) {
  void perform(async () => {
    const result = await call<{key_set:boolean}>('appearance_key',{key:clear?'':key.value.trim()})
    if (overview.value) overview.value.key_set = result.key_set
    key.value = ''
    status.value = result.key_set ? 'API Key 已保存' : 'API Key 已清除'
  })
}
</script>

<template>
  <div class="appearance">
    <section class="panel">
      <h2>参考形象</h2>
      <label>应用范围
        <n-select aria-label="应用范围" :value="selection" :options="choices"
          :disabled="loading || !overview" @update:value="select" />
      </label>
      <p v-if="selection && profile && !ownReference && !upload">当前人格会使用 Bot 默认形象。上传后可单独覆盖。</p>
      <img v-if="preview" :src="'data:image/jpeg;base64,'+preview" alt="参考形象预览">
      <p v-else>暂无专属参考图。</p>
      <label>上传参考图
        <input aria-label="上传参考图" type="file" accept="image/jpeg,image/png,image/webp"
          :disabled="loading || !profile" @change="uploadPhoto">
      </label>
      <form @submit.prevent="save">
        <label>外貌描述（选填）
          <textarea v-model="description" maxlength="500" rows="3" placeholder="如发型、眼睛颜色或画风" />
        </label>
        <div class="actions">
          <button type="submit" :disabled="loading || !profile || (!upload && !ownReference)">保存参考形象</button>
          <button v-if="ownReference && !deletePending" type="button" :disabled="loading" @click="deletePending=true">移除参考图</button>
          <template v-if="deletePending">
            <button type="button" :disabled="loading" @click="deletePending=false">取消</button>
            <button type="button" :disabled="loading" @click="remove">确认移除</button>
          </template>
        </div>
      </form>
    </section>
    <section class="panel">
      <h2>自拍设置</h2>
      <div v-for="[name,label] in configFields" :key="name" class="setting">{{label}}
        <n-switch :aria-label="label" :value="settings[name]" :disabled="busy"
          @update:value="value=>emit('change',name,value)" />
      </div>
      <p>在对话中发送 <code>/活人自拍</code>。自拍使用参考图、当前日程穿搭和活动。</p>
      <form @submit.prevent="emit('change','appearance_endpoint',endpoint.trim())">
        <label>图片 API 基础地址<input v-model="endpoint" maxlength="512" placeholder="https://api.openai.com/v1"></label>
        <button :disabled="busy || endpoint===settings.appearance_endpoint">保存地址</button>
      </form>
      <form @submit.prevent="emit('change','appearance_model',model.trim())">
        <label>图片编辑模型<input v-model="model" maxlength="128" required></label>
        <button :disabled="busy || model===settings.appearance_model">保存模型</button>
      </form>
      <form @submit.prevent="saveKey()">
        <label>API Key · {{overview?.key_set ? '已配置' : '未配置'}}
          <input v-model="key" type="password" maxlength="512" placeholder="输入新密钥" autocomplete="new-password">
        </label>
        <div class="actions">
          <button :disabled="loading || !key.trim()">保存密钥</button>
          <button v-if="overview?.key_set" :disabled="loading" type="button" @click="saveKey(true)">清除密钥</button>
        </div>
      </form>
    </section>
    <p v-if="failure || error" class="error" role="alert">{{failure || error}}</p>
    <p v-if="status" role="status">{{status}}</p>
  </div>
</template>

<style scoped>
.appearance {display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px;align-items:start}
.panel {padding:20px;min-width:0;overflow-wrap:anywhere}
label {display:grid;gap:6px;margin-top:14px}
img {display:block;width:min(100%,300px);height:220px;object-fit:contain;background:var(--bg);margin-top:12px;border-radius:8px}
input,textarea {width:100%;box-sizing:border-box}
textarea {font:inherit;color:inherit;background:var(--panel);border:1px solid var(--border);padding:8px;border-radius:8px}
form button,.actions {margin-top:8px}
.actions {display:flex;gap:8px;flex-wrap:wrap}
p {font-size:13px;color:var(--sub);margin:8px 0}
@media(max-width:800px){.appearance{grid-template-columns:minmax(0,1fr)}}
</style>
