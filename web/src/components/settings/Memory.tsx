import { Icon } from '@/components/common/Icon'
import { Delete02Icon, PencilEdit02Icon, Tick02Icon } from '@hugeicons/core-free-icons'
import { useEffect, useState } from 'react'
import type { MemoryItem } from '@shared/types.ts'
import { dialog } from '@/components/common/Dialog'
import { reportError } from '@/components/common/Toasts'
import { Button, Card, Chip, SkeletonText, Textarea } from '@/components/common/ui'
import { api } from '@/lib/api'
import { href } from '@/lib/route'
import { timeAgo } from '@/lib/time'

function MemoryRow({
  item,
  onChange,
}: {
  item: MemoryItem
  onChange: (list: MemoryItem[]) => void
}) {
  const [draft, setDraft] = useState<string>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()

  const save = async (text: string) => {
    setSaving(true)
    setError(undefined)
    try {
      onChange(await api.updateMemory(item.id, text))
      setDraft(undefined)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const remove = async () => {
    const ok = await dialog.confirm({
      title: 'Forget this memory?',
      body: 'The agent stops using it in new messages. This cannot be undone.',
      confirmLabel: 'Forget',
      tone: 'danger',
    })
    if (ok) onChange(await api.deleteMemory(item.id))
  }

  return (
    <div className="flex flex-col gap-2 px-4 py-3">
      {draft === undefined ? (
        <div className="text-fg text-[13px] leading-relaxed">{item.text}</div>
      ) : (
        <Textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={2}
          className="text-[13px]"
        />
      )}
      {error ? <div className="text-danger text-[12px]">{error}</div> : null}
      <div className="flex flex-wrap items-center gap-2">
        {item.instance ? <Chip>{item.instance}</Chip> : null}
        {item.skill ? <Chip tone="brand">{item.skill}</Chip> : null}
        <span className="text-faint text-[11.5px]">
          {item.threadId ? (
            <a
              className="hover:text-brand-strong"
              href={href({ page: 'thread', id: item.threadId })}
            >
              {timeAgo(item.createdAt)}
            </a>
          ) : (
            timeAgo(item.createdAt)
          )}
        </span>
        <div className="ml-auto flex items-center gap-1">
          {draft === undefined ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => setDraft(item.text)}>
                <Icon icon={PencilEdit02Icon} className="size-3.5" /> Edit
              </Button>
              <Button size="sm" variant="ghost" onClick={() => void remove().catch(reportError)}>
                <Icon icon={Delete02Icon} className="size-3.5" /> Forget
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" variant="ghost" onClick={() => setDraft(undefined)}>
                Cancel
              </Button>
              <Button
                size="sm"
                variant="primary"
                busy={saving}
                disabled={saving || draft.trim() === item.text}
                onClick={() => void save(draft)}
              >
                <Icon icon={Tick02Icon} className="size-3.5" /> Save
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export function Memory() {
  const [items, setItems] = useState<MemoryItem[]>()

  useEffect(() => {
    api.memories().then(setItems).catch(reportError)
  }, [])

  if (!items)
    return (
      <Card className="p-5">
        <SkeletonText lines={3} />
      </Card>
    )

  if (items.length === 0)
    return (
      <Card className="text-muted p-5 text-[12.5px]">
        Nothing yet. When you correct the agent or tell it to remember something, it saves it here.
      </Card>
    )

  return (
    <Card className="divide-line divide-y overflow-hidden">
      {items.map((item) => (
        <MemoryRow key={item.id} item={item} onChange={setItems} />
      ))}
    </Card>
  )
}
