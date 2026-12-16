import { Icon } from '@/components/common/Icon'
import { AlertCircleIcon, CheckmarkCircle02Icon, UnavailableIcon } from '@hugeicons/core-free-icons'
import type { RunStatus } from '@shared/types.ts'
import { PulseDot, type Tone } from '@/components/common/ui'
import { cn } from '@/lib/cn'

export const RUN_STATUS: Record<RunStatus, { text: string; tone: Tone }> = {
  queued: { text: 'Starting', tone: 'brand' },
  running: { text: 'Working', tone: 'brand' },
  waiting: { text: 'Needs you', tone: 'warn' },
  done: { text: 'Done', tone: 'ok' },
  error: { text: 'Failed', tone: 'danger' },
  cancelled: { text: 'Stopped', tone: 'neutral' },
}

const STATUS_DOT: Partial<Record<RunStatus, string>> = {
  waiting: 'bg-warn',
  error: 'bg-danger',
  cancelled: 'bg-line-strong',
  done: 'bg-ok',
}

export function StatusIcon({
  status,
  className,
  detailed,
}: {
  status: RunStatus
  className?: string
  detailed?: boolean
}) {
  if (status === 'running' || status === 'queued') return <PulseDot className={className} />
  if (detailed && status === 'done')
    return <Icon icon={CheckmarkCircle02Icon} className={cn('text-ok size-3.5', className)} />
  if (detailed && status === 'cancelled')
    return <Icon icon={UnavailableIcon} className={cn('text-faint size-3.5', className)} />
  if (detailed && status === 'error')
    return <Icon icon={AlertCircleIcon} className={cn('text-danger size-3.5', className)} />

  return <span className={cn('block size-1.5 rounded-full', STATUS_DOT[status], className)} />
}
