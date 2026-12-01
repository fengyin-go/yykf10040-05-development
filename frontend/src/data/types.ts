/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  requiredFields?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | { items: EntryRow[] } | Record<string, unknown> | null
}

export type PermitBasis = {
  可拆除: boolean
  申请编号?: string
  当前状态?: string
  许可回执编号?: string
  依据报告编号?: string
  依据强度?: string
  报告仍有效?: boolean
  原因?: string
}

export type SlotStatusResult = {
  预定班次: string
  可保留: boolean
  占用申请编号: string | null
  占用拆除部位: string | null
  占用申请状态: string | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
