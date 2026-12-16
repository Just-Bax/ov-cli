import { Icon, type IconShape } from '@/components/common/Icon'
import {
  CpuIcon,
  CubeIcon,
  Database01Icon,
  FileUploadIcon,
  Layers01Icon,
  Notification01Icon,
  Share08Icon,
  Table01Icon,
  TextAlignLeftIcon,
  ZapIcon,
} from '@hugeicons/core-free-icons'
import type { GraphNode, GraphNodeType, InstanceGraph } from '@shared/types.ts'
import { groupBy } from '@/lib/collections'

export const TYPES: Record<
  GraphNodeType,
  { label: string; plural: string; icon: IconShape; color: string }
> = {
  trackor_type: {
    label: 'Trackor type',
    plural: 'Trackor types',
    icon: Layers01Icon,
    color: '#1e88e5',
  },
  field: { label: 'Field', plural: 'Fields', icon: TextAlignLeftIcon, color: '#bf8f00' },
  rule: { label: 'Rule', plural: 'Rules', icon: ZapIcon, color: '#7e57c2' },
  automation: { label: 'Automation', plural: 'Automations', icon: CpuIcon, color: '#00897b' },
  import: { label: 'Import', plural: 'Imports', icon: FileUploadIcon, color: '#ef6c00' },
  report: { label: 'Report', plural: 'Reports', icon: Table01Icon, color: '#d81b60' },
  notification: {
    label: 'Notification',
    plural: 'Notifications',
    icon: Notification01Icon,
    color: '#3949ab',
  },
  workflow: { label: 'Workflow', plural: 'Workflows', icon: Share08Icon, color: '#43a047' },
  module: { label: 'Module', plural: 'Modules', icon: CubeIcon, color: '#6d4c41' },
  db_package: {
    label: 'DB package',
    plural: 'DB packages',
    icon: Database01Icon,
    color: '#00838f',
  },
}

export const FORMS: Record<GraphNodeType, string> = {
  trackor_type: '/admin/trackortypes/Form.do?id=',
  field: '/admin/configfields/Form.do?id=',
  rule: '/admin/rules/Form.do?id=',
  automation: '/admin/automation/Form.do?id=',
  import: '/admin/configimport/Form.do?id=',
  report: '/admin/reports/Form.do?id=',
  notification: '/admin/notifications/Form.do?id=',
  workflow: '/admin/wftemplate/Form.do?id=',
  module: '/admin/module/Form.do?id=',
  db_package: '/admin/dbpackage/Form.do?id=',
}

const LABELS: Record<string, [string, string]> = {
  parent_of: ['Parent of', 'Child of'],
  field_of: ['Field of', 'Fields'],
  points_to: ['Points to', 'Pointed to by'],
  on: ['Acts on', 'Acted on by'],
  triggered_by: ['Triggered by', 'Triggers'],
  loads: ['Loads', 'Loaded by'],
  runs: ['Runs', 'Run by'],
  uses: ['Uses in code', 'Used in code by'],
  calls: ['Calls', 'Called by'],
}

export interface Link {
  other: GraphNode
  kind: string
  out: boolean
  code: boolean
}

export interface Index {
  byId: Map<string, GraphNode>
  links: Map<string, Link[]>
}

export function index(graph: InstanceGraph): Index {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]))
  const links = new Map<string, Link[]>()
  const add = (from: string, link: Link) => {
    const list = links.get(from)
    if (list) list.push(link)
    else links.set(from, [link])
  }

  for (const e of graph.edges) {
    const source = byId.get(e.source)
    const target = byId.get(e.target)
    if (!source || !target) continue

    add(source.id, { other: target, kind: e.kind, out: true, code: Boolean(e.code) })
    add(target.id, { other: source, kind: e.kind, out: false, code: Boolean(e.code) })
  }

  return { byId, links }
}

export function degree(idx: Index, id: string): number {
  return idx.links.get(id)?.length ?? 0
}

export function fieldsOf(idx: Index, id: string): GraphNode[] {
  return (idx.links.get(id) ?? [])
    .filter((l) => l.kind === 'field_of' && !l.out)
    .map((l) => l.other)
}

export function statusOf(node: GraphNode): { label: string; dot: string } | undefined {
  if (node.invalid) return { label: 'Invalid code', dot: 'bg-danger' }
  if (node.enabled === false) return { label: 'Disabled', dot: 'bg-warn' }
  if (node.enabled) return { label: 'Enabled', dot: 'bg-ok' }
  return undefined
}

export function linkGroups(links: Link[]): [string, Link[]][] {
  const groups = groupBy(links, (l) => {
    const [forward, back] = LABELS[l.kind] ?? [l.kind, l.kind]
    return l.out ? forward : back
  })
  return [...groups.entries()].sort((a, b) => b[1].length - a[1].length)
}

export function TypeDot({ type }: { type: GraphNodeType }) {
  const meta = TYPES[type]
  const typeIcon = meta.icon

  return (
    <span
      className="flex size-6 shrink-0 items-center justify-center rounded-full"
      style={{ background: `${meta.color}1a`, color: meta.color }}
    >
      <Icon icon={typeIcon} className="size-3.5" />
    </span>
  )
}

export function ObjectRow({
  node,
  hint,
  onClick,
}: {
  node: GraphNode
  hint?: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="hover:bg-raised squircle flex h-9 w-full items-center gap-2.5 rounded-full px-2 text-left transition-colors"
    >
      <TypeDot type={node.type} />
      <span className="text-text min-w-0 flex-1 truncate text-[12.5px]">{node.name}</span>
      {hint ? <span className="text-faint shrink-0 text-[11px]">{hint}</span> : null}
    </button>
  )
}
