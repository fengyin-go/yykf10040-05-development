<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 模板拆除专用：当班时段能否保留查询 -->
    <form v-if="meta.key === 'formwork'" class="filter-bar" data-testid="slot-panel" @submit.prevent="checkSlot">
      <label class="filter-item">
        <span>查询当班时段是否可领</span>
        <input v-model="slotQuery.slot" data-testid="slot-input" placeholder="如 2026-12-02 早班" required />
      </label>
      <label class="filter-item">
        <span>拆除部位（同区对照，可选）</span>
        <input v-model="slotQuery.location" data-testid="slot-location" placeholder="如 S3" />
      </label>
      <button class="btn" data-testid="slot-query" type="submit">查询时段</button>
      <span v-if="slotResult" :class="['slot-result', slotResult.ok ? 'ok' : 'warn']" data-testid="slot-result">
        {{ slotResult.message }}
      </span>
    </form>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ displayValue(row[column]) }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in availableActions(row)"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredFields.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 动作参数弹窗：送审选报告、复测登记、班次调整等 -->
    <div v-if="actionModal.show" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ actionModal.action }} · {{ actionModal.row?.申请编号 || actionModal.row?.报告编号 || actionModal.row?.id }}</h3>

        <template v-if="actionModal.action === '送审拆模申请'">
          <label class="create-field">
            <span>拆除部位</span>
            <input :value="actionModal.row?.拆除部位" disabled />
          </label>
          <label class="create-field">
            <span>选择本部位仍有效的试块报告（强度阈值 75%）</span>
            <select v-model="actionParams.依据报告编号" data-testid="param-依据报告编号" required>
              <option value="" disabled>请选择报告</option>
              <option v-for="report in candidateList" :key="String(report.id)" :value="String(report.报告编号)">
                {{ report.报告编号 }}｜{{ report.试块编号 }}｜强度 {{ report.强度百分比 }}%｜{{ report.检测日期 }}
              </option>
            </select>
          </label>
          <p v-if="!candidateList.length" class="error-text">
            本部位暂无仍有效报告，不能送审；请先在检测报告完成复测并确认。
          </p>
          <label class="create-field">
            <span>预定当班时段（可选）</span>
            <input v-model="actionParams.预定班次" data-testid="param-预定班次" placeholder="如 2026-12-03 早班" />
          </label>
          <label class="create-field">
            <span>预定人数（可选）</span>
            <input v-model="actionParams.预定人数" data-testid="param-预定人数" placeholder="如 8" />
          </label>
        </template>

        <template v-else-if="actionModal.action === '发起复测'">
          <label class="create-field">
            <span>复测强度百分比</span>
            <input v-model="actionParams.强度百分比" data-testid="param-强度百分比" placeholder="如 71" required />
          </label>
          <label class="create-field">
            <span>检测日期</span>
            <input v-model="actionParams.检测日期" data-testid="param-检测日期" placeholder="如 2026-12-01" />
          </label>
          <p class="form-hint">提交后原报告立即失效，生成一份「复测中」报告，复测结果确认后才可再作为许可依据。</p>
        </template>

        <template v-else-if="actionModal.action === '另约班次'">
          <label class="create-field">
            <span>另约当班时段</span>
            <input v-model="actionParams.预定班次" data-testid="param-预定班次" required />
          </label>
          <label class="create-field">
            <span>预定人数（可选）</span>
            <input v-model="actionParams.预定人数" data-testid="param-预定人数" />
          </label>
        </template>

        <template v-else-if="actionModal.action === '不予许可'">
          <label class="create-field">
            <span>不予许可原因</span>
            <input v-model="actionParams.原因" data-testid="param-原因" placeholder="如 强度依据不满足放行标准" />
          </label>
        </template>

        <template v-else-if="actionModal.action === '执行拆除'">
          <div v-if="basisResult" :class="['basis-box', basisResult.ok ? 'ok' : 'warn']" data-testid="basis-result">
            <strong>当前许可依据核对：{{ basisResult.ok ? '可拆除' : '不可拆除' }}</strong>
            <dl v-if="basisEntry" class="basis-detail">
              <div><dt>许可回执</dt><dd>{{ basisEntry.许可回执编号 || '—' }}</dd></div>
              <div><dt>依据报告</dt><dd>{{ basisEntry.依据报告编号 || '—' }}</dd></div>
              <div><dt>依据强度</dt><dd>{{ basisEntry.依据强度 || '—' }}</dd></div>
              <div><dt>报告仍有效</dt><dd>{{ basisEntry.报告仍有效 ? '是' : '否' }}</dd></div>
            </dl>
            <p v-if="basisResult.message">{{ basisResult.message }}</p>
          </div>
          <label class="create-field">
            <span>拆除结果备注</span>
            <input v-model="actionParams.拆除结果" data-testid="param-拆除结果" placeholder="已按许可回执完成拆除" />
          </label>
        </template>

        <p v-else class="form-hint">{{ confirmHint(actionModal.action) }}</p>

        <div class="page-actions">
          <button class="btn" type="button" @click="closeActionModal">取消</button>
          <button
            class="btn primary"
            data-testid="submit-action"
            type="submit"
            :disabled="acting || (actionModal.action === '执行拆除' && basisResult !== null && !basisResult.ok)"
          >
            {{ acting ? '提交中…' : '确认执行' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  candidateReports,
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  permitBasis,
  runAction as applyAction,
  slotStatus,
} from '@/api/backend-service'
import type { ActionResult, EntryRow, PermitBasis } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

// 系统生成/只读字段，登记时不要求手工填写。
const READONLY_FIELDS = new Set([
  '申请编号', '依据强度', '许可回执编号', '拆除结果', '许可阻塞原因', '登记编号', '有效', '复测原报告',
])
const createFields = computed(() => meta.fields.filter((field) => !READONLY_FIELDS.has(field)))
const requiredFields = computed(() => meta.requiredFields ?? meta.fields.slice(0, 3))

function displayValue(value: string | number | boolean | undefined): string {
  if (value === undefined || value === null || value === '') return '—'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return String(value)
}

// 动作在什么状态下可执行，避免把不适用动作铺给用户。
const ACTION_AVAILABILITY: Record<string, string[]> = {
  送审拆模申请: ['草稿', '待提交', '监理办理中', '已撤回', '不予许可', '已失效'],
  撤回申请: ['待提交', '监理办理中'],
  监理受理: ['待提交'],
  出具许可回执: ['监理办理中'],
  不予许可: ['监理办理中'],
  执行拆除: ['已许可', '已拆除'],
  释放人手: ['草稿', '待提交', '监理办理中', '已许可', '不予许可', '已撤回'],
  另约班次: ['草稿', '待提交', '监理办理中', '已许可', '不予许可', '已撤回'],
  提交报告: ['草稿', '待确认'],
  提交确认: ['草稿', '待确认'],
  撤回记录: ['草稿', '待确认'],
  发起复测: ['已确认'],
  复测结果登记: ['复测中'],
}

function availableActions(row: EntryRow): string[] {
  return meta.actions.filter((action) => {
    const allowed = ACTION_AVAILABILITY[action]
    return !allowed || allowed.includes(String(row.status))
  })
}

const stats = computed(() => {
  if (props.moduleKey === 'formwork') {
    return [
      { label: meta.metrics[0], value: total.value },
      { label: meta.metrics[1], value: rows.value.filter((row) => row.status === '监理办理中').length },
      {
        label: meta.metrics[2],
        value: rows.value.filter((row) => ['已许可', '已拆除'].includes(String(row.status))).length,
      },
    ]
  }
  if (props.moduleKey === 'test_report') {
    return [
      { label: meta.metrics[0], value: total.value },
      { label: meta.metrics[1], value: rows.value.filter((row) => row.pending).length },
      { label: meta.metrics[2], value: rows.value.filter((row) => row.status === '已确认').length },
    ]
  }
  return [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
    {
      label: meta.metrics[2],
      value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
    },
  ]
})
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// -- 当班时段查询 ----------------------------------------------------------
const slotQuery = ref({ slot: '', location: '' })
const slotResult = ref<ActionResult | null>(null)

async function checkSlot() {
  errorMessage.value = ''
  try {
    slotResult.value = await slotStatus(slotQuery.value.slot, slotQuery.value.location)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '时段查询失败'
  }
}

// -- 动作参数弹窗 ----------------------------------------------------------
const actionModal = ref<{ show: boolean; action: string; row: EntryRow | null }>({
  show: false,
  action: '',
  row: null,
})
const actionParams = ref<Record<string, string>>({})
const candidateList = ref<EntryRow[]>([])
const basisResult = ref<ActionResult | null>(null)
const basisEntry = computed<PermitBasis | null>(() =>
  basisResult.value?.entry && !('items' in basisResult.value.entry)
    ? (basisResult.value.entry as PermitBasis)
    : null,
)
const acting = ref(false)

const PARAM_ACTIONS = new Set(['送审拆模申请', '发起复测', '另约班次', '不予许可', '执行拆除'])

const ACTION_HINTS: Record<string, string> = {
  撤回申请: '撤回后申请回到已撤回，可调整依据或班次后重新送审；同轮拆除仍只生效一笔。',
  监理受理: '受理前系统会复核依据报告仍有效、强度仍达 75% 阈值。',
  出具许可回执: '办理期间依据失效或强度回落的，回执不能出具，办理结果同步检测报告待办。',
  释放人手: '释放后预定时段可被其他申请领取；实际开工仍需核对当前许可依据。',
  复测结果登记: '确认后复测报告转为已确认并恢复有效，原报告保持已失效留痕。',
}

function confirmHint(action: string): string {
  return ACTION_HINTS[action] ?? `确认执行「${action}」？`
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  if (!PARAM_ACTIONS.has(action)) {
    try {
      const result = await applyAction(meta.key, Number(row.id), action)
      if (!result.ok) throw new Error(result.message)
      await reload()
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '操作失败'
    }
    return
  }
  actionModal.value = { show: true, action, row }
  actionParams.value = {}
  candidateList.value = []
  basisResult.value = null
  if (action === '送审拆模申请') {
    try {
      const result = await candidateReports(String(row.拆除部位 ?? ''))
      const payload = result.entry
      candidateList.value = payload && 'items' in payload ? (payload.items as EntryRow[]) : []
      if (!result.ok) errorMessage.value = result.message
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '候选报告读取失败'
    }
  } else if (action === '执行拆除') {
    try {
      basisResult.value = await permitBasis(Number(row.id))
    } catch (error) {
      errorMessage.value = error instanceof Error ? error.message : '许可依据核对失败'
    }
  }
}

function closeActionModal() {
  actionModal.value = { show: false, action: '', row: null }
  actionParams.value = {}
  basisResult.value = null
}

async function submitAction() {
  if (!actionModal.value.row) return
  acting.value = true
  errorMessage.value = ''
  try {
    const result = await applyAction(
      meta.key,
      Number(actionModal.value.row.id),
      actionModal.value.action,
      actionParams.value,
    )
    if (!result.ok) throw new Error(result.message)
    closeActionModal()
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    acting.value = false
  }
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.value.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.slot-result {
  font-size: 13px;
  padding: 6px 10px;
  border-radius: 6px;
}
.slot-result.ok,
.basis-box.ok {
  color: #176a4b;
  background: #e3f4ea;
  border: 1px solid #9fd4b6;
}
.slot-result.warn,
.basis-box.warn {
  color: #9a2f1d;
  background: #fdece8;
  border: 1px solid #f0b5a6;
}
.basis-box {
  padding: 10px 12px;
  border-radius: 8px;
  margin-bottom: 12px;
  font-size: 13px;
}
.basis-detail {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 12px;
  margin: 8px 0;
}
.basis-detail dt {
  color: var(--muted);
  font-size: 12px;
}
.basis-detail dd {
  margin: 0 0 4px;
}
.form-hint {
  color: var(--muted);
  font-size: 12px;
  background: #f4f7f5;
  border-radius: 6px;
  padding: 8px 10px;
}
select {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
}
</style>
