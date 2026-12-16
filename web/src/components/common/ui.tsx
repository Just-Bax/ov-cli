import { Icon, type IconShape } from '@/components/common/Icon'
import { Alert02Icon, Copy01Icon, Tick02Icon } from '@hugeicons/core-free-icons'
import {
  type AnchorHTMLAttributes,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  memo,
  useMemo,
} from 'react'
import type { MessageLinks } from '@shared/types.ts'
import { MentionChip } from '@/components/composer/MentionChip'
import { mentionHrefAllowed, mentionOfHref } from '@/lib/mentions'
import { href as routeHref } from '@/lib/route'
import ReactMarkdown, { type Components, defaultUrlTransform } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Dropdown, type DropdownOption } from '@/components/common/Dropdown'
import { reportError } from '@/components/common/Toasts'
import { cn } from '@/lib/cn'
import { type Indicator, indicatorStyle, useSlidingIndicator } from '@/lib/motion'

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
type Size = 'sm' | 'md' | 'lg'

const COPIED_FEEDBACK_MS = 1400

const VARIANTS: Record<Variant, string> = {
  primary:
    'bg-brand text-on-brand hover:bg-brand-strong disabled:bg-line-strong disabled:text-white aria-busy:disabled:bg-brand',
  secondary:
    'bg-brand-soft text-brand hover:bg-brand-chip disabled:bg-raised disabled:text-faint aria-busy:disabled:bg-brand-soft aria-busy:disabled:text-brand',
  ghost: 'text-text hover:bg-black/[0.06] disabled:text-faint aria-busy:disabled:text-text',
  danger: 'text-danger hover:bg-danger-soft',
}

const SIZES: Record<Size, string> = {
  sm: 'h-7 gap-1 rounded-full squircle px-3 text-[12px]',
  md: 'h-8 gap-1.5 rounded-full squircle px-3.5 text-[12.5px]',
  lg: 'h-10 gap-2 rounded-full squircle px-5 text-[13px]',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  busy = false,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  size?: Size
  busy?: boolean
  ref?: React.Ref<HTMLButtonElement>
}) {
  return (
    <button
      type="button"
      aria-busy={busy || undefined}
      className={cn(
        'press inline-flex shrink-0 items-center justify-center font-medium whitespace-nowrap select-none disabled:pointer-events-none [&_svg]:shrink-0',
        VARIANTS[variant],
        SIZES[size],
        busy && 'busy-sweep',
        className,
      )}
      {...props}
    />
  )
}

export function IconButton({
  label,
  busy = false,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; busy?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-busy={busy || undefined}
      title={label}
      className={cn(
        'press text-muted hover:bg-raised hover:text-fg squircle inline-flex size-8 shrink-0 items-center justify-center rounded-full disabled:opacity-40 aria-busy:disabled:opacity-100',
        busy && 'busy-sweep',
        className,
      )}
      {...props}
    />
  )
}

export type Tone = 'neutral' | 'brand' | 'ok' | 'warn' | 'danger'

const TONES: Record<Tone, string> = {
  neutral: 'bg-canvas text-text',
  brand: 'bg-brand-chip text-brand-strong',
  ok: 'bg-ok-soft text-ok',
  warn: 'bg-warn-soft text-warn',
  danger: 'bg-danger-soft text-danger',
}

export function Chip({
  tone = 'neutral',
  className,
  children,
}: {
  tone?: Tone
  className?: string
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        'squircle inline-flex h-[22px] shrink-0 items-center gap-1 rounded-full px-2.5 text-[11.5px] font-medium whitespace-nowrap',
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

type ShimmerTone = 'muted' | 'brand' | 'light'

const SHIMMER_TONES: Record<ShimmerTone, string> = {
  muted: 'shimmer',
  brand: 'shimmer shimmer-brand',
  light: 'shimmer shimmer-light',
}

export function Shimmer({
  tone = 'muted',
  className,
  children,
}: {
  tone?: ShimmerTone
  className?: string
  children: ReactNode
}) {
  return <span className={cn(SHIMMER_TONES[tone], className)}>{children}</span>
}

export function PulseDot({ className }: { className?: string }) {
  return (
    <span
      aria-label="Working"
      className={cn('pulse-dot bg-brand block size-1.5 shrink-0 rounded-full', className)}
    />
  )
}

const SIZED = /(^|\s)(h|size)-/

const SKELETON_TEXT_WIDTHS = ['w-11/12', 'w-full', 'w-4/5', 'w-2/3', 'w-5/6']

export function Skeleton({ className, style }: { className?: string; style?: CSSProperties }) {
  return (
    <div
      className={cn('skeleton', !SIZED.test(className ?? '') && 'h-3', className)}
      style={style}
    />
  )
}

export function SkeletonText({ lines }: { lines: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton
          key={i}
          className={
            i === lines - 1 ? 'w-1/2' : SKELETON_TEXT_WIDTHS[i % SKELETON_TEXT_WIDTHS.length]
          }
        />
      ))}
    </div>
  )
}

type SegmentOption<T> = { value: T; label: ReactNode; title?: string }

export function SlideIndicator({
  indicator,
  className,
}: {
  indicator: Indicator
  className?: string
}) {
  if (!indicator) return null

  return (
    <span
      aria-hidden
      data-moving={indicator.moving || undefined}
      className={cn('slide-indicator top-0 left-0', className)}
      style={indicatorStyle(indicator)}
    />
  )
}

export function Segmented<T extends string | number>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: SegmentOption<T>[]
  onChange: (value: T) => void
  label: string
}) {
  const group = useRef<HTMLDivElement>(null)
  const indicator = useSlidingIndicator(group, String(value))

  return (
    <div
      ref={group}
      role="radiogroup"
      aria-label={label}
      className="bg-raised squircle relative flex rounded-full p-1"
    >
      <SlideIndicator indicator={indicator} className="squircle rounded-full bg-white shadow-sm" />
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          data-active={o.value === value || undefined}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={cn(
            'squircle relative h-7 min-w-max flex-1 rounded-full px-3 text-[12.5px] font-medium whitespace-nowrap transition-colors',
            o.value === value ? 'text-fg' : 'text-muted hover:text-fg',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Card({
  id,
  className,
  children,
}: {
  id?: string
  className?: string
  children: ReactNode
}) {
  return (
    <div id={id} className={cn('border-line-strong/70 bg-panel corner-18 border', className)}>
      {children}
    </div>
  )
}

export function useCopy(): [boolean, (text: string) => void] {
  const [copied, setCopied] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])

  const copy = (text: string) =>
    void navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(false), COPIED_FEEDBACK_MS)
    }, reportError)

  return [copied, copy]
}

export function CopyButton({
  text,
  label = 'Copy',
  variant = 'secondary',
}: {
  text: string
  label?: string
  variant?: Variant
}) {
  const [copied, copy] = useCopy()

  return (
    <Button variant={variant} size="sm" onClick={() => copy(text)}>
      {copied ? (
        <Icon icon={Tick02Icon} className="animate-check size-3.5" />
      ) : (
        <Icon icon={Copy01Icon} className="size-3.5" />
      )}
      {copied ? 'Copied' : label}
    </Button>
  )
}

const FIELD =
  'border-line-strong bg-panel placeholder:text-faint focus:border-brand w-full border outline-none'

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(FIELD, 'squircle h-9 rounded-full px-3.5 text-[13px]', className)}
      {...props}
    />
  )
}

export function Textarea({
  className,
  fill = false,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { fill?: boolean }) {
  return (
    <textarea
      className={cn(
        FIELD,
        'corner-16 scrollbar-thin px-3.5 py-2.5 text-[13px]',
        fill ? 'min-h-0 resize-none' : 'min-h-24 resize-y',
        className,
      )}
      {...props}
    />
  )
}

export function Select({
  value,
  onChange,
  options,
  className,
  placeholder,
}: {
  value: string
  onChange: (v: string) => void
  options: DropdownOption[]
  className?: string
  placeholder?: string
}) {
  return (
    <Dropdown
      value={value}
      onChange={onChange}
      options={options}
      placeholder={placeholder}
      variant="field"
      className={className}
    />
  )
}

const REMARK_PLUGINS = [remarkGfm]

function urlTransform(url: string): string {
  return mentionHrefAllowed(url) ? url : defaultUrlTransform(url)
}

function MentionLink({ href, label }: { href: string; label: string }) {
  const mention = mentionOfHref(href, label)
  if (!mention) return null

  return mention.kind === 'thread' ? (
    <a href={routeHref({ page: 'thread', id: mention.target })} className="no-underline">
      <MentionChip mention={mention} />
    </a>
  ) : (
    <MentionChip mention={mention} />
  )
}

function linkText(children: ReactNode): string {
  return Array.isArray(children) ? children.join('') : String(children ?? '')
}

function MarkdownLink(p: AnchorHTMLAttributes<HTMLAnchorElement>) {
  return p.href && mentionHrefAllowed(p.href) ? (
    <MentionLink href={p.href} label={linkText(p.children)} />
  ) : (
    <a {...p} target="_blank" rel="noreferrer" />
  )
}

function MarkdownCode(p: HTMLAttributes<HTMLPreElement>) {
  const pre = useRef<HTMLPreElement>(null)
  const [copied, copy] = useCopy()

  return (
    <div className="md-code group relative">
      <pre ref={pre} {...p} />
      <button
        type="button"
        aria-label={copied ? 'Copied' : 'Copy code'}
        title={copied ? 'Copied' : 'Copy code'}
        onClick={() => copy(pre.current?.textContent?.replace(/\n$/, '') ?? '')}
        className="bg-panel/90 border-line text-muted hover:text-fg corner-8 absolute top-1.5 right-1.5 grid size-7 place-items-center border opacity-0 transition-opacity duration-(--duration-small) ease-(--ease-out) group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100"
      >
        {copied ? (
          <Icon icon={Tick02Icon} className="animate-check size-3.5" />
        ) : (
          <Icon icon={Copy01Icon} className="size-3.5" />
        )}
      </button>
    </div>
  )
}

const MARKDOWN_COMPONENTS: Components = {
  a: ({ node: _node, ...p }) => <MarkdownLink {...p} />,
  pre: ({ node: _node, ...p }) => <MarkdownCode {...p} />,
  table: ({ node: _node, ...p }) => (
    <div className="md-table">
      <table {...p} />
    </div>
  ),
}

const CODE_SPANS = /(```[\s\S]*?```|`[^`\n]*`)/
const UNVERIFIED_TITLE =
  "This ID did not show up in the agent's tool results. Check it before relying on the link."

function escaped(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

const mentionPatterns = new WeakMap<MessageLinks, { pattern: RegExp; urls: Map<string, string> }>()

function mentionPattern(links: MessageLinks) {
  const found = mentionPatterns.get(links)
  if (found) return found

  const alternatives = links.mentions.map((m) => escaped(m.text)).join('|')

  const made = {
    pattern: new RegExp(`(?<![\\[\\w/=])(${alternatives})(?![\\w\\]])`, 'g'),
    urls: new Map(links.mentions.map((m) => [m.text, m.url])),
  }

  mentionPatterns.set(links, made)
  return made
}

function withMentions(text: string, links?: MessageLinks): string {
  if (!links?.mentions.length) return text

  const { pattern, urls } = mentionPattern(links)

  return text
    .split(CODE_SPANS)
    .map((part, i) =>
      i % 2 ? part : part.replace(pattern, (m: string) => `[${m}](${urls.get(m)})`),
    )
    .join('')
}

export const Markdown = memo(function Markdown({
  text,
  className,
  links,
}: {
  text: string
  className?: string
  links?: MessageLinks
}) {
  const components = useMemo<Components>(() => {
    const flagged = new Set(links?.unverified ?? [])
    if (!flagged.size) return MARKDOWN_COMPONENTS

    return {
      ...MARKDOWN_COMPONENTS,
      a: ({ node: _node, ...p }) =>
        p.href && flagged.has(p.href) ? (
          <a
            {...p}
            target="_blank"
            rel="noreferrer"
            title={UNVERIFIED_TITLE}
            className="decoration-warn underline decoration-dotted underline-offset-2"
          >
            {p.children}
            <Icon icon={Alert02Icon} className="text-warn ml-0.5 inline size-3 align-[-1px]" />
          </a>
        ) : (
          <MarkdownLink {...p} />
        ),
    }
  }, [links])

  return (
    <div className={cn('md', className)}>
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        components={components}
        urlTransform={urlTransform}
      >
        {withMentions(text, links)}
      </ReactMarkdown>
    </div>
  )
})

export function Label({ children }: { children: ReactNode }) {
  return (
    <div className="mb-1 flex items-baseline justify-between gap-3">
      <span className="text-text text-[12px] font-medium">{children}</span>
    </div>
  )
}

export function GithubMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden className={cn('size-4', className)}>
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
    </svg>
  )
}

export const SWITCH_TRACK = 'group/switch relative h-4 w-7 shrink-0 rounded-full transition-colors'

export function SwitchKnob({ on }: { on: boolean }) {
  return (
    <span
      className={cn(
        'absolute top-0.5 h-3 w-3 rounded-full bg-white shadow transition-[left,width] duration-(--duration-small) ease-out group-active/switch:w-[15px]',
        on ? 'left-3.5 group-active/switch:left-[11px]' : 'left-0.5',
      )}
    />
  )
}

export function GithubBadge() {
  return (
    <IconBadge tone="neutral">
      <GithubMark className="size-5" />
    </IconBadge>
  )
}

export function Page({
  title,
  subtitle,
  actions,
  children,
  footer,
  compact = false,
}: {
  title?: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  children: ReactNode
  footer?: ReactNode
  compact?: boolean
}) {
  return (
    <div className="flex h-full min-w-0 flex-col bg-white">
      {title || actions ? (
        <header
          className={cn(
            'border-line flex min-h-16 shrink-0 items-center border-b py-2.5',
            compact ? 'gap-x-2 px-4' : 'flex-wrap gap-x-4 gap-y-2 px-6',
          )}
        >
          <div className={cn('flex-1', compact ? 'min-w-0' : 'min-w-[min(100%,260px)]')}>
            {title ? (
              <div className="text-fg truncate text-[15px] leading-6 font-semibold">{title}</div>
            ) : null}
            {subtitle ? (
              <div
                className={cn(
                  'text-muted flex min-w-0 items-center gap-x-2 text-[12px]',
                  compact ? 'overflow-hidden whitespace-nowrap' : 'flex-wrap gap-y-0.5',
                )}
              >
                {subtitle}
              </div>
            ) : null}
          </div>
          {actions ? (
            <div
              className={cn(
                'flex min-w-0 items-center gap-1',
                compact ? 'shrink-0' : 'max-w-full flex-wrap',
              )}
            >
              {actions}
            </div>
          ) : null}
        </header>
      ) : null}
      <div className="@container min-h-0 flex-1 scrollbar-thin overflow-y-auto">{children}</div>
      {footer}
    </div>
  )
}

export function Dot() {
  return <span className="bg-line-strong size-1 shrink-0 rounded-full" />
}

export type BadgeTone = 'brand' | 'ok' | 'warn' | 'danger' | 'neutral'

const BADGE_TONES: Record<BadgeTone, string> = {
  brand: 'bg-brand-soft text-brand-strong',
  ok: 'bg-ok-soft text-ok',
  warn: 'bg-warn-soft text-warn',
  danger: 'bg-danger-soft text-danger',
  neutral: 'bg-raised text-fg',
}

const BADGE_SIZES = {
  sm: ['size-8', 'size-4'],
  md: ['size-10', 'size-5'],
  lg: ['size-12', 'size-6'],
} as const

export function IconBadge({
  icon,
  tone = 'brand',
  size = 'md',
  color,
  children,
}: {
  icon?: IconShape
  tone?: BadgeTone
  size?: keyof typeof BADGE_SIZES
  color?: string
  children?: ReactNode
}) {
  const [box, glyph] = BADGE_SIZES[size]

  return (
    <span
      className={cn(
        'flex shrink-0 items-center justify-center rounded-full',
        box,
        !color && BADGE_TONES[tone],
      )}
      style={color ? { background: `${color}14`, color } : undefined}
    >
      {children ?? (icon ? <Icon icon={icon} className={glyph} /> : null)}
    </span>
  )
}

export function EmptyState({
  icon,
  badge,
  title,
  children,
  error,
  action,
}: {
  icon?: IconShape
  badge?: ReactNode
  title: ReactNode
  children?: ReactNode
  error?: ReactNode
  action?: ReactNode
}) {
  return (
    <Card className="w-full max-w-[480px] p-6 text-center">
      <div className="flex justify-center">{badge ?? <IconBadge icon={icon} size="lg" />}</div>
      <div className="text-fg mt-4 text-[15px] font-semibold">{title}</div>
      {children ? (
        <div className="text-muted mt-1 text-[13px] leading-relaxed">{children}</div>
      ) : null}
      {error ? <div className="text-danger mt-3 text-[12.5px]">{error}</div> : null}
      {action ? <div className="mt-5 flex justify-center gap-2">{action}</div> : null}
    </Card>
  )
}
