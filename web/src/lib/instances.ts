import { useCallback, useEffect, useState } from 'react'
import type {
  Environment,
  Instance,
  InstanceAccess,
  InstanceGroup,
  PlatformEdition,
} from '@shared/types.ts'
import { reportError } from '@/components/common/Toasts'
import { api } from '@/lib/api'

const CHECKING_POLL_MS = 1500

const EDITIONS: Record<PlatformEdition, string> = {
  STANDARD: 'Standard',
  ENTERPRISE: 'Enterprise',
  PREMIUM: 'Premium',
  AI_ENABLED: 'AI Enabled',
}

export const ENVIRONMENTS: Environment[] = ['production', 'development', 'test', 'sandbox']

export const ENVIRONMENT_NAMES: Record<Environment, string> = {
  production: 'Production',
  development: 'Development',
  test: 'Test',
  sandbox: 'Sandbox',
}

export interface GroupSection {
  group: InstanceGroup | null
  members: Instance[]
}

const CAPABILITIES: [keyof InstanceAccess, string][] = [
  ['testSql', 'Test SQL'],
  ['export', 'Export'],
  ['import', 'Import'],
  ['metadata', 'Schema'],
  ['dbSource', 'DB source'],
  ['mcp', 'MCP'],
]

export function useInstances() {
  const [instances, setInstances] = useState<Instance[]>()
  const reload = useCallback(() => api.instances().then(setInstances, reportError), [])
  useEffect(() => {
    void reload()
  }, [reload])

  const checking = instances?.some((i) => i.access.checking || i.grouping.placing)
  useEffect(() => {
    if (!checking) return
    const timer = setTimeout(() => void reload(), CHECKING_POLL_MS)
    return () => clearTimeout(timer)
  }, [checking, instances, reload])

  return { instances, setInstances, reload }
}

export function editionLabel(access: InstanceAccess): string | undefined {
  return access.edition ? EDITIONS[access.edition] : undefined
}

export function allowedLabels(access: InstanceAccess): { label: string; on: boolean }[] {
  return CAPABILITIES.map(([key, label]) => ({ label, on: Boolean(access[key]) }))
}

export function instanceLabel(instance: Instance): string {
  return instance.tenant ? `${instance.host} / ${instance.tenant}` : instance.host
}

export function onePerHost(instances: Instance[]): Instance[] {
  const byHost = new Map<string, Instance>()
  const mainSignInsFirst = [...instances].sort(
    (a, b) => Number(Boolean(a.tenant)) - Number(Boolean(b.tenant)),
  )
  for (const i of mainSignInsFirst) if (!byHost.has(i.host)) byHost.set(i.host, i)
  return [...byHost.values()].sort((a, b) => a.host.localeCompare(b.host))
}

export function environmentLabel(environment: Environment | null, number: number | null): string {
  if (!environment) return ''
  return number ? `${ENVIRONMENT_NAMES[environment]} ${number}` : ENVIRONMENT_NAMES[environment]
}

function environmentRank(i: Instance): number {
  return i.environment ? ENVIRONMENTS.indexOf(i.environment) : ENVIRONMENTS.length
}

function byEnvironment(a: Instance, b: Instance): number {
  return (
    environmentRank(a) - environmentRank(b) ||
    (a.environmentNumber ?? 0) - (b.environmentNumber ?? 0) ||
    a.host.localeCompare(b.host) ||
    (a.tenant ?? '').localeCompare(b.tenant ?? '')
  )
}

export function groupSections(instances: Instance[]): GroupSection[] {
  const sections = new Map<string, GroupSection>()
  for (const i of instances) {
    const key = i.group?.id ?? ''
    const section = sections.get(key) ?? { group: i.group, members: [] }
    section.members.push(i)
    sections.set(key, section)
  }

  return [...sections.values()]
    .map((s) => ({ ...s, members: s.members.sort(byEnvironment) }))
    .sort(
      (a, b) =>
        Number(!a.group) - Number(!b.group) ||
        (a.group?.name ?? '').localeCompare(b.group?.name ?? ''),
    )
}

export function groupedOrder(instances: Instance[]): Instance[] {
  return groupSections(instances).flatMap((s) => s.members)
}

export function groupNames(instances: Instance[]): string[] {
  return [...new Set(instances.flatMap((i) => (i.group ? [i.group.name] : [])))].sort()
}

export function pickerLabel(instance: Instance): string {
  if (!instance.group) return instanceLabel(instance)
  const environment = environmentLabel(instance.environment, instance.environmentNumber)
  return `${instance.group.name} / ${environment || instanceLabel(instance)}`
}

export function placementLabel(instance: Instance): string {
  if (!instance.group) return ''
  const environment = environmentLabel(instance.environment, instance.environmentNumber)
  return environment ? `${instance.group.name} / ${environment}` : instance.group.name
}
