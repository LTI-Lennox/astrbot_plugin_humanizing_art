<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { NSwitch, NSelect } from 'naive-ui'
import { Trash2 } from 'lucide-vue-next'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Scope = { persona:string; room:string; total:number }
type Item = {id:number; content:string; created:number; origin:string; uid:string}
type Results = {items:Item[]; profile:{id:number;relation:string;value:string;created:number}[]; vector:boolean}
const props=defineProps<{settings:Settings;busy:boolean;error:string;records:Records}>()
const personQuery = defineModel<string>('personQuery', { required: true })
const emit = defineEmits<{
  change: [key: keyof Settings, value: string | boolean | number]
  page: [page: number]
}>()
const provider=ref(''), limit=ref(5)
watch(()=>props.settings, s=>{provider.value=s.memory_provider;limit.value=s.memory_limit},{immediate:true})
const switches=[['memory_enabled','长期记忆'],['memory_group','群聊记忆']] as const
const person=ref<string|null>(null), scopes=ref<Scope[]>([]), index=ref(0)
const query=ref(''), start=ref(''), end=ref(''), error=ref(''), loading=ref(false)
const result=ref<Results>(), pending=ref<number>()
const scope=computed(()=>scopes.value[index.value])
const people=computed(()=>props.records.profiles.map(p=>({label:p.name+' · '+p.person_id,value:p.person_id})))
const ranges=computed(()=>scopes.value.map((s,i)=>({label:s.persona+' · '+(s.room||'私聊')+'（'+s.total+'）',value:i})))
const date=(t:number)=>new Date(t*1000).toLocaleString()
let generation=0
function reset(){
  generation++
  result.value=undefined
  pending.value=undefined
  loading.value=false
  error.value=''
}
watch(()=>props.records,()=>{ reset();person.value=null;scopes.value=[] })
watch([query,start,end,index],reset,{flush:'sync'})
async function selectPerson(id:string){
  reset()
  index.value=0
  const seq=generation
  person.value=id
  scopes.value=[]
  loading.value=true
  try{
    const list=await call<Scope[]>('memory_scopes',{person_id:id})
    if(seq===generation) scopes.value=list
  }catch(e){if(seq===generation) error.value=message(e)}
  finally{if(seq===generation)loading.value=false}
}
async function search(id?:number){
  if(!scope.value || loading.value)return
  reset()
  const seq=generation
  const target={person_id:person.value,persona:scope.value.persona,room:scope.value.room}
  loading.value=true
  try{
    if(id){
      await call('memory_delete',{...target,id})
      if(seq!==generation)return
      scope.value.total--
    }
    const data=await call<Results>('memory_search',{...target,query:query.value,
      ...(start.value ? {start:Math.floor(new Date(start.value).getTime()/1000)} : {}),
      ...(end.value ? {end:Math.floor(new Date(end.value).getTime()/1000)+59} : {})})
    if(seq===generation)result.value=data
  }catch(e){if(seq===generation)error.value=message(e)}
  finally{if(seq===generation)loading.value=false}
}
</script>

<template>
  <div class="panel memory">
    <div class="columns">
      <div>
        <h2>记忆设置</h2>
        <p>开启后保存触发模型的用户文本。同一身份的私聊按人格共享，群聊另按会话隔离。关闭会保留已有记录。</p>
        <div class="setting" v-for="[key,label] in switches" :key="key">
          {{label}}<n-switch :aria-label="label" :value="settings[key]" :disabled="busy || (key==='memory_group' && !settings.memory_enabled)" @update:value="value=>emit('change',key,value)"/>
        </div>
        <form @submit.prevent="emit('change','memory_limit',limit)">
          <label>每轮召回条数（1–20）<input type="number" required min="1" max="20" v-model.number="limit"></label>
          <button :disabled="busy || limit===settings.memory_limit">保存条数</button>
        </form>
        <form @submit.prevent="emit('change','memory_provider',provider)">
          <label>嵌入模型提供商 ID<input v-model.trim="provider" maxlength="128" placeholder="留空仅使用本地关键词"></label>
          <p>配置后会向该提供商发送新消息和检索词。旧记录不会自动补算向量。</p>
          <button :disabled="busy || provider===settings.memory_provider">保存提供商</button>
        </form>
        <div v-if="props.error" class="error">{{props.error}}</div>
      </div>
      <div>
        <h2>检索预览</h2>
        <div class="person-search">
          <label>搜索档案<input v-model="personQuery" type="search" placeholder="姓名、别名、身份 ID 或绑定来源"></label>
          <div v-if="records.count > records.size" class="person-pages" aria-label="档案分页">
            <button :disabled="busy || records.page <= 1" @click="emit('page', records.page - 1)">上一页</button>
            <span>{{ records.page }} / {{ Math.ceil(records.count / records.size) }}</span>
            <button :disabled="busy || records.page * records.size >= records.count" @click="emit('page', records.page + 1)">下一页</button>
          </div>
        </div>
        <form @submit.prevent="search()">
          <n-select aria-label="发言人" placeholder="选择发言人" :options="people" :value="person" :disabled="busy || loading || !people.length" @update:value="selectPerson"/>
          <n-select aria-label="人格和会话" :placeholder="person && !loading?'该档案暂无记忆':'选择人格和会话'" :options="ranges" :value="scope?index:null" :disabled="loading || !scopes.length" @update:value="v=>index=v"/>
          <label>关键词<input :disabled="loading" v-model.trim="query" maxlength="256" placeholder="留空查看最近记录"></label>
          <div class="dates"><label>开始时间<input v-model="start" type="datetime-local" :disabled="loading"></label><label>结束时间<input v-model="end" type="datetime-local" :disabled="loading"></label></div>
          <button class="primary" :disabled="loading || !scope">{{loading?'正在读取…':'检索记忆'}}</button>
        </form>
        <div v-if="error" class="error">{{error}}</div>
        <div v-if="result" class="results">
          <p>本次返回 {{result.items.length}} 条 · {{!query?'按时间排序':result.vector?'混合检索':'关键词检索'}}</p>
          <div v-if="result.profile.length" class="profile">当前画像（全部时间）<div v-for="f in result.profile" :key="f.id+f.relation+f.value">{{f.relation}} · {{f.value}} <small>{{date(f.created)}}</small></div></div>
          <article v-for="i in result.items" :key="i.id">
            <small>{{date(i.created)}} · {{i.origin}} · {{i.uid}}</small>
            <div>{{i.content}}</div>
            <button v-if="pending!==i.id" @click="pending=i.id"><Trash2 :size="14"/>删除记录</button>
            <template v-else><button @click="pending=undefined">取消</button> <button class="danger" @click="search(i.id)">确认永久删除</button></template>
          </article>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.memory{margin:16px 0;padding:16px 20px}
.person-search{margin-top:12px}
.person-pages{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px}
.columns,.dates{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:28px}
.dates{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:0}
p,small{color:var(--sub);font-size:13px}
p{margin:6px 0}
form,.results{display:grid;gap:10px;margin-top:16px;min-width:0;grid-template-columns:minmax(0,1fr)}
form button{justify-self:start}
.profile{padding:12px;border-radius:10px;background:var(--tint)}
article{display:block;border-top:1px solid var(--border);padding:10px 0}
article div{white-space:pre-wrap;margin:6px 0}
@media(max-width:860px){.columns{grid-template-columns:minmax(0,1fr)}}
@media(max-width:540px){.dates{grid-template-columns:minmax(0,1fr)}}
</style>
