<script setup lang="ts">
import { release } from './release'
import CreationPanel from './CreationPanel.vue'
import AppearancePlanner from './AppearancePlanner.vue'
import AppearancePanel from './AppearancePanel.vue'
import SchedulePanel from './SchedulePanel.vue'
import SoulPanel from './SoulPanel.vue'
import MemoryPanel from './MemoryPanel.vue'
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { NConfigProvider, NModal, NSelect, NSwitch, darkTheme, zhCN } from 'naive-ui'
import {
  Plus,
  Search,
  RefreshCw,
  Fingerprint,
  Brain,
  Heart,
  CalendarDays,
  Camera,
  Palette,
  UserRound,
  UsersRound,
  Link2,
  ShieldCheck,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
  PencilLine,
  GitMerge,
  X,
  Trash2,
  CircleCheck,
  ArrowRight,
  Info,
} from 'lucide-vue-next'
import {
  bridge,
  call,
  message,
  modes,
  sources,
  type Binding,
  type Match,
  type Person,
  type Records,
} from './api'

const modules = [
  { id: 'identity', label: '身份识别', icon: ShieldCheck },
  { id: 'memory', label: '长期记忆', icon: Brain },
  { id: 'soul', label: '魂', icon: Heart },
  { id: 'schedule', label: '日程', icon: CalendarDays },
  { id: 'appearance', label: '外貌', icon: Camera },
  { id: 'creation', label: '创作', icon: Palette },
] as const
type Module = (typeof modules)[number]['id']
const activeModule = ref<Module>()
const switchingModule = ref(false)
const data = ref<Records>(),
  dark = ref(false),
  ready = ref(false),
  loading = ref(false)
const query = ref(''),
  kind = ref('all'),
  memoryQuery = ref(''),
  error = ref(''),
  notice = ref('')
const tabs = computed(() => [
  ['all', '全部', data.value?.total],
  ['manual', '手动', data.value?.manual],
  ['auto', '自动', data.value ? data.value.total - data.value.manual : 0],
])
let seq = 0,
  debounce: number,
  timer: number,
  unsubscribe: (() => void) | undefined
async function refresh(page = 1) {
  const id = ++seq
  loading.value = true
  error.value = ''
  try {
    const identity = activeModule.value === 'identity'
    const res = await call<Records>('list', {
      query: identity ? query.value : memoryQuery.value,
      kind: identity ? kind.value : 'all',
      page,
    })
    if (id === seq) data.value = res
  } catch (e) {
    if (id === seq) error.value = message(e)
  } finally {
    if (id === seq) loading.value = false
  }
}
async function selectModule(module: Module) {
  if (module === activeModule.value || switchingModule.value) return
  switchingModule.value = true
  try {
    await call('dashboard_page', { page: module })
    clearTimeout(debounce)
    activeModule.value = module
    data.value = undefined
    settingError.value = ''
    await refresh()
  } catch (e) {
    error.value = message(e)
  } finally {
    switchingModule.value = false
  }
}

watch([query, memoryQuery], () => {
  clearTimeout(debounce)
  debounce = window.setTimeout(() => refresh(), 250)
})
watch(kind, () => refresh())
onMounted(async () => {
  if (!bridge) {
    error.value = '请从 AstrBot 扩展功能打开「活人术」'
    return
  }
  try {
    const context = await bridge.ready()
    dark.value = !!context.isDark
    unsubscribe = bridge.onContext((c) => {
      dark.value = !!c.isDark
    })
    const saved = await call<{ page: Module }>('dashboard_page')
    activeModule.value = modules.find((module) => module.id === saved.page)?.id ?? 'identity'
    ready.value = true
    await refresh()
  } catch (e) {
    error.value = message(e)
  }
})
onUnmounted(() => {
  clearTimeout(timer)
  clearTimeout(debounce)
  unsubscribe?.()
})

const test = ref({ umo: '', uid: '', nickname: '' }),
  result = ref<Match>(),
  testError = ref(''),
  testing = ref(false)
watch(
  test,
  () => {
    result.value = undefined
    testError.value = ''
  },
  { deep: true },
)
async function preview() {
  testing.value = true
  testError.value = ''
  result.value = undefined
  const snapshot = { ...test.value }
  try {
    const res = await call<Match>('preview', snapshot)
    if (JSON.stringify(snapshot) === JSON.stringify(test.value)) result.value = res
  } catch (e) {
    testError.value = message(e)
  } finally {
    testing.value = false
  }
}

const settingBusy = ref(false)
const settingError = ref('')
const switches = [
  ['auto_register', '自动建档', '按私聊 UMO 或群聊 UMO 与 UID 建档'],
  ['nickname_check', '昵称检测', '与其他手动档案重名时提醒模型'],
  ['nickname_contains', '包含匹配', '也检查昵称中包含的姓名或别名（至少两字）'],
] as const
async function toggle(key: keyof Records['settings'], value: boolean | number | string | string[]) {
  if (!data.value || settingBusy.value) return
  settingBusy.value = true
  settingError.value = ''
  try {
    const expected = {
      ...data.value.settings,
      memory_llm_fallbacks: [...data.value.settings.memory_llm_fallbacks],
      soul_fallbacks: [...data.value.settings.soul_fallbacks],
    }
    const next = Array.isArray(value) ? [...value] : value
    const settings = await call<Records['settings']>('setting', { key, value: next, expected })
    data.value.settings = settings
    result.value = undefined
    notice.value = '设置已保存'
    clearTimeout(timer)
    timer = window.setTimeout(() => (notice.value = ''), 1800)
  } catch (e) {
    settingError.value = message(e)
    await refresh(data.value.page)
  } finally {
    settingBusy.value = false
  }
}

const toDelete = ref<Person>()
const deleteBusy = ref(false)
const deleteError = ref('')
function confirmDelete(person: Person) {
  deleteError.value = ''
  toDelete.value = person
}
async function deletePerson() {
  const person = toDelete.value
  if (!person || deleteBusy.value) return
  deleteBusy.value = true
  deleteError.value = ''
  try {
    await call('delete', { person_id: person.person_id, revision: person.revision })
    toDelete.value = undefined
    result.value = undefined
    await refresh(data.value?.page)
  } catch (e) {
    deleteError.value = message(e)
    await refresh(data.value?.page)
  } finally {
    deleteBusy.value = false
  }
}

const modal = ref(false),
  mergeMode = ref(false),
  saving = ref(false),
  formError = ref('')
const bindingModes = [
  { label: '平台 + UID', value: 'account' },
  { label: '私聊 UMO', value: 'origin' },
  { label: 'UMO + UID', value: 'combined' },
]
function emptyRule() {
  return { platform: '', uid: '', umo: '', mode: 'account' }
}
function rule(b: Binding) {
  return { ...b, mode: b.umo ? (b.uid ? 'combined' : 'origin') : 'account' }
}
const original = ref<Person>(),
  name = ref(''),
  aliases = ref(''),
  key = ref(''),
  rules = ref([emptyRule()])
const target = ref<string | null>(null),
  choices = ref<Person[]>([]),
  finding = ref(false)
const selected = computed(() => choices.value.find((p) => p.person_id === target.value))
const confirm = ref(false)
function resetFilters() {
  query.value = ''
  kind.value = 'all'
}
function removeBinding(index: number) {
  rules.value.splice(index, 1)
  confirm.value = false
}
const removed = computed(
  () =>
    original.value?.bindings.filter(
      (b) => !rules.value.some((r) => r.umo === b.umo && r.uid === b.uid && (b.umo || r.platform === b.platform)),
    ) ?? [],
)
function edit(p?: Person, merge = false) {
  original.value = p
  mergeMode.value = merge
  formError.value = ''
  confirm.value = false
  key.value = p?.person_id || ''
  name.value = p?.automatic ? '' : p?.name || ''
  aliases.value = p?.aliases.join('，') || ''
  rules.value = p ? p.bindings.map(rule) : [emptyRule()]
  target.value = null
  choices.value = []
  if (merge) void findTarget('')
  modal.value = true
}
let findSeq = 0
async function findTarget(q: string) {
  const id = ++findSeq
  finding.value = true
  try {
    const records = await call<Records>('list', { query: q, kind: 'manual' })
    if (id === findSeq)
      choices.value = records.profiles.filter((p) => p.person_id !== original.value?.person_id)
  } catch (e) {
    formError.value = message(e)
  } finally {
    if (id === findSeq) finding.value = false
  }
}
async function save() {
  if (saving.value) return
  saving.value = true
  formError.value = ''
  try {
    const from = original.value
    if (mergeMode.value) {
      const to = selected.value
      if (!from || !to || !confirm.value) throw new Error('请确认两个档案属于同一人')
      await call('merge', {
        source: from.person_id,
        source_revision: from.revision,
        target: to.person_id,
        target_revision: to.revision,
      })
    } else {
      if (removed.value.length && !confirm.value) throw new Error('请核对并确认解绑的来源')
      const bindings = rules.value.map(({ mode, platform, uid, umo }) => ({
        platform: mode === 'account' ? platform.trim() : '',
        uid: mode === 'origin' ? '' : uid.trim(),
        umo: mode === 'account' ? '' : umo.trim(),
      }))
      if (
        rules.value.some(
          (r) => (r.mode !== 'account' && !r.umo.trim()) || (r.mode !== 'origin' && !r.uid.trim()),
        )
      )
        throw new Error('请完整填写绑定，或移除空行')
      await call('save', {
        person_id: key.value.trim(),
        revision: from?.revision,
        name: name.value.trim(),
        aliases: aliases.value
          .split(/[，,、]/)
          .map((a) => a.trim())
          .filter(Boolean),
        bindings,
      })
    }
    modal.value = false
    notice.value = mergeMode.value ? '已合并档案' : '档案已保存'
    clearTimeout(timer)
    timer = window.setTimeout(() => (notice.value = ''), 3000)
    result.value = undefined
    resetFilters()
    await refresh()
  } catch (e) {
    formError.value = message(e)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-config-provider
    :theme="dark ? darkTheme : null"
    :locale="zhCN"
    :theme-overrides="{
      common: { primaryColor: '#157561', primaryColorHover: '#21846f', borderRadius: '9px' },
    }"
  >
    <div class="shell" :class="{ dark }">
      <main>
        <header>
          <div class="brand">
            <span class="logo"><Fingerprint :size="25" /></span>
            <div class="brand-info">
              <span>活人术</span>
              <div class="release-info" aria-label="版本和更新时间">
                <span>v{{ release.version }}</span>
                <time :datetime="release.updated">更新于 {{ release.updated }}</time>
              </div>
            </div>
          </div>
          <div class="actions">
            <button
              title="刷新档案"
              aria-label="刷新档案"
              class="square"
              :disabled="!ready || loading"
              @click="refresh(data?.page)"
            >
              <RefreshCw :size="17" :class="{ spin: loading }" />
            </button>
            <button v-if="activeModule === 'identity'" class="primary" :disabled="!ready" @click="edit()">
              <Plus :size="18" />新建档案
            </button>
          </div>
        </header>
        <nav class="module-nav" aria-label="功能页面">
          <button
            v-for="module in modules"
            :key="module.id"
            type="button"
            :disabled="!ready || settingBusy || switchingModule"
            :aria-current="activeModule === module.id ? 'page' : undefined"
            @click="selectModule(module.id)"
          >
            <component :is="module.icon" :size="18" />
            {{ module.label }}
          </button>
        </nav>
        <div v-if="error" class="error" role="alert">{{ error }}</div>
        <div v-if="notice" class="toast" role="status"><CircleCheck :size="17" />{{ notice }}</div>
        <section v-if="activeModule === 'memory'" aria-labelledby="memory-heading">
          <div class="intro"><h1 id="memory-heading">长期记忆</h1></div>
          <MemoryPanel
            v-if="data"
            v-model:person-query="memoryQuery"
            :settings="data.settings"
            :busy="settingBusy || loading"
            :error="settingError"
            :records="data"
            @change="toggle"
            @page="refresh"
          />
          <p v-else-if="!error" role="status" class="empty">正在读取记忆设置…</p>
        </section>
        <section v-else-if="activeModule === 'creation'">
          <div class="intro"><h1>创作</h1></div>
          <CreationPanel v-if="data" :settings="data.settings"
            :busy="settingBusy || loading" :error="settingError" @change="toggle" />
        </section>
        <section v-else-if="activeModule === 'appearance'">
          <div class="intro"><h1>外貌</h1></div>
          <AppearancePlanner v-if="data" />
          <details class="appearance-legacy" style="margin-top: 16px">
            <summary>自拍接口与旧版参考图</summary>
            <AppearancePanel v-if="data" :settings="data.settings"
              :busy="settingBusy || loading" :error="settingError" @change="toggle" />
          </details>
        </section>
        <section v-else-if="activeModule === 'schedule'">
          <div class="intro"><h1>日程</h1></div>
          <SchedulePanel v-if="data" :settings="data.settings"
            :busy="settingBusy || loading" :error="settingError" @change="toggle" />
        </section>
        <section v-else-if="activeModule === 'soul'">
          <div class="intro"><h1>魂</h1></div>
          <SoulPanel v-if="data" :settings="data.settings" :busy="settingBusy || loading"
            :error="settingError" @change="toggle" />
        </section>
        <template v-else-if="activeModule === 'identity'">
          <section class="intro">
            <div>
              <h1>身份档案</h1>
              <p>将同一人的不同账号和会话关联到一个身份。</p>
            </div>
            <div class="stats">
              <div>
                <span><UsersRound />档案总数</span><b>{{ data?.total ?? '—' }}</b>
              </div>
              <div>
                <span><Link2 />绑定来源</span><b>{{ data?.bindings ?? '—' }}</b>
              </div>
              <div>
                <span><UserRound />手动确认</span><b>{{ data?.manual ?? '—' }}</b>
              </div>
            </div>
          </section>
          <div class="grid">
            <section class="panel directory">
              <div class="filters">
                <div class="tabs">
                  <button
                    v-for="[k, title, n] in tabs"
                    :key="String(k)"
                    :class="{ active: kind === k }"
                    @click="kind = String(k)"
                  >
                    {{ title }} <small>{{ n }}</small>
                  </button>
                </div>
                <label class="search"
                  ><Search :size="16" /><input
                    type="search"
                    v-model="query"
                    aria-label="搜索档案"
                    placeholder="搜索姓名、ID 或 UMO"
                    maxlength="256"
                /></label>
              </div>
              <div v-if="data?.profiles.length">
                <article v-for="p in data.profiles" :key="p.person_id">
                  <span class="avatar" :class="{ auto: p.automatic }"
                    ><UserRound v-if="p.automatic" :size="21" /><template v-else>{{
                      Array.from(p.name)[0]
                    }}</template></span
                  >
                  <div class="record">
                    <div class="title">
                      <strong>{{ p.name }}</strong
                      ><span class="tag" :class="{ auto: p.automatic }">{{
                        p.automatic ? '自动' : '手动'
                      }}</span>
                    </div>
                    <div class="id">{{ p.person_id }}</div>
                    <p v-if="p.aliases.length">别名 · {{ p.aliases.join('、') }}</p>
                    <div class="sources">
                      <code v-for="b in p.bindings" :key="JSON.stringify(b)">{{ sources(b) }}</code
                      ><em v-if="!p.bindings.length">暂无绑定</em>
                    </div>
                  </div>
                  <div class="rowactions">
                    <button @click="edit(p)" :aria-label="'编辑 ' + p.name" title="编辑档案">
                      <PencilLine :size="16" /><span>编辑</span>
                    </button>
                    <button @click="edit(p, true)" :aria-label="'合并 ' + p.name" title="合并到其他档案">
                      <GitMerge :size="16" /><span>合并</span>
                    </button>
                    <button @click="confirmDelete(p)" :aria-label="'删除 ' + p.name" title="删除档案">
                      <Trash2 :size="16" /><span>删除</span>
                    </button>
                  </div>
                </article>
                <footer v-if="data.count > data.size">
                  <span>共 {{ data.count }} 份档案</span>
                  <div class="actions">
                    <button
                      class="square"
                      aria-label="上一页"
                      :disabled="data.page <= 1"
                      @click="refresh(data.page - 1)"
                    >
                      <ChevronLeft :size="16" />
                    </button>
                    {{ data.page }} / {{ Math.ceil(data.count / data.size) }}
                    <button
                      class="square"
                      aria-label="下一页"
                      :disabled="data.page * data.size >= data.count"
                      @click="refresh(data.page + 1)"
                    >
                      <ChevronRight :size="16" />
                    </button>
                  </div>
                </footer>
              </div>
              <div class="empty" v-else-if="data">
                <div class="art">
                  <div><UserRound :size="28" /></div>
                  <div><Link2 :size="24" /></div>
                </div>
                <h3>{{ data.total ? '没有符合条件的档案' : '还没有身份档案' }}</h3>
                <p>
                  {{
                    data.total
                      ? '试试其他关键词或切换筛选条件。'
                      : '可手动关联账号，也可以从私聊发送 /活人识别 获取来源。'
                  }}
                </p>
                <button v-if="!data.total" @click="edit()"><Plus :size="16" />新建第一份档案</button>
                <button v-else @click="resetFilters">查看全部</button>
              </div>
              <div v-else class="empty">{{ error ? '暂时无法读取档案' : '正在连接 AstrBot…' }}</div>
            </section>

            <aside>
              <section class="panel side">
                <h2><FlaskConical />识别测试</h2>
                <p>预览匹配结果，不会生成新档案。</p>
                <form @submit.prevent="preview">
                  <label
                    >会话 UMO<input v-model.trim="test.umo" required placeholder="qq:FriendMessage:10001"
                  /></label>
                  <label
                    >发送者 UID <small>仅测试私聊 UMO 时可留空</small
                    ><input v-model.trim="test.uid" placeholder="10001"
                  /></label>
                  <label
                    >昵称 <small>选填</small><input v-model="test.nickname" placeholder="测试昵称冒用"
                  /></label>
                  <button class="test" :disabled="!ready || testing">
                    测试识别 <ArrowRight :size="16" />
                  </button>
                </form>
                <div v-if="testError" class="error">{{ testError }}</div>
                <div v-if="result" class="result" role="status">
                  <b>{{ modes[result.match] }}</b>
                  <div>{{ result.person_id }}</div>
                  <div v-if="result.uid && !test.uid">从 UMO 解析的 UID · {{ result.uid }}</div>
                  <span v-if="result.warning === 'exact'">昵称与其他档案重名</span>
                  <span v-if="result.warning === 'contains'">昵称含其他档案名称</span>
                </div>
              </section>
              <section class="panel side" v-if="data">
                <h2><ShieldCheck />识别设置</h2>
                <div class="setting" v-for="[key, label, detail] in switches" :key="key">
                  <div>{{ label }}<p>{{ detail }}</p></div>
                  <n-switch
                    :aria-label="label"
                    :aria-disabled="settingBusy || loading || (key === 'nickname_contains' && !data.settings.nickname_check)"
                    :value="data.settings[key]"
                    :disabled="settingBusy || loading || (key === 'nickname_contains' && !data.settings.nickname_check)"
                    @update:value="value => toggle(key, value)"
                  />
                </div>
                <div v-if="settingError" role="alert" class="error">{{ settingError }}</div>
                <p class="hint"><Info :size="15" />{{ settingBusy ? '正在保存…' : '更改自动保存，对后续消息生效。' }}</p>
              </section>
            </aside>
          </div>
        </template>
      </main>
    </div>
    <n-modal :show="!!toDelete" :mask-closable="false" :close-on-esc="false">
      <div class="dialog" :class="{ dark }" role="dialog" aria-modal="true" aria-label="删除档案">
        <header><h2>删除档案</h2></header>
        <div class="formbody">
          <p>删除「{{ toDelete?.name }}」及其全部记忆、绑定和合并记录。此操作无法撤销。</p>
          <p v-if="data?.settings.auto_register">自动建档已开启。下次收到该来源的消息时，可能重新生成档案。</p>
        </div>
        <div v-if="deleteError" role="alert" class="error">{{ deleteError }}</div>
        <footer>
          <button :disabled="deleteBusy" @click="toDelete = undefined">取消</button>
          <button class="danger" :disabled="deleteBusy" @click="deletePerson">
            {{ deleteBusy ? '正在删除…' : '确认删除' }}
          </button>
        </footer>
      </div>
    </n-modal>
    <n-modal v-model:show="modal" :mask-closable="false" :close-on-esc="!saving">
      <div class="dialog" :class="{ dark }" role="dialog" aria-modal="true" aria-label="身份档案">
        <header>
          <h2>{{ mergeMode ? '合并档案' : original ? '编辑档案' : '新建档案' }}</h2>
          <button class="square" aria-label="关闭" :disabled="saving" @click="modal = false">
            <X :size="17" />
          </button>
        </header>
        <form @submit.prevent="save">
          <div class="formbody" v-if="!mergeMode">
            <label
              >姓名<input v-model="name" required placeholder="用于识别的称呼" maxlength="64"
            /></label>
            <label
              >身份 ID <small>{{ original ? '保存后不可更改' : '选填，留空自动生成' }}</small
              ><input v-model="key" :disabled="!!original" placeholder="例如 person_001" maxlength="64"
            /></label>
            <label
              >别名 <small>选填</small><input v-model="aliases" placeholder="多个别名用逗号分隔"
            /></label>
            <div class="subhead">
              <h3>绑定来源</h3>
              <button type="button" @click="rules.push(emptyRule())"><Plus :size="15" />添加绑定</button>
            </div>
            <p>群聊请选「UMO + UID」。已自动建档的账号可通过合并关联。</p>
            <div class="binding" v-for="(r, i) in rules" :key="i">
              <div class="subhead">
                <n-select
                  :value="r.mode"
                  :options="bindingModes"
                  @update:value="
                    (m) => {
                      Object.assign(r, emptyRule(), { mode: m })
                      confirm = false
                    }
                  "
                />
                <button
                  type="button"
                  aria-label="移除此绑定"
                  @click="removeBinding(i)"
                >
                  <Trash2 :size="16" />
                </button>
              </div>
              <div class="inputs">
                <input
                  v-if="r.mode === 'account'"
                  v-model.trim="r.platform"
                  required
                  placeholder="平台实例 ID"
                  aria-label="平台实例 ID"
                />
                <input
                  v-else
                  v-model.trim="r.umo"
                  required
                  placeholder="完整会话 UMO"
                  aria-label="完整会话 UMO"
                />
                <input
                  v-if="r.mode !== 'origin'"
                  v-model.trim="r.uid"
                  required
                  placeholder="发送者 UID"
                  aria-label="绑定发送者 UID"
                />
              </div>
            </div>
            <label v-if="removed.length" class="confirm"
              ><input type="checkbox" v-model="confirm" required />确认解绑
              {{ removed.map(sources).join('、') }}</label
            >
          </div>
          <div v-else class="formbody">
            <h3>{{ original?.name }}</h3>
            <p>{{ original?.person_id }}</p>
            <div class="sources">
              <code v-for="b in original?.bindings" :key="JSON.stringify(b)">{{ sources(b) }}</code>
            </div>
            <label>合并到手动档案</label>
            <n-select
              filterable
              remote
              clearable
              :loading="finding"
              :value="target"
              placeholder="搜索目标姓名或 ID"
              :options="
                choices.map((p) => ({ label: p.name + ' · ' + p.person_id, value: p.person_id }))
              "
              @search="findTarget"
              @update:value="
                (v) => {
                  target = v
                  confirm = false
                }
              "
            />
            <p v-if="!selected">请先在目标档案中确认姓名并保存，再从这里选择它。</p>
            <div v-else class="sources">
              <code v-for="b in selected.bindings" :key="JSON.stringify(b)">{{ sources(b) }}</code>
            </div>
            <p>来源账号和手动别名将转入目标档案，原 ID 永久指向目标。此操作无法直接撤销。</p>
            <label class="confirm"
              ><input type="checkbox" v-model="confirm" required />我已确认两个档案属于同一人</label
            >
          </div>
          <div v-if="formError" role="alert" class="error">{{ formError }}</div>
          <footer>
            <button type="button" :disabled="saving" @click="modal = false">取消</button
            ><button class="primary" :disabled="saving || (mergeMode && !selected)">
              {{ saving ? '正在保存…' : mergeMode ? '确认合并' : '保存档案' }}
            </button>
          </footer>
        </form>
      </div>
    </n-modal>
  </n-config-provider>
</template>
