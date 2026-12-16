import { HugeiconsIcon, type IconSvgElement } from '@hugeicons/react'
import type { CSSProperties } from 'react'

export type IconShape = IconSvgElement

const STROKE = 1.6

export function Icon({
  icon,
  className,
  style,
  strokeWidth = STROKE,
}: {
  icon: IconShape
  className?: string
  style?: CSSProperties
  strokeWidth?: number
}) {
  return (
    <HugeiconsIcon
      icon={icon}
      strokeWidth={strokeWidth}
      aria-hidden="true"
      className={className}
      style={style}
    />
  )
}
