import { useEffect, useState } from 'react'

import { Button, Card, ConfirmDialog, Toggle } from '../../ui'

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

// Reference shows an auto-computed "Batch Size 20: Caps 149-160" preview and
// a Komga rescan button; neither is a real number or endpoint this API
// exposes, so the range is a plain form instead of a precomputed silhouette.
//
// The toggle, the range form and MappingPanel's "re-run search" are the
// three write actions this screen has, and all three must fail the same
// way: apply optimistically or show busy, then surface the server's own
// message on rejection rather than reverting silently — a control that
// undoes itself with no explanation reads as broken, not as declined.
export function DownloadControls({
  autoDownload,
  onToggleAutoDownload,
  onDownload,
  deletable,
  onDeleteDownloads,
  onQueued,
}: {
  autoDownload: boolean
  onToggleAutoDownload: (enabled: boolean) => Promise<void>
  onDownload: (from?: number, to?: number, force?: boolean) => Promise<{ queued: number }>
  /** Downloaded chapters that have a source to come back from. */
  deletable: number
  onDeleteDownloads: () => Promise<unknown>
  onQueued: () => void
}) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [rangeStatus, setRangeStatus] = useState<{ text: string; isError: boolean } | null>(null)
  const [autoDownloadError, setAutoDownloadError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [force, setForce] = useState(false)
  // The server refuses this too; an open-ended replace would refetch the series.
  const unbounded = force && !(from.trim() && to.trim())

  const [confirming, setConfirming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteStatus, setDeleteStatus] = useState<{ text: string; isError: boolean } | null>(null)

  // The job reports through the chapter list, so an empty list is what ends the
  // "Deleting" message. Left up, it would return with the next download.
  useEffect(() => {
    if (deletable === 0) setDeleteStatus((current) => (current?.isError ? current : null))
  }, [deletable])

  const remove = async () => {
    setDeleting(true)
    setDeleteStatus(null)
    try {
      await onDeleteDownloads()
      setDeleteStatus({ text: 'Deleting. The list updates when it is done.', isError: false })
    } catch (error) {
      setDeleteStatus({ text: messageOf(error), isError: true })
    } finally {
      setDeleting(false)
      setConfirming(false)
    }
  }

  const toggle = (checked: boolean) => {
    setAutoDownloadError(null)
    onToggleAutoDownload(checked).catch((error: unknown) => setAutoDownloadError(messageOf(error)))
  }

  const submit = async () => {
    setBusy(true)
    setRangeStatus(null)
    try {
      const result = await onDownload(
        from ? Number(from) : undefined,
        to ? Number(to) : undefined,
        force,
      )
      // Off again, so the next ordinary range does not replace files by accident.
      setForce(false)
      setRangeStatus({
        text:
          result.queued > 0
            ? `Queued ${result.queued} chapter${result.queued === 1 ? '' : 's'}.`
            : 'Nothing to queue in that range.',
        isError: false,
      })
      onQueued()
    } catch (error) {
      setRangeStatus({ text: messageOf(error), isError: true })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card as="section" elevated className="flex flex-col gap-space-sm">
      <h2 className="text-title-md text-on-surface">Downloads</h2>
      <Toggle checked={autoDownload} onChange={toggle} label="Auto-download new chapters" />
      {autoDownloadError && <p className="font-mono text-label-sm text-error">{autoDownloadError}</p>}
      <div className="flex flex-col gap-space-xs border-t border-surface-container-highest/40 pt-space-sm">
        <span className="font-mono text-label-sm text-on-surface-variant">Download a range</span>
        <div className="flex items-center gap-space-xs">
          <input
            name="download-from-chapter"
            aria-label="From chapter"
            placeholder="From"
            inputMode="decimal"
            value={from}
            onChange={(event) => setFrom(event.target.value)}
            className="w-full rounded-lg bg-surface-container-lowest px-3 py-2 text-body-sm text-on-surface placeholder:text-outline focus:outline-hidden focus:ring-1 focus:ring-primary"
          />
          <input
            name="download-to-chapter"
            aria-label="To chapter"
            placeholder="To"
            inputMode="decimal"
            value={to}
            onChange={(event) => setTo(event.target.value)}
            className="w-full rounded-lg bg-surface-container-lowest px-3 py-2 text-body-sm text-on-surface placeholder:text-outline focus:outline-hidden focus:ring-1 focus:ring-primary"
          />
        </div>
        <Toggle checked={force} onChange={setForce} label="Replace downloaded chapters" />
        {force && (
          <p className="text-body-sm text-on-surface-variant">
            Downloads the whole range again from the current source. Each old file is kept until its
            replacement is complete.{unbounded && ' Fill in both From and To.'}
          </p>
        )}
        <Button
          variant="primary"
          size="sm"
          icon="download"
          disabled={busy || unbounded}
          onClick={submit}
          className="w-fit"
        >
          {force ? 'Download again' : 'Queue download'}
        </Button>
        {rangeStatus && (
          <p className={`font-mono text-label-sm ${rangeStatus.isError ? 'text-error' : 'text-outline'}`}>
            {rangeStatus.text}
          </p>
        )}
      </div>
      {(deletable > 0 || deleteStatus) && (
        <div className="flex flex-col gap-space-xs border-t border-surface-container-highest/40 pt-space-sm">
          <Button
            variant="danger"
            size="sm"
            disabled={deletable === 0}
            onClick={() => setConfirming(true)}
            className="w-fit"
          >
            Delete downloaded chapters
          </Button>
          {deleteStatus && (
            <p className={`font-mono text-label-sm ${deleteStatus.isError ? 'text-error' : 'text-outline'}`}>
              {deleteStatus.text}
            </p>
          )}
        </div>
      )}
      {confirming && (
        <ConfirmDialog
          title={`Delete ${deletable} downloaded ${deletable === 1 ? 'chapter' : 'chapters'}?`}
          consequences={[
            'Their files are deleted from the server. This cannot be undone.',
            'The chapters go back to not downloaded.',
            'Your reading progress, bookmarks and lists are kept.',
            'Volumes and files you imported yourself are kept.',
            autoDownload
              ? 'Auto-download is on, so they download again at the next check.'
              : 'Nothing downloads again until you queue it.',
          ]}
          confirmLabel={deleting ? 'Deleting…' : 'Delete'}
          busy={deleting}
          onConfirm={() => void remove()}
          onCancel={() => setConfirming(false)}
        />
      )}
    </Card>
  )
}
