import { Icon } from '@/components/common/Icon'
import {
  Add01Icon,
  ArrowShrink02Icon,
  Download04Icon,
  Globe02Icon,
  Search01Icon,
  ShieldCheckIcon,
  StopIcon,
  TickDouble02Icon,
  Undo02Icon,
} from '@hugeicons/core-free-icons'
import type { Access, Instance, RunSummary } from '@shared/types.ts'
import { OPEN_FIND } from '@/components/layout/CommandPalette'
import { BranchIcon, openThread } from '@/components/run/Branches'
import { api } from '@/lib/api'
import { useLoad } from '@/lib/hooks'
import { instanceLabel } from '@/lib/instances'
import { go } from '@/lib/route'
import { setSettled } from '@/lib/runs'
import { ACCESS_MODES, confirmAccess } from './AccessPicker'
import type { ComposerCommand } from './menu'

const ICON = 'text-muted size-4'

export const MENU_HINT = '@ files and threads, $ skills, / commands'

export function useAccessCommand(onChange: (next: Access) => void | Promise<unknown>) {
  const { value: status } = useLoad(api.status, [])

  return {
    name: 'access',
    description: 'Change what the agent may do',
    icon: <Icon icon={ShieldCheckIcon} strokeWidth={2} className={ICON} />,
    options: ACCESS_MODES.filter((m) => m.value !== 'full' || status?.fullAccess).map((m) => ({
      value: m.value,
      label: m.label,
      detail: m.about,
    })),
    run: async (value) => {
      const next = value as Access
      if (await confirmAccess(next)) await onChange(next)
    },
  } satisfies ComposerCommand
}

export function instanceCommand(
  instances: Instance[],
  onChange: (alias: string) => void,
): ComposerCommand {
  return {
    name: 'instance',
    description: 'Pick the instance for this thread',
    icon: <Icon icon={Globe02Icon} strokeWidth={2} className={ICON} />,
    options: [
      { value: '', label: 'Auto', detail: 'from context' },
      ...instances
        .filter((i) => i.valid)
        .map((i) => ({ value: i.alias, label: instanceLabel(i), detail: i.alias })),
    ],
    run: (value) => onChange(value ?? ''),
  }
}

export function threadCommands(
  run: RunSummary,
  settled: boolean,
  busy: boolean,
  onStop: () => void,
): ComposerCommand[] {
  const commands: ComposerCommand[] = [
    {
      name: 'new',
      description: 'Start a new thread',
      icon: <Icon icon={Add01Icon} strokeWidth={2} className={ICON} />,
      run: () => go({ page: 'home' }),
    },
    {
      name: 'branch',
      description: 'Branch this thread from the latest answer',
      icon: <BranchIcon className={ICON} />,
      run: () => openThread(api.branch(run.id)),
    },
    {
      name: 'find',
      description: 'Find text in this thread',
      icon: <Icon icon={Search01Icon} strokeWidth={2} className={ICON} />,
      run: () => window.dispatchEvent(new Event(OPEN_FIND)),
    },
    {
      name: 'export',
      description: 'Download this thread as Markdown',
      icon: <Icon icon={Download04Icon} strokeWidth={2} className={ICON} />,
      run: () => window.location.assign(api.exportUrl(run.id)),
    },
  ]

  if (settled || run.status !== 'waiting')
    commands.push({
      name: settled ? 'active' : 'settle',
      description: settled ? 'Move this thread back to active' : 'Settle this thread',
      icon: settled ? (
        <Icon icon={Undo02Icon} strokeWidth={2} className={ICON} />
      ) : (
        <Icon icon={TickDouble02Icon} strokeWidth={2} className={ICON} />
      ),
      run: () => setSettled(run.id, !settled),
    })

  if (busy)
    return [
      {
        name: 'stop',
        description: 'Stop the agent',
        icon: <Icon icon={StopIcon} strokeWidth={2} className={ICON} />,
        run: onStop,
      },
      ...commands,
    ]

  return [
    {
      name: 'compact',
      description: 'Compact the context into a summary',
      icon: <Icon icon={ArrowShrink02Icon} strokeWidth={2} className={ICON} />,
      run: async () => {
        await api.compactRun(run.id)
      },
    },
    ...commands,
  ]
}
