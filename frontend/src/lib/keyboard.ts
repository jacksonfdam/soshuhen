import type { KeyboardEvent } from 'react'

/**
 * True for an Enter that commits the field's value, false for the Enter that
 * confirms an IME conversion (Japanese, Chinese, Korean input). Acting on the
 * latter saves half-typed text. Safari delivers `compositionend` before that
 * keydown, so `isComposing` is already false there; keyCode 229 still marks it.
 */
export function isCommitEnter(event: KeyboardEvent): boolean {
  return event.key === 'Enter' && !event.nativeEvent.isComposing && event.keyCode !== 229
}
