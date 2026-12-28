<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { NSelect } from 'naive-ui'
import { call, message } from './api'
import { referencePhoto } from './referencePhoto'

const kinds = [
  {id:'body', label:'角色卡', hint:'上传正面、侧面和背面的身材参考图。也可把合成三视图作为主图。'},
  {id:'face', label:'人像库', hint:'上传面部参考图。'},
  {id:'pose', label:'动作库', hint:'上传动作或姿势参考图。'},
  {id:'outfit', label:'服装库', hint:'上传服装参考图。自拍有当前日程穿搭时，会优先使用日程。'},
] as const
type Kind = (typeof kinds)[number]['id']
type View = 'front' | 'side' | 'back'
type Asset = {id:number;kind:Kind;name:string;description:string;revision:number;has_side:number;has_back:number}
type Look = {id:number;name:string;description:string;revision:number} & Record<Kind,number|null>
type Overview = {assets:Asset[];profiles:Look[];bindings:{persona:string;profile_id:number}[];personas:string[]}
const tabs = [{id:'profiles',label:'外貌配置'},{id:'bindings',label:'人格对应'},...kinds] as const
const titles = [{id:'front',label:'正面／主图'},{id:'side',label:'侧面'},{id:'back',label:'背面'}] as const
const tab = ref<(typeof tabs)[number]['id']>('profiles')
const overview = ref<Overview>()
const busy = ref(false), error = ref(''), status = ref('')
const search = ref('')
const asset = ref<Asset>()
const photos = ref<Partial<Record<View,string>>>({})
const changes = ref<Partial<Record<View,string|null>>>({})
const look = ref<Look>()
const name = ref(''), description = ref('')
const persona = ref('')
const target = ref<number|null>(null)
const confirmation = ref(false)

const category = computed(() => kinds.find(k => k.id===tab.value))
const assets = computed(() => {
  const term = search.value.trim().toLowerCase()
  return overview.value?.assets.filter(a=>a.kind===tab.value &&
    (a.name+' '+a.description).toLowerCase().includes(term)) ?? []
})
const personaOptions = computed(() => [
  {label:'Bot 默认',value:''},
  ...Array.from(new Set([...(overview.value?.personas??[]),...(overview.value?.bindings??[]).map(row=>row.persona)]))
    .filter(Boolean).sort().map(value=>({label:value,value})),
])
const lookOptions = computed(() => (overview.value?.profiles??[]).map(row=>({label:row.name,value:row.id})))
function assetOptions(kind:Kind) {
  return (overview.value?.assets??[]).filter(a=>a.kind===kind).map(a=>({label:a.name,value:a.id}))
}
function selectPersona(id:string) {
  persona.value = id
  target.value = overview.value?.bindings.find(row=>row.persona===id)?.profile_id ?? null
}
async function reload() {
  overview.value = await call<Overview>('appearance_planner')
  selectPersona(persona.value)
}
async function work(operation:()=>Promise<void>) {
  busy.value = true
  error.value = ''
  status.value = ''
  try { await operation() }
  catch (e) { error.value = message(e) }
  finally { busy.value = false }
}
onMounted(() => work(reload))
function reset() {
  asset.value = undefined
  look.value = undefined
  photos.value = {}
  changes.value = {}
  name.value = ''
  description.value = ''
  confirmation.value = false
}
function openTab(id:typeof tab.value) {
  tab.value = id
  search.value = ''
  reset()
}
function newLook(row?:Look) {
  reset()
  look.value = row ? {...row} : {id:0,name:'',description:'',revision:0,body:null,face:null,pose:null,outfit:null}
  name.value = row?.name ?? ''
  description.value = row?.description ?? ''
}
async function openAsset(row:Asset) {
  reset()
  asset.value = row
  name.value = row.name
  description.value = row.description
  await work(async () => {
    const views:View[] = ['front',...(row.has_side?['side' as const]:[]),...(row.has_back?['back' as const]:[])]
    const results = await Promise.all(views.map(async view=>[view,(await call<{image:string}>('appearance_asset_photo',{id:row.id,view})).image] as const))
    photos.value = Object.fromEntries(results)
  })
}
async function pickPhoto(event:Event, view:View) {
  const el = event.target as HTMLInputElement
  const file = el.files?.[0]
  el.value = ''
  if (file) await work(async () => { changes.value[view] = await referencePhoto(file) })
}
function preview(view:View) {
  return view in changes.value ? changes.value[view] : photos.value[view]
}
function saveLook() {
  const row = look.value
  if (!row) return
  void work(async () => {
    const saved = await call<{id:number}>('appearance_profile_save',{...row,
      id:row.id || null, name:name.value.trim(), description:description.value.trim()})
    await reload()
    newLook(overview.value?.profiles.find(item=>item.id===saved.id))
    status.value = '外貌配置已保存'
  })
}
function saveAsset() {
  if (!category.value) return
  void work(async () => {
    const saved = await call<{id:number}>('appearance_asset_save',{
      id:asset.value?.id, revision:asset.value?.revision ?? 0, kind:category.value?.id,
      name:name.value.trim(), description:description.value.trim(), photos:{...changes.value},
    })
    await reload()
    const row = overview.value?.assets.find(item=>item.id===saved.id)
    if (row) await openAsset(row)
    if (!error.value) status.value = '素材已保存'
  })
}
function saveBinding() {
  void work(async () => {
    await call('appearance_bind',{persona:persona.value,profile:target.value})
    await reload()
    status.value = '对应关系已保存'
  })
}
function remove() {
  const row = tab.value==='profiles' ? look.value : asset.value
  if (!row?.id) return
  void work(async () => {
    await call(tab.value==='profiles' ? 'appearance_profile_delete' : 'appearance_asset_delete',
      {id:row.id,revision:row.revision})
    reset()
    await reload()
    status.value = '已删除'
  })
}
</script>

<template>
  <nav class="planner-tabs" aria-label="外貌规划">
    <button v-for="item in tabs" :key="item.id" type="button" :disabled="busy"
      :aria-current="item.id===tab ? 'page' : undefined" @click="openTab(item.id)">{{item.label}}</button>
  </nav>
  <div class="panel planner">
    <p v-if="error" class="error" role="alert">{{error}} <button :disabled="busy" @click="work(reload)">刷新列表</button></p>
    <p v-if="status" role="status">{{status}}</p>
    <section v-if="tab==='profiles'">
      <h2>外貌配置</h2>
      <p>组合参考素材，再到「人格对应」选择使用这套配置的人格。</p>
      <div class="record-list">
        <button type="button" :disabled="busy" @click="newLook()">新建配置</button>
        <button v-for="row in overview?.profiles" :key="row.id" :disabled="busy" @click="newLook(row)">{{row.name}}</button>
      </div>
      <form v-if="look" @submit.prevent="saveLook">
        <label>配置名称<input v-model="name" required maxlength="80"></label>
        <label>形象说明<input v-model="description" maxlength="500" placeholder="发型、体型、整体画风等"></label>
        <div class="asset-pickers">
          <label v-for="kind in kinds" :key="kind.id">{{kind.label}}
            <n-select :aria-label="kind.label+'素材'" v-model:value="look[kind.id]"
              filterable clearable :options="assetOptions(kind.id)" placeholder="选择参考素材" />
          </label>
        </div>
        <button :disabled="busy || (!look.body && !look.face)">保存外貌配置</button>
      </form>
    </section>
    <section v-else-if="tab==='bindings'">
      <h2>人格对应</h2>
      <p>未选择专属外貌配置的人格会沿用原有专属参考图或 Bot 默认形象。</p>
      <label>人格
        <n-select aria-label="对应人格" :value="persona" :disabled="busy" filterable :options="personaOptions" @update:value="selectPersona" />
      </label>
      <label>外貌配置
        <n-select v-model:value="target" aria-label="对应外貌配置" :options="lookOptions" :disabled="busy"
          clearable filterable placeholder="留空取消对应" />
      </label>
      <button :disabled="busy" @click="saveBinding">保存对应关系</button>
      <ul>
        <li v-for="item in overview?.bindings" :key="item.persona">
          {{item.persona || 'Bot 默认'}} · {{lookOptions.find(row=>row.value===item.profile_id)?.label}}
        </li>
      </ul>
    </section>
    <section v-else-if="category">
      <h2>{{category.label}}</h2>
      <p>{{category.hint}}</p>
      <label>搜索素材<input v-model="search" type="search" placeholder="按名称或说明筛选"></label>
      <div class="record-list">
        <button type="button" :disabled="busy" @click="reset">新建素材</button>
        <button v-for="row in assets" :key="row.id" :disabled="busy" @click="openAsset(row)">{{row.name}}</button>
      </div>
      <form @submit.prevent="saveAsset">
        <label>素材名称<input v-model="name" required maxlength="80"></label>
        <label>素材说明<input v-model="description" maxlength="500"></label>
        <div class="views">
          <div v-for="view in (category.id==='body' ? titles : titles.slice(0,1))" :key="view.id">
            <img v-if="preview(view.id)" :src="'data:image/jpeg;base64,'+preview(view.id)" :alt="view.label+'预览'">
            <label>{{view.label}}<input type="file" accept="image/jpeg,image/png,image/webp" :disabled="busy" @change="pickPhoto($event,view.id)"></label>
            <button v-if="view.id!=='front' && preview(view.id)" type="button" :disabled="busy" @click="changes[view.id]=null">移除{{view.label}}</button>
          </div>
        </div>
        <button :disabled="busy || !preview('front')">保存素材</button>
      </form>
    </section>
    <div v-if="(tab==='profiles' && look?.id) || (category && asset)" class="record-list">
      <button v-if="!confirmation" :disabled="busy" @click="confirmation=true">删除当前记录</button>
      <template v-else>
        <button :disabled="busy" @click="confirmation=false">取消</button>
        <button :disabled="busy" @click="remove">确认删除</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.planner-tabs,.record-list{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
.planner-tabs button[aria-current="page"]{background:var(--tint);color:var(--primary)}
.planner{padding:20px}
p,li{margin:8px 0;color:var(--sub)}
label{display:grid;gap:5px;margin-top:12px;min-width:0}
input{box-sizing:border-box;width:100%}
.views,.asset-pickers{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(170px,100%),1fr));gap:12px}
.views img{display:block;width:100%;height:180px;object-fit:contain;background:var(--bg);border-radius:8px;margin-top:10px}
.record-list,section>button,form>button{margin-top:14px}
</style>
