import { useCallback } from 'react'

import { api } from '../../lib/api'
import { AVATAR_KEYS } from '../../lib/profiles'
import { useAsyncData } from '../../lib/useAsyncData'
import { Avatar, NoticeBar, Skeleton } from '../../ui'

type Choice = { key: string; label: string }

/** The original faces and the server's characters, one group per series. */
export function AvatarPicker({
  value,
  onChange,
  name,
}: {
  value: string
  onChange: (key: string) => void
  /** The radio group's name, unique per form. */
  name: string
}) {
  const load = useCallback(() => api.avatars(), [])
  const { data, error, reload } = useAsyncData(load)

  const originals = AVATAR_KEYS.map((key) => ({ key, label: key }))
  const offered = new Set([...AVATAR_KEYS, ...(data?.series ?? []).flatMap((s) => s.characters.map((c) => c.key))])
  // A retired character is no longer offered, but the profile still wears it;
  // without its own group, saving any other change would look like it vanished.
  // The same when the catalogue could not be loaded: the profile keeps its face.
  const settled = data !== null || error !== null
  const current = settled && !offered.has(value) ? [{ key: value, label: 'Current avatar' }] : []

  return (
    <fieldset className="flex flex-col gap-space-xs">
      <legend className="mb-space-xs text-label-md text-on-surface">Avatar</legend>
      <div className="flex max-h-avatar-picker flex-col gap-space-md overflow-y-auto pr-space-xs">
        {current.length > 0 && <Group title="Current" choices={current} value={value} name={name} onChange={onChange} />}
        <Group title="Original" choices={originals} value={value} name={name} onChange={onChange} />
        {!data && !error && <Skeleton className="h-avatar-md w-full" />}
        {error && !data && (
          <NoticeBar tone="error" text="Couldn't load the character avatars." onRetry={reload} />
        )}
        {data?.series.map((series) => (
          <Group
            key={series.anilist_id}
            title={series.title}
            choices={series.characters.map((c) => ({ key: c.key, label: c.name }))}
            value={value}
            name={name}
            onChange={onChange}
          />
        ))}
      </div>
    </fieldset>
  )
}

function Group({
  title,
  choices,
  value,
  name,
  onChange,
}: {
  title: string
  choices: Choice[]
  value: string
  name: string
  onChange: (key: string) => void
}) {
  return (
    <div className="flex flex-col gap-space-xs">
      <span className="text-label-md text-on-surface-variant">{title}</span>
      <div className="grid grid-cols-6 gap-space-sm">
        {choices.map(({ key, label }) => (
          <label
            key={key}
            title={label}
            className={`w-fit cursor-pointer justify-self-center rounded-full p-0.5 ${value === key ? 'ring-2 ring-primary' : 'ring-1 ring-transparent hover:ring-outline'}`}
          >
            <input
              type="radio"
              name={name}
              value={key}
              checked={value === key}
              onChange={() => onChange(key)}
              className="sr-only"
            />
            <Avatar avatar={key} name={label} size="md" />
          </label>
        ))}
      </div>
    </div>
  )
}
