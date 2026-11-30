import { useState, type FormEvent } from 'react'
import { LoaderCircle, X } from 'lucide-react'
import { createDevice } from '../api/netpulse'
import type { DeviceCreate, DeviceType } from '../api/types'

interface AddDeviceDialogProps {
  onClose: () => void
  onCreated: () => void
}

const ipv4Pattern = /^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/

export function AddDeviceDialog({ onClose, onCreated }: AddDeviceDialogProps) {
  const [form, setForm] = useState<DeviceCreate>({
    device_id: '',
    name: '',
    device_type: 'router',
    ip_address: '',
    status: 'online',
    location: '',
  })
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  function updateField<K extends keyof DeviceCreate>(
    field: K,
    value: DeviceCreate[K],
  ) {
    setForm((current) => ({ ...current, [field]: value }))
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')

    if (!ipv4Pattern.test(form.ip_address)) {
      setError('Enter a valid IPv4 address.')
      return
    }

    setIsSubmitting(true)
    try {
      await createDevice({
        ...form,
        location: form.location?.trim() || null,
      })
      onCreated()
    } catch (submitError) {
      setError(
        submitError instanceof Error
          ? submitError.message
          : 'Unable to register this device.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div
      className="dialog-scrim"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        className="device-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="dialog-title"
      >
        <header className="dialog-heading">
          <div>
            <span className="eyebrow">DEVICE INVENTORY</span>
            <h2 id="dialog-title">Register device</h2>
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Close dialog"
            title="Close"
            onClick={onClose}
          >
            <X size={19} />
          </button>
        </header>

        <form onSubmit={handleSubmit}>
          <label>
            Device ID
            <input
              autoFocus
              required
              maxLength={64}
              value={form.device_id}
              onChange={(event) => updateField('device_id', event.target.value)}
              placeholder="RTR-104"
            />
          </label>
          <label>
            Display name
            <input
              required
              maxLength={255}
              value={form.name}
              onChange={(event) => updateField('name', event.target.value)}
              placeholder="Branch router"
            />
          </label>
          <div className="form-two-column">
            <label>
              Device type
              <select
                value={form.device_type}
                onChange={(event) => updateField('device_type', event.target.value as DeviceType)}
              >
                <option value="router">Router</option>
                <option value="switch">Switch</option>
                <option value="server">Server</option>
              </select>
            </label>
            <label>
              IPv4 address
              <input
                required
                inputMode="decimal"
                value={form.ip_address}
                onChange={(event) => updateField('ip_address', event.target.value)}
                placeholder="192.168.10.1"
              />
            </label>
          </div>
          <label>
            Location <span className="optional-label">Optional</span>
            <input
              maxLength={255}
              value={form.location ?? ''}
              onChange={(event) => updateField('location', event.target.value)}
              placeholder="Building A, floor 2"
            />
          </label>

          {error ? <p className="form-error" role="alert">{error}</p> : null}

          <footer className="dialog-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="button button-primary" disabled={isSubmitting}>
              {isSubmitting ? <LoaderCircle className="spin" size={16} /> : null}
              Register device
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}