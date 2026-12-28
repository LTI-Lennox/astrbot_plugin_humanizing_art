<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { NSelect } from 'naive-ui'
import { call, message, type Records } from './api'

type Settings = Records['settings']
type Model = { id: string; model: string }
type Kind = 'embedding' | 'rerank' | 'llm'
type Key = 'memory_provider' | 'memory_rerank_provider' | 'memory_llm_provider' | 'memory_llm_fallbacks'
const props = defineProps<{ settings: Settings; busy: boolean }>()
const emit = defineEmits<{ change: [key: Key, value: string | string[]] }>()
const catalog = ref<Record<Kind, Model[]>>()
const loading = ref(false)
const error = ref('')
const fields = [
  { key: 'memory_provider', kind: 'embedding', label: 'Embedding 模型', off: '关闭向量检索', hint: '对新记忆和查询生成向量。历史向量只在模型 ID 和维度匹配时参与检索。' },
  { key: 'memory_rerank_provider', kind: 'rerank', label: 'Rerank 模型', off: '保留融合排序', hint: '对当前可见范围内命中的记忆重排。调用失败时保留融合排序。' },
  { key: 'memory_llm_provider', kind: 'llm', label: '记忆整理 LLM', off: '仅使用本地规则', hint: '从新消息提取自述事实，补充画像和图谱。' },
] as const

function options(kind: Kind, saved: string[], exclude = '') {
  const available = (catalog.value?.[kind] ?? [])
    .filter(model => model.id !== exclude)
    .map(model => ({ value: model.id, label: model.model && model.model !== model.id ? model.model + ' · ' + model.id : model.id }))
  for (const id of saved) {
    if (id && !available.some(model => model.value === id)) {
      available.push({ value: id, label: id + ' · 当前不可用' })
    }
  }
  return available
}

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    catalog.value = await call<Record<Kind, Model[]>>('memory_models')
  } catch (e) {
    catalog.value = undefined
    error.value = message(e)
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <section class="model-settings" aria-labelledby="memory-provider-title">
    <div class="model-heading">
      <h3 id="memory-provider-title">模型提供商</h3>
      <button type="button" :disabled="loading || busy" @click="refresh">刷新模型列表</button>
    </div>
    <p>下拉列表来自 AstrBot 中已启用的模型。选择后立即保存。</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-else-if="loading" role="status">正在读取模型…</p>
    <label v-for="field in fields" :key="field.key">
      {{ field.label }}
      <n-select
        :aria-label="field.label"
        :value="props.settings[field.key]"
        :options="[{ value: '', label: field.off }, ...options(field.kind, [props.settings[field.key]])]"
        :disabled="busy || loading || !catalog"
        filterable
        @update:value="value => emit('change', field.key, value)"
      />
      <small>{{ field.hint }}</small>
    </label>
    <label>
      备用 LLM（最多三个）
      <n-select
        aria-label="备用 LLM"
        :value="props.settings.memory_llm_fallbacks"
        :options="options('llm', props.settings.memory_llm_fallbacks, props.settings.memory_llm_provider)"
        :disabled="busy || loading || !catalog || !props.settings.memory_llm_provider"
        multiple filterable clearable placeholder="按回退顺序选择"
        @update:value="value => emit('change', 'memory_llm_fallbacks', value)"
      />
      <small>主 LLM 调用失败时按选择顺序尝试。取消选择后重新添加可调整顺序。</small>
    </label>
  </section>
</template>

<style scoped>
.model-settings { border-top: 1px solid var(--border); margin-top: 20px; padding-top: 16px; }
.model-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
label { display: grid; gap: 6px; margin-top: 12px; }
p, small { color: var(--sub); font-size: 13px; }
p { margin: 8px 0; }
</style>
