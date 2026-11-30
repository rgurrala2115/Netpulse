import { LoaderCircle, MapPin, Network, Power } from 'lucide-react'
import type { DeviceResponse } from '../api/types'

interface DeviceTableProps {
  devices: DeviceResponse[]
  busyDeviceId?: string | null
  onToggleStatus: (device: DeviceResponse) => void
}

export function DeviceTable({
  devices,
  busyDeviceId,
  onToggleStatus,
}: DeviceTableProps) {
  if (devices.length === 0) {
    return (
      <div className="empty-state">
        <Network size={22} strokeWidth={1.7} />
        <strong>No devices match this view</strong>
        <span>Try another filter or register a device.</span>
      </div>
    )
  }

  return (
    <div className="table-scroll">
      <table className="device-table">
        <thead>
          <tr>
            <th>Device</th>
            <th>Type</th>
            <th>Address</th>
            <th>Location</th>
            <th>Status</th>
            <th><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {devices.map((device) => {
            const isBusy = busyDeviceId === device.device_id
            const nextStatus = device.status === 'online' ? 'offline' : 'online'

            return (
              <tr key={device.device_id}>
                <td>
                  <div className="device-name-cell">
                    <span className={`device-glyph ${device.device_type}`}>
                      <Network size={16} />
                    </span>
                    <span>
                      <strong>{device.name}</strong>
                      <small>{device.device_id}</small>
                    </span>
                  </div>
                </td>
                <td className="type-cell">{device.device_type}</td>
                <td className="mono-cell">{device.ip_address}</td>
                <td>
                  <span className="location-cell">
                    {device.location ? <MapPin size={13} /> : null}
                    {device.location || '—'}
                  </span>
                </td>
                <td>
                  <span className={`status-pill ${device.status}`}>
                    <span className="status-dot" />
                    {device.status}
                  </span>
                </td>
                <td className="action-cell">
                  <button
                    type="button"
                    className="icon-button row-action"
                    title={`Set ${device.name} ${nextStatus}`}
                    aria-label={`Set ${device.name} ${nextStatus}`}
                    disabled={isBusy}
                    onClick={() => onToggleStatus(device)}
                  >
                    {isBusy ? (
                      <LoaderCircle className="spin" size={17} />
                    ) : (
                      <Power size={17} />
                    )}
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}