import {
  ArrowClockwise as RecheckIcon,
  ClockCountdown as KeepIcon,
  DotsThree,
  FolderSimple as GroupIcon,
  Key as KeyIcon,
  Sparkle as AutoIcon,
  Trash as TrashIcon,
} from '@phosphor-icons/react'
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { Environment, Instance } from '@shared/types.ts'
import { dialog } from '@/components/common/Dialog'
import { Dropdown } from '@/components/common/Dropdown'
import { MenuItem } from '@/components/common/MenuItem'
import { reportError } from '@/components/common/Toasts'
import { Button, Chip, Shimmer, type Tone } from '@/components/common/ui'
import { PlatformLabel } from '@/components/settings/PlatformLabel'
import { api } from '@/lib/api'
import { cn } from '@/lib/cn'
import { useClickOutside } from '@/lib/hooks'
import { allowedLabels, ENVIRONMENT_NAMES, ENVIRONMENTS, environmentLabel } from '@/lib/instances'
import { useLayer } from '@/lib/layers'
import { REMEMBER_DAYS, rememberedUntil, signInState } from '@/lib/signin'

const MENU_WIDTH = 232
const MENU_GAP = 6
const EDGE_PX = 8
const NO_ENVIRONMENT = 'none'
const NUMBERED: Environment[] = ['development', 'test', 'sandbox']
const CHECK_SIGN_IN =
  'Checks that the web session still works and what this account can use. If it ended, you can sign in again.'

const DOT: Record<Tone, string> = {
  ok: 'bg-ok',
  warn: 'bg-warn',
  danger: 'bg-danger',
  neutral: 'bg-line-strong',
  brand: 'bg-brand',
}

const STATUS: Record<Tone, string> = {
  ok: 'Signed in',
  warn: 'Expires soon',
  danger: 'Rejected',
  neutral: 'Signed out',
  brand: 'Signed in',
}

function Separator() {
  return <span aria-hidden className="bg-line-strong size-[3px] shrink-0 rounded-full" />
}

function TextButton({
  label,
  title,
  onClick,
}: {
  label: string
  title?: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      title={title}
      onClick={onClick}
      className="text-brand-strong shrink-0 font-medium hover:underline"
    >
      {label}
    </button>
  )
}

function Access({ instance, onCheck }: { instance: Instance; onCheck: () => void }) {
  const { access } = instance
  if (access.checking) return <Shimmer>Checking</Shimmer>

  if (!instance.valid) return <span className="text-faint shrink-0">Sign in to check access</span>

  if (access.error)
    return (
      <>
        <span className="text-danger min-w-0 truncate" title={access.error}>
          {access.error}
        </span>
        <TextButton label="Check again" onClick={onCheck} />
      </>
    )

  if (signInState(instance).stage === 'unknown')
    return <TextButton label="Check sign-in" title={CHECK_SIGN_IN} onClick={onCheck} />

  if (!access.checkedAt)
    return (
      <>
        <span className="text-faint shrink-0">Access not checked yet</span>
        <TextButton label="Check" onClick={onCheck} />
      </>
    )

  const labels = allowedLabels(access)
  const missing = labels.filter((l) => !l.on).map((l) => l.label)

  return (
    <>
      {labels
        .filter((l) => l.on)
        .map(({ label }) => (
          <span
            key={label}
            className="bg-ok-soft text-ok shrink-0 rounded-md px-1.5 text-[10.5px] leading-4 font-medium"
          >
            {label}
          </span>
        ))}
      {missing.length ? (
        <span className="text-faint min-w-0 truncate" title="This account cannot use these here">
          No {missing.join(', ')}
        </span>
      ) : null}
    </>
  )
}

function RowAction({
  instance,
  busy,
  onSignIn,
}: {
  instance: Instance
  busy: boolean
  onSignIn: () => void
}) {
  const { stage } = signInState(instance)
  if (busy)
    return (
      <Button size="sm" variant="primary" busy disabled>
        Signing in
      </Button>
    )

  if (stage === 'soon')
    return (
      <Button
        size="sm"
        variant="ghost"
        className="bg-warn-soft hover:bg-warn-soft text-warn"
        onClick={onSignIn}
      >
        Renew
      </Button>
    )

  if (stage !== 'ended' && stage !== 'expired') return null

  return (
    <Button size="sm" variant="primary" onClick={onSignIn}>
      <KeyIcon className="size-3.5" />
      {instance.mode === 'token' ? 'Replace token' : 'Sign in'}
    </Button>
  )
}

type Act = (work: () => Promise<void> | void) => void

export function RowMenu({ label, children }: { label: string; children: (act: Act) => ReactNode }) {
  const [anchor, setAnchor] = useState<DOMRect>()
  const [top, setTop] = useState(0)
  const trigger = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const open = Boolean(anchor)
  const close = () => setAnchor(undefined)

  useLayoutEffect(() => {
    if (!anchor || !menu.current) return

    const height = menu.current.getBoundingClientRect().height
    const fits = anchor.bottom + MENU_GAP + height + EDGE_PX <= window.innerHeight
    setTop(fits ? anchor.bottom + MENU_GAP : Math.max(EDGE_PX, anchor.top - MENU_GAP - height))
  }, [anchor])

  useClickOutside([menu, trigger], close, open)
  useLayer(close, open)

  useEffect(() => {
    if (!open) return

    const onScroll = (e: Event) => !menu.current?.contains(e.target as Node) && close()
    document.addEventListener('scroll', onScroll, true)
    return () => document.removeEventListener('scroll', onScroll, true)
  }, [open])

  const act: Act = (work) => {
    close()
    void Promise.resolve(work()).catch(reportError)
  }

  return (
    <>
      <button
        ref={trigger}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => (open ? close() : setAnchor(e.currentTarget.getBoundingClientRect()))}
        className={cn(
          'text-faint hover:text-fg hover:bg-raised flex size-8 shrink-0 items-center justify-center rounded-full transition-colors',
          open && 'bg-raised text-fg',
        )}
      >
        <DotsThree weight="bold" className="size-4.5" />
      </button>
      {anchor
        ? createPortal(
            <div
              ref={menu}
              role="menu"
              style={{ left: anchor.right - MENU_WIDTH, top, width: MENU_WIDTH }}
              className="border-line-strong/70 animate-pop fixed z-[200] rounded-2xl border bg-white p-1.5 shadow-[var(--shadow-large)]"
            >
              {children(act)}
            </div>,
            document.body,
          )
        : null}
    </>
  )
}

function environmentOptions(instance: Instance, siblings: Instance[]) {
  const options = [{ value: 'production:', label: ENVIRONMENT_NAMES.production }]
  for (const environment of NUMBERED) {
    const used = siblings
      .filter((i) => i.environment === environment && i.environmentNumber)
      .map((i) => i.environmentNumber ?? 0)
    const numbers = [...new Set([...used, Math.max(1, ...used) + 1])].sort((a, b) => a - b)
    options.push(
      { value: `${environment}:`, label: ENVIRONMENT_NAMES[environment] },
      ...numbers.map((n) => ({
        value: `${environment}:${n}`,
        label: environmentLabel(environment, n),
      })),
    )
  }

  const current = `${instance.environment}:${instance.environmentNumber ?? ''}`
  if (instance.environment && !options.some((o) => o.value === current))
    options.push({
      value: current,
      label: environmentLabel(instance.environment, instance.environmentNumber),
    })
  return [...options, { value: NO_ENVIRONMENT, label: 'No environment' }]
}

function parseEnvironment(value: string): [Environment | null, number | null] {
  if (value === NO_ENVIRONMENT) return [null, null]
  const [environment, number] = value.split(':')
  if (!ENVIRONMENTS.includes(environment as Environment))
    throw new Error(`Unknown environment ${environment}`)
  return [environment as Environment, number ? Number(number) : null]
}

function Placement({
  instance,
  siblings,
  onChanged,
  onFailed,
}: {
  instance: Instance
  siblings: Instance[]
  onChanged: (list: Instance[]) => void
  onFailed: () => void
}) {
  const { grouping, group } = instance
  if (grouping.placing) return <Shimmer>Grouping</Shimmer>

  if (grouping.error)
    return (
      <span className="text-danger shrink-0 text-[11.5px]" title={grouping.error}>
        Could not group
      </span>
    )

  if (!group || !instance.environment) return null

  const change = (value: string) => {
    const [environment, number] = parseEnvironment(value)
    api
      .groupInstance(instance.alias, group.name, environment, number)
      .then(onChanged, (e: unknown) => {
        reportError(e)
        onFailed()
      })
  }

  return (
    <Dropdown
      variant="tag"
      value={`${instance.environment}:${instance.environmentNumber ?? ''}`}
      onChange={change}
      options={environmentOptions(instance, siblings)}
    />
  )
}

function InstanceMenu({
  instance,
  groupNames,
  onSignIn,
  onCheck,
  onChanged,
  onFailed,
}: {
  instance: Instance
  groupNames: string[]
  onSignIn: () => void
  onCheck: () => void
  onChanged: (list: Instance[]) => void
  onFailed: () => void
}) {
  const { stage } = signInState(instance)
  const name = instance.tenant ? `${instance.host} (${instance.tenant})` : instance.host

  const keep = async () => {
    try {
      onChanged(await api.rememberInstance(instance.alias))
    } catch (e) {
      onFailed()
      await dialog.alert(`Could not keep ${instance.host} signed in`, (e as Error).message)
    }
  }

  const remove = async () => {
    const ok = await dialog.confirm({
      title: `Remove ${name}?`,
      body: 'Signs out and forgets it on this computer. Threads, maps and Datadog matches are kept; sign in again to use it.',
      confirmLabel: 'Remove',
      tone: 'danger',
    })
    if (!ok) return

    try {
      onChanged(await api.removeInstance(instance.alias))
    } catch (e) {
      onFailed()
      await dialog.alert('Could not remove it', (e as Error).message)
    }
  }

  const move = async () => {
    const group = await dialog.prompt({
      title: `Move ${name} to a group`,
      body: 'Pick a group or type a new name. Leave it empty to keep it out of every group.',
      confirmLabel: 'Move',
      input: {
        value: instance.group?.name ?? '',
        placeholder: 'Group name',
        suggestions: groupNames,
      },
    })
    if (group === null) return

    const environment = group ? (instance.environment ?? 'production') : null
    onChanged(
      await api.groupInstance(
        instance.alias,
        group || null,
        environment,
        environment ? instance.environmentNumber : null,
      ),
    )
  }

  const needsSignIn = stage === 'ended' || stage === 'expired'
  const again = instance.mode === 'token' ? 'Replace API token' : 'Sign in again'
  const againHint =
    instance.mode === 'remembered'
      ? 'Makes a new token. The current one stays active in Admin > Auth Tokens until it expires.'
      : undefined

  return (
    <RowMenu label={`More for ${name}`}>
      {(act) => (
        <>
          {needsSignIn ? null : (
            <MenuItem
              icon={<KeyIcon className="size-4" />}
              label={again}
              title={againHint}
              onClick={() => act(onSignIn)}
            />
          )}
          {instance.mode === 'session' && stage === 'ok' ? (
            <MenuItem
              icon={<KeepIcon className="size-4" />}
              label={`Keep signed in ${REMEMBER_DAYS} days`}
              title={`Creates an API token in your name from this web session. You won't be asked again until ${rememberedUntil()}.`}
              onClick={() => act(keep)}
            />
          ) : null}
          {instance.valid && instance.access.checkedAt ? (
            <MenuItem
              icon={<RecheckIcon className="size-4" />}
              label="Check access again"
              onClick={() => act(onCheck)}
            />
          ) : null}
          <MenuItem
            icon={<GroupIcon className="size-4" />}
            label="Move to group"
            onClick={() => act(move)}
          />
          {instance.grouping.manual ? (
            <MenuItem
              icon={<AutoIcon className="size-4" />}
              label="Group automatically"
              title="Forgets your change and lets the fast model place it again."
              onClick={() =>
                act(async () => onChanged(await api.resetInstanceGroup(instance.alias)))
              }
            />
          ) : null}
          <div className="bg-line mx-1 my-1 h-px" />
          <MenuItem
            icon={<TrashIcon className="size-4" />}
            label="Remove"
            danger
            onClick={() => act(remove)}
          />
        </>
      )}
    </RowMenu>
  )
}

export function InstanceRow({
  instance,
  siblings,
  groupNames,
  busy,
  onSignIn,
  onCheck,
  onChanged,
  onFailed,
}: {
  instance: Instance
  siblings: Instance[]
  groupNames: string[]
  busy: boolean
  onSignIn: () => void
  onCheck: () => void
  onChanged: (list: Instance[]) => void
  onFailed: () => void
}) {
  const state = signInState(instance)
  const tone = state.chip?.tone

  return (
    <div className="flex min-h-[52px] items-center gap-3 py-2 pr-3 pl-5">
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <span
            title={tone ? STATUS[tone] : 'Not checked recently'}
            className={cn(
              'size-2 shrink-0 rounded-full',
              tone ? DOT[tone] : 'ring-faint ring-[1.5px] ring-inset',
            )}
          />
          <span className="text-fg min-w-0 truncate text-[13px] font-medium">{instance.host}</span>
          {instance.tenant ? <Chip tone="brand">{instance.tenant}</Chip> : null}
          <Placement
            instance={instance}
            siblings={siblings}
            onChanged={onChanged}
            onFailed={onFailed}
          />
          <PlatformLabel instance={instance} />
        </div>
        <div className="text-muted mt-0.5 ml-4 flex min-w-0 items-center gap-1.5 text-[11.5px]">
          <span
            title={state.summary}
            className={cn('shrink-0 whitespace-nowrap', tone === 'warn' && 'text-warn font-medium')}
          >
            {state.summary}
          </span>
          <Separator />
          <Access instance={instance} onCheck={onCheck} />
        </div>
      </div>
      <RowAction instance={instance} busy={busy} onSignIn={onSignIn} />
      <InstanceMenu
        instance={instance}
        groupNames={groupNames}
        onSignIn={onSignIn}
        onCheck={onCheck}
        onChanged={onChanged}
        onFailed={onFailed}
      />
    </div>
  )
}
