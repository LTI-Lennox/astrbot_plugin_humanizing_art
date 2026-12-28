<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NSelect, NSwitch } from 'naive-ui'
import { GitFork, List, Search, Settings as SettingsIcon, Trash2 } from 'lucide-vue-next'
import MemoryModels from './MemoryModels.vue'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Scope = { persona: string; room: string; total: number }
type Evidence = { content: string; created: number; origin: string; uid: string }
type Item = Evidence & { id: number; indexed?: number; score?: number; bm25?: number | null; cosine?: number | null; rerank?: number | null }
type ListedItem = Item & { person_id: string; person_name: string; persona: string; room: string }
type Relation = Evidence & { source_id: number; source: string; relation: string; target_id: number; target: string; evidence_count: number; latest_id: number }
type Page<T> = { items: T[]; total: number; page: number; size: number }
type Recall = { items: Item[]; profile: { id: number; relation: string; value: string }[]; limit: number; embedding_status: 'available' | 'disabled' | 'unavailable'; rerank_status: 'available' | 'disabled' | 'unavailable' | 'skipped' }

const props = defineProps<{ settings: Settings; busy: boolean; error: string; records: Records }>()
const personQuery = defineModel<string>('personQuery', { required: true })
const emit = defineEmits<{
  change: [key: keyof Settings, value: string | boolean | number | string[]]
  page: [page: number]
}>()

const views = [
  { id: 'list', label: '记忆列表', icon: List },
  { id: 'graph', label: '知识图谱', icon: GitFork },
  { id: 'recall', label: '召回测试', icon: Search },
  { id: 'settings', label: '记忆设置', icon: SettingsIcon },
] as const
const view = ref<(typeof views)[number]['id']>('list')
const limit = ref(5)
watch(() => props.settings, (settings) => {
  limit.value = settings.memory_limit
}, { immediate: true })
const switches = [['memory_enabled', '长期记忆'], ['memory_group', '群聊记忆']] as const

const person = ref<string | null>(null), scopes = ref<Scope[]>([]), index = ref<number | null>(null)
const scope = computed(() => index.value === null ? undefined : scopes.value[index.value])
const people = computed(() => props.records.profiles.map(p => ({ label: p.name + ' · ' + p.person_id, value: p.person_id })))
const ranges = computed(() => scopes.value.map((s, i) => ({ label: s.persona + ' · ' + (s.room || '私聊') + '（' + s.total + '）', value: i })))
const query = ref(''), start = ref(''), end = ref('')
const list = ref<Page<ListedItem>>(), graph = ref<Page<Relation>>(), recall = ref<Recall>()
const pending = ref<number>(), selected = ref<Relation>()
const loading = ref(false), scopeLoading = ref(false), error = ref('')
const page = computed(() => view.value === 'graph' ? graph.value : list.value)
const recallMode = {
  available: '关键词与向量',
  disabled: '关键词检索',
  unavailable: '嵌入服务不可用，已使用关键词检索',
}
const formatDate = (time: number) => new Date(time * 1000).toLocaleString()
let scopeRequest = 0
let resultRequest = 0

watch(() => props.records, () => {
  scopeRequest++
  scopeLoading.value = false
  person.value = null
  scopes.value = []
  index.value = null
})
watch([view, person, scope, () => props.records], () => {
  resultRequest++
  loading.value = false
  list.value = undefined
  graph.value = undefined
  recall.value = undefined
  pending.value = undefined
  selected.value = undefined
  error.value = ''
  if (view.value === 'list' || view.value === 'graph') void load()
}, { immediate: true })
watch(view, () => {
  query.value = ''
  start.value = ''
  end.value = ''
}, { flush: 'sync' })

async function selectPerson(id: string | null) {
  const request = ++scopeRequest
  person.value = id
  scopes.value = []
  index.value = null
  scopeLoading.value = id !== null
  error.value = ''
  if (id === null) return
  try {
    const available = await call<Scope[]>('memory_scopes', { person_id: id })
    if (request === scopeRequest) scopes.value = available
  } catch (e) {
    if (request === scopeRequest) error.value = message(e)
  } finally {
    if (request === scopeRequest) scopeLoading.value = false
  }
}

async function load(number = 1, deletedItem?: ListedItem) {
  if (loading.value || view.value === 'settings' || (view.value !== 'list' && !scope.value)) return
  const request = ++resultRequest
  const currentScope = scope.value
  const target = {
    ...(person.value ? { person_id: person.value } : {}),
    ...(currentScope ? { persona: currentScope.persona, room: currentScope.room } : {}),
  }
  const currentView = view.value
  const filter = { query: query.value, page: number }
  const times = {
    ...(start.value ? { start: Math.floor(new Date(start.value).getTime() / 1000) } : {}),
    ...(end.value ? { end: Math.floor(new Date(end.value).getTime() / 1000) + 59 } : {}),
  }
  error.value = ''
  if (currentView === 'recall') recall.value = undefined
  loading.value = true
  pending.value = undefined
  try {
    if (deletedItem) {
      await call('memory_delete', {
        id: deletedItem.id,
        person_id: deletedItem.person_id,
        persona: deletedItem.persona,
        room: deletedItem.room,
      })
      if (request !== resultRequest) return
      if (person.value === deletedItem.person_id) {
        const affected = scopes.value.find(s => s.persona === deletedItem.persona && s.room === deletedItem.room)
        if (affected) affected.total--
      }
    }
    if (currentView === 'list') {
      const data = await call<Page<ListedItem>>('memory_list', { ...target, ...filter, ...times })
      if (request === resultRequest) list.value = data
    } else if (currentView === 'graph') {
      const data = await call<Page<Relation>>('memory_graph', { ...target, ...filter })
      if (request === resultRequest) {
        graph.value = data
        selected.value = undefined
      }
    } else {
      const data = await call<Recall>('memory_search', { ...target, ...filter, ...times })
      if (request === resultRequest) recall.value = data
    }
  } catch (e) {
    if (request === resultRequest) error.value = message(e)
  } finally {
    if (request === resultRequest) loading.value = false
  }
}
</script>

<template>
  <div class="memory">
    <nav class="memory-nav" aria-label="长期记忆页面">
      <button
        v-for="entry in views" :key="entry.id" type="button"
        :aria-current="view === entry.id ? 'page' : undefined"
        :disabled="loading" @click="view = entry.id"
      >
        <component :is="entry.icon" :size="17" />{{ entry.label }}
      </button>
    </nav>

    <section v-if="view === 'settings'" class="panel memory-panel memory-settings">
        <h2>记忆设置</h2>
        <p>开启后保存触发模型的用户文本。同一身份的私聊按人格共享，群聊另按会话隔离。关闭会保留已有记录。</p>
        <div class="setting" v-for="[key,label] in switches" :key="key">
          {{label}}<n-switch :aria-label="label" :value="settings[key]" :disabled="busy || (key==='memory_group' && !settings.memory_enabled)" @update:value="value=>emit('change',key,value)"/>
        </div>
        <form @submit.prevent="emit('change','memory_limit',limit)">
          <label>每轮召回条数（1–20）<input type="number" required min="1" max="20" v-model.number="limit"></label>
          <button :disabled="busy || limit===settings.memory_limit">保存条数</button>
        </form>
        <MemoryModels :settings="settings" :busy="busy" @change="(key, value) => emit('change', key, value)" />
        <div v-if="props.error" class="error">{{props.error}}</div>
    </section>

    <template v-else>
      <section class="panel memory-panel" aria-label="记忆范围">
        <div class="scope-fields">
          <label>搜索档案<input v-model="personQuery" type="search" placeholder="姓名、别名、身份 ID 或绑定来源"></label>
          <label>发言人
            <n-select clearable aria-label="发言人" :placeholder="view === 'list' ? '所有发言人' : '选择发言人'" :options="people" :value="person"
              :disabled="busy || loading || !people.length" @update:value="selectPerson" />
          </label>
          <label>人格和会话
            <n-select clearable aria-label="人格和会话" :options="ranges" :value="index"
              :placeholder="view === 'list' ? '所有人格和会话' : '选择人格和会话'"
              :disabled="loading || scopeLoading || !scopes.length" @update:value="value => index = value" />
          </label>
        </div>
        <div v-if="records.count > records.size" class="pagination" aria-label="档案分页">
          <button :disabled="busy || loading || records.page <= 1" @click="emit('page', records.page - 1)">上一页档案</button>
          <span>{{ records.page }} / {{ Math.ceil(records.count / records.size) }}</span>
          <button :disabled="busy || loading || records.page * records.size >= records.count" @click="emit('page', records.page + 1)">下一页档案</button>
        </div>
      </section>

      <section class="panel memory-panel" :aria-labelledby="'memory-view-title'">
        <h2 id="memory-view-title">{{ views.find(entry => entry.id === view)?.label }}</h2>
        <form class="filters-form" @submit.prevent="load()">
          <label>{{ view === 'recall' ? '测试查询' : '关键词' }}
            <input v-model.trim="query" maxlength="256" :required="view === 'recall'" :disabled="loading"
              :placeholder="view === 'recall' ? '输入对话中的问题' : view === 'graph' ? '实体或关系' : '搜索记忆正文'" />
          </label>
          <label v-if="view !== 'graph'">开始时间<input v-model="start" type="datetime-local" :disabled="loading"></label>
          <label v-if="view !== 'graph'">结束时间<input v-model="end" type="datetime-local" :disabled="loading"></label>
          <button class="primary" :disabled="(view !== 'list' && !scope) || loading || (view === 'recall' && !query)">
            {{ view === 'recall' ? '运行召回测试' : '应用筛选' }}
          </button>
        </form>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="scopeLoading || loading" role="status">正在读取…</p>
        <p v-else-if="view !== 'list' && !scope && !error">
          {{ person && !scopes.length ? '该档案暂无记忆。' : '请选择发言人及人格和会话。' }}
        </p>

        <div v-if="view === 'list' && list" class="results">
          <p>共 {{ list.total }} 条记忆</p>
          <article v-for="item in list.items" :key="item.id">
            <small>{{ item.person_name }} · {{ item.person_id }} · {{ item.persona }} · {{ item.room ? '群聊' : '私聊' }}</small>
            <br>
            <small>#{{ item.id }} · {{ formatDate(item.created) }} · {{ item.origin }} · {{ item.uid }}</small>
            <div class="content">{{ item.content }}</div>
            <button v-if="pending !== item.id" :disabled="loading" @click="pending = item.id"><Trash2 :size="14" />删除记录</button>
            <template v-else>
              <button @click="pending = undefined">取消</button>
              <button class="danger" @click="load(list.page, item)">确认永久删除</button>
            </template>
          </article>
        </div>

        <div v-if="view === 'graph' && graph" class="results">
          <p>共 {{ graph.total }} 条关系。选择节点查看记忆证据。</p>
          <div v-if="graph.items.length" class="graph" aria-label="知识图谱关系">
            <div class="graph-root">{{ graph.items[0].source }}</div>
            <ul class="branches">
              <li v-for="edge in graph.items" :key="edge.source_id + ':' + edge.relation + ':' + edge.target_id">
                <span class="relation">{{ edge.relation }} →</span>
                <button :aria-pressed="selected === edge" @click="selected = edge">{{ edge.target }}</button>
              </li>
            </ul>
          </div>
          <article v-if="selected">
            <h3>{{ selected.source }} · {{ selected.relation }} · {{ selected.target }}</h3>
            <p>{{ selected.evidence_count }} 条关联记忆 · 最近证据 #{{ selected.latest_id }}</p>
            <small>{{ formatDate(selected.created) }} · {{ selected.origin }} · {{ selected.uid }}</small>
            <div class="content">{{ selected.content }}</div>
          </article>
        </div>

        <div v-if="view === 'recall' && recall" class="results">
          <p>命中 {{ recall.items.length }} 条 · 上限 {{ recall.limit }} · {{ recallMode[recall.embedding_status] }}
            <span v-if="recall.rerank_status === 'available'"> · 已重排</span>
            <span v-else-if="recall.rerank_status === 'unavailable'"> · 重排不可用，保留融合排序</span>
          </p>
          <details v-if="recall.profile.length" class="recall-profile">
            <summary>查看当前画像</summary>
            <ul>
              <li v-for="fact in recall.profile" :key="fact.id + ':' + fact.relation + ':' + fact.value">
                {{ fact.relation }} · {{ fact.value }}
              </li>
            </ul>
          </details>
          <article v-for="(item, rank) in recall.items" :key="item.id">
            <small>第 {{ rank + 1 }} 名 · #{{ item.id }} · {{ formatDate(item.created) }} · {{ item.origin }} · {{ item.uid }}</small>
            <div class="content">{{ item.content }}</div>
            <details>
              <summary>查看评分</summary>
              <dl>
                <dt>RRF 综合分</dt><dd>{{ item.score?.toFixed(6) ?? '—' }}</dd>
                <dt>关键词 BM25</dt><dd>{{ item.bm25?.toFixed(4) ?? '未命中' }}</dd>
                <dt>向量余弦相似度</dt><dd>{{ item.cosine?.toFixed(4) ?? '未命中' }}</dd>
                <template v-if="recall.rerank_status === 'available'">
                  <dt>Rerank 分数</dt><dd>{{ item.rerank?.toFixed(4) ?? '未评分' }}</dd>
                </template>
              </dl>
            </details>
          </article>
        </div>

        <div v-if="view !== 'recall' && page && page.total > page.size" class="pagination" aria-label="结果分页">
          <button :disabled="loading || page.page <= 1" @click="load(page.page - 1)">上一页</button>
          <span>{{ page.page }} / {{ Math.ceil(page.total / page.size) }}</span>
          <button :disabled="loading || page.page * page.size >= page.total" @click="load(page.page + 1)">下一页</button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.memory { display: grid; gap: 14px; }
.memory-nav, .pagination { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.memory-nav button[aria-current='page'], .branches button[aria-pressed='true'] {
  background: var(--tint);
  color: var(--primary);
  border-color: var(--primary);
}
.memory-panel { padding: clamp(14px, 3vw, 24px); min-width: 0; }
.memory-settings { max-width: 690px; }
.memory-settings form { display: grid; gap: 10px; margin-top: 14px; }
.memory-settings button, .filters-form button { justify-self: start; }
.scope-fields, .filters-form {
  display: grid;
  align-items: end;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 12px;
}
.filters-form, .results, .pagination { margin-top: 16px; }
p, small { color: var(--sub); font-size: 13px; }
p { margin: 8px 0; }
.results article { display: block; border-top: 1px solid var(--border); padding: 12px 0; }
.content { white-space: pre-wrap; margin: 8px 0; overflow-wrap: anywhere; }
.graph { border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
.graph-root { display: inline-block; background: var(--tint); color: var(--primary); padding: 7px 12px; border-radius: 8px; }
.branches { list-style: none; margin: 0 0 0 16px; padding: 10px 0 0 16px; border-left: 2px solid var(--border); }
.branches li { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }
.branches li::before { content: ''; width: 14px; border-top: 2px solid var(--border); margin-left: -16px; }
.relation { color: var(--sub); }
summary { cursor: pointer; }
dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 12px; }
dd { margin: 0; }
</style>
