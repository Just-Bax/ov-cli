import type { Instance } from '@shared/types.ts'
import { Dropdown } from '@/components/common/Dropdown'
import { groupedOrder, pickerLabel } from '@/lib/instances'

export function InstancePicker({
  value,
  onChange,
  instances,
}: {
  value: string
  onChange: (v: string) => void
  instances: Instance[]
}) {
  return (
    <Dropdown
      value={value}
      onChange={onChange}
      variant="plain"
      fluid
      className="max-w-[320px]"
      prefix={<span className="text-faint font-normal">Instance</span>}
      options={[
        { value: '', label: 'Auto', hint: 'from context' },
        ...groupedOrder(instances).map((i) => ({
          value: i.alias,
          label: pickerLabel(i),
          hint: i.valid ? (i.group ? i.host : '') : 'expired',
        })),
      ]}
    />
  )
}
