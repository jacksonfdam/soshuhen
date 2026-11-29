import { avatarUrl, FALLBACK_AVATAR_URL } from '../lib/profiles'

// Spelled out rather than built from `size`: a class assembled by string
// interpolation is one the Tailwind scanner never sees, and it generates nothing.
const SIZE = {
  sm: 'h-avatar-sm w-avatar-sm',
  md: 'h-avatar-md w-avatar-md',
  lg: 'h-avatar-lg w-avatar-lg',
} as const

/** A profile's face: an original under public/avatars, or a character served by the server. */
export function Avatar({
  avatar,
  name,
  size = 'md',
}: {
  avatar: string
  name: string
  size?: keyof typeof SIZE
}) {
  return (
    <img
      src={avatarUrl(avatar)}
      alt={name}
      className={`${SIZE[size]} shrink-0 rounded-full object-cover`}
      draggable={false}
      // The avatar picker holds over a hundred and fifty faces; only the ones
      // scrolled into view should cost the server a fetch.
      loading="lazy"
      onError={(event) => {
        // A character the CDN never gave the server still shows a face. Once:
        // if the fallback fails too, a loop of error events helps nobody.
        const image = event.currentTarget
        if (!image.src.endsWith(FALLBACK_AVATAR_URL)) image.src = FALLBACK_AVATAR_URL
      }}
    />
  )
}
