import { Icon } from '@/components/common/Icon'
import { ArrowShrink02Icon, Clock01Icon } from '@hugeicons/core-free-icons'
import { useEffect, useRef, useState } from 'react'
import type { Compaction, ContextUsage } from '@shared/types.ts'
import { reportError } from '@/components/common/Toasts'
import { Button, Shimmer } from '@/components/common/ui'
import { api } from '@/lib/api'
import { cn } from '@/lib/cn'
import { formatTokens } from '@/lib/cost'
import { useClickOutside } from '@/lib/hooks'
import { MINUTE_MS, shortSpan } from '@/lib/time'
import { BranchIcon } from './Branches'
import { plural } from '@/lib/text'

const RING_RADIUS = 6
const RING_SIZE = 16
const RING_STROKE = 2
const RING_LENGTH = 2 * Math.PI * RING_RADIUS
const WARN_SHARE = 0.75
const PERCENT = 100
const STALE_CACHE_MIN_TOKENS = 20_000
const STALE_CHECK_MS = MINUTE_MS

function useCompact(runId: string, onDone?: () => void) {
  const [asking, setAsking] = useState(false)

  const compact = () => {
    setAsking(true)
    api
      .compactRun(runId)
      .then(onDone, reportError)
      .finally(() => setAsking(false))
  }

  return { asking, compact }
}

function share(context: ContextUsage): number {
  return Math.min(1, context.tokens / (context.compactAt ?? context.limit))
}

function Ring({ value, warn }: { value: number; warn: boolean }) {
  return (
    <svg
      width={RING_SIZE}
      height={RING_SIZE}
      viewBox={`0 0 ${RING_SIZE} ${RING_SIZE}`}
      className="-rotate-90"
    >
      <circle
        cx={RING_SIZE / 2}
        cy={RING_SIZE / 2}
        r={RING_RADIUS}
        fill="none"
        strokeWidth={RING_STROKE}
        className="stroke-line-strong"
      />
      <circle
        cx={RING_SIZE / 2}
        cy={RING_SIZE / 2}
        r={RING_RADIUS}
        fill="none"
        strokeWidth={RING_STROKE}
        strokeLinecap="round"
        strokeDasharray={RING_LENGTH}
        strokeDashoffset={RING_LENGTH * (1 - value)}
        className={cn('transition-[stroke-dashoffset]', warn ? 'stroke-warn' : 'stroke-brand')}
      />
    </svg>
  )
}

export function ContextMeter({
  runId,
  context,
  busy,
}: {
  runId: string
  context: ContextUsage
  busy: boolean
}) {
  const [open, setOpen] = useState(false)
  const { asking, compact } = useCompact(runId, () => setOpen(false))
  const trigger = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  useClickOutside([trigger, panel], () => setOpen(false), open)

  const used = share(context)
  const warn = used >= WARN_SHARE
  const percent = Math.round(used * PERCENT)

  return (
    <div className="relative shrink-0">
      <button
        ref={trigger}
        type="button"
        aria-label="Context window"
        aria-expanded={open}
        title={
          context.compactAt
            ? `Context: ${percent}% of the way to automatic compaction`
            : `Context ${percent}% full`
        }
        onClick={() => setOpen(!open)}
        onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
        className={cn(
          'hover:bg-raised squircle inline-flex h-8 items-center gap-1.5 rounded-full px-2 text-[12px] font-medium tabular-nums transition-colors',
          warn ? 'text-warn' : 'text-muted',
        )}
      >
        <Ring value={used} warn={warn} />
        {percent}%
      </button>
      {open ? (
        <div
          ref={panel}
          className="border-line-strong/70 animate-pop corner-16 absolute bottom-full left-0 z-[200] mb-2 w-[260px] border bg-white p-3.5 text-[12px] shadow-[var(--shadow-large)]"
        >
          <div className="text-fg flex items-baseline justify-between font-semibold">
            <span>Context</span>
            <span className="tabular-nums">{percent}%</span>
          </div>
          <div className="text-muted mt-1 leading-relaxed">
            {formatTokens(context.tokens)} tokens in use, of a {formatTokens(context.limit)}-token
            window.
            {context.compactAt
              ? ` Older turns are summarized automatically at ${formatTokens(context.compactAt)}; this thread is ${percent}% of the way there.`
              : ' Automatic compaction is off for this model.'}
          </div>
          <Button
            size="sm"
            className="mt-3 w-full gap-1.5"
            busy={asking}
            disabled={busy || asking}
            title={busy ? 'Wait for the agent to finish' : undefined}
            onClick={compact}
          >
            <Icon icon={ArrowShrink02Icon} className="size-3.5" />
            Compact now
          </Button>
        </div>
      ) : null}
    </div>
  )
}

function useNow(everyMs: number): number {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), everyMs)
    return () => clearInterval(timer)
  }, [everyMs])
  return now
}

export function StaleCacheNotice({
  runId,
  context,
  idleSince,
  cacheTtlMs,
}: {
  runId: string
  context: ContextUsage
  idleSince: number
  cacheTtlMs: number
}) {
  const now = useNow(STALE_CHECK_MS)
  const { asking, compact } = useCompact(runId)
  const idle = now - idleSince
  if (idle < cacheTtlMs || context.tokens < STALE_CACHE_MIN_TOKENS) return null

  return (
    <div className="text-muted mb-1.5 flex items-center gap-2 px-3 text-[12px]">
      <Icon icon={Clock01Icon} className="text-warn size-3.5 shrink-0" />
      <span className="min-w-0 flex-1 truncate">
        Cache expired after {shortSpan(idle)} idle. Next message re-sends{' '}
        <span className="text-text font-medium tabular-nums">
          {formatTokens(context.tokens)} tokens
        </span>{' '}
        at full price.
      </span>
      <Button
        variant="ghost"
        size="sm"
        className="text-brand shrink-0 gap-1.5 px-2"
        busy={asking}
        disabled={asking}
        onClick={compact}
      >
        <Icon icon={ArrowShrink02Icon} className="size-3.5" />
        Compact first
      </Button>
    </div>
  )
}

export function FreshBranchNotice({
  runId,
  turns,
  context,
}: {
  runId: string
  turns: number
  context?: ContextUsage
}) {
  const { asking, compact } = useCompact(runId)

  return (
    <div className="border-brand/30 bg-brand-soft corner-16 mb-2 flex items-center gap-2.5 border py-2 pr-2 pl-3.5 text-[12.5px]">
      <BranchIcon className="text-brand-strong size-4 shrink-0" />
      <span className="text-text min-w-0 flex-1 leading-snug">
        This branch carries {plural(turns, 'turn')} from its parent
        {context ? (
          <span className="tabular-nums"> ({formatTokens(context.tokens)} tokens)</span>
        ) : null}
        . Compact them into a summary to start lighter, or just ask.
      </span>
      <Button
        variant="primary"
        size="sm"
        className="shrink-0 gap-1.5"
        busy={asking}
        disabled={asking}
        onClick={compact}
      >
        <Icon icon={ArrowShrink02Icon} className="size-3.5" />
        Compact
      </Button>
    </div>
  )
}

export function CompactionNote({ compaction }: { compaction: Compaction }) {
  const { status, trigger, before, after, error } = compaction
  const label =
    status === 'running'
      ? trigger === 'auto'
        ? 'Context is full, summarizing older turns'
        : 'Summarizing older turns'
      : status === 'error'
        ? `Could not compact the context: ${error ?? 'unknown error'}`
        : 'Context compacted'

  return (
    <div
      className={cn(
        'flex items-center gap-3 text-[12px]',
        status === 'error' ? 'text-danger' : 'text-muted',
      )}
    >
      <div className="bg-line h-px flex-1" />
      <span className="inline-flex items-center gap-1.5">
        <Icon icon={ArrowShrink02Icon} className="size-3.5" />
        {status === 'running' ? <Shimmer>{label}</Shimmer> : label}
        {status === 'done' && before ? (
          <span className="text-faint tabular-nums">
            {formatTokens(before)}
            {after ? ` to ${formatTokens(after)}` : ''} tokens
            {trigger === 'auto' ? ', automatic' : ''}
          </span>
        ) : null}
      </span>
      <div className="bg-line h-px flex-1" />
    </div>
  )
}
