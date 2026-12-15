const TIMESTAMP_BYTES = 6
const BYTE = 256
const VERSION_7 = 0x70
const LOW_NIBBLE = 0x0f
const VARIANT_RFC = 0x80
const LOW_SIX_BITS = 0x3f
const UUID_GROUPS = [8, 4, 4, 4, 12]

export const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/

export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  let ms = Date.now()
  for (let i = TIMESTAMP_BYTES - 1; i >= 0; i--) {
    bytes[i] = ms % BYTE
    ms = Math.floor(ms / BYTE)
  }
  bytes[6] = (bytes[6] & LOW_NIBBLE) | VERSION_7
  bytes[8] = (bytes[8] & LOW_SIX_BITS) | VARIANT_RFC

  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  let at = 0
  return UUID_GROUPS.map((size) => hex.slice(at, (at += size))).join('-')
}
