import { useDeferredValue, useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Bell,
  Check,
  CircleHelp,
  LayoutDashboard,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Wifi,
  X,
} from 'lucide-react'
import { BrowserRouter, Link, useLocation, useNavigate } from 'react-router-dom'
import type { AlertResponse, DeviceResponse, DeviceStatus, DeviceSummary } from './api/types'
import { getAlerts, getDeviceSummary, getDevices, getHealth, updateDeviceStatus } from './api/netpulse'
import { AddDeviceDialog } from './components/AddDeviceDialog'
import { DeviceTable } from './components/DeviceTable'
import './App.css'

type ViewName = 'overview' | 'devices' | 'alerts'
type StatusFilter = 'all' | DeviceStatus

const emptySummary: DeviceSummary = {
  total_devices: 0,
  online_count: 0,
  offline_count: 0,
  device_types: [],
}

async function loadDashboard() {
  const [devices, summary, alerts, health] = await Promise.all([
    getDevices(),
    getDeviceSummary(),
    getAlerts(),
    getHealth(),
  ])
  return { devices, summary, alerts, health }
}

function formatTimestamp(value: string) {
  return new Intl.DateTimeFormat('en', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(value))
}

function Dashboard() {
  const location = useLocation()
  const navigate = useNavigate()
  const view: ViewName = location.pathname === '/devices'
    ? 'devices'
    : location.pathname === '/alerts'
      ? 'alerts'
      : 'overview'

  function setView(nextView: ViewName) {
    navigate(nextView === 'overview' ? '/' : `/${nextView}`)
  }

  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [summary, setSummary] = useState(emptySummary)
  const [alerts, setAlerts] = useState<AlertResponse[]>([])
  const [apiOnline, setApiOnline] = useState<boolean | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [showAddDialog, setShowAddDialog] = useState(false)
  const [busyDeviceId, setBusyDeviceId] = useState<string | null>(null)
  const [refreshSequence, setRefreshSequence] = useState(0)
  const deferredQuery = useDeferredValue(query)

  useEffect(() => {
    let active = true

    async function refresh() {
      try {
        const result = await loadDashboard()
        if (!active) return
        setDevices(result.devices)
        setSummary(result.summary)
        setAlerts(result.alerts)
        setApiOnline(result.health.status === 'ok')
        setLoadError('')
      } catch (error) {
        if (!active) return
        setApiOnline(false)
        setLoadError(error instanceof Error ? error.message : 'Unable to reach the API.')
      } finally {
        if (active) {
          setIsLoading(false)
          setIsRefreshing(false)
        }
      }
    }

    void refresh()
    const intervalId = window.setInterval(() => void refresh(), 30_000)
    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [refreshSequence])

  const filteredDevices = devices.filter((device) => {
    const normalizedQuery = deferredQuery.trim().toLowerCase()
    const matchesQuery =
      normalizedQuery.length === 0 ||
      [device.device_id, device.name, device.ip_address, device.location ?? '']
        .some((value) => value.toLowerCase().includes(normalizedQuery))
    const matchesStatus = statusFilter === 'all' || device.status === statusFilter
    return matchesQuery && matchesStatus
  })

  function requestRefresh() {
    setIsRefreshing(true)
    setRefreshSequence((current) => current + 1)
  }

  async function handleToggleStatus(device: DeviceResponse) {
    const nextStatus: DeviceStatus = device.status === 'online' ? 'offline' : 'online'
    setActionError('')
    setBusyDeviceId(device.device_id)
    try {
      await updateDeviceStatus(device.device_id, nextStatus)
      requestRefresh()
    } catch (error) {
      setActionError(error instanceof Error ? error.message : 'Unable to update device status.')
    } finally {
      setBusyDeviceId(null)
    }
  }

  function handleCreated() {
    setShowAddDialog(false)
    requestRefresh()
  }

  const viewTitle = view === 'overview' ? 'Network overview' : view === 'devices' ? 'Devices' : 'Alerts'
  const onlineShare = summary.total_devices
    ? Math.round((summary.online_count / summary.total_devices) * 100)
    : 0

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand-lockup" to="/">
          <span className="brand-mark"><Activity size={21} strokeWidth={2.2} /></span>
          <span className="brand-copy">
            <strong>netpulse</strong>
            <small>NETWORK OPERATIONS</small>
          </span>
        </Link>

        <div className="nav-caption">WORKSPACE</div>
        <nav className="primary-nav" aria-label="Main navigation">
          <button className={view === 'overview' ? 'nav-item active' : 'nav-item'} onClick={() => setView('overview')}>
            <LayoutDashboard size={18} />
            <span>Overview</span>
          </button>
          <button className={view === 'devices' ? 'nav-item active' : 'nav-item'} onClick={() => setView('devices')}>
            <Wifi size={18} />
            <span>Devices</span>
            <span className="nav-count">{summary.total_devices}</span>
          </button>
          <button className={view === 'alerts' ? 'nav-item active' : 'nav-item'} onClick={() => setView('alerts')}>
            <Bell size={18} />
            <span>Alerts</span>
            {summary.offline_count > 0 ? <span className="nav-count alert-count">{summary.offline_count}</span> : null}
          </button>
        </nav>

        <div className="sidebar-bottom">
          <div className={`api-status ${apiOnline ? 'connected' : apiOnline === false ? 'disconnected' : ''}`}>
            <span className="api-status-dot" />
            <span>
              <strong>{apiOnline ? 'API connected' : apiOnline === false ? 'API unavailable' : 'Checking API'}</strong>
              <small>localhost:8000</small>
            </span>
          </div>
          <div className="sidebar-footnote"><ShieldCheck size={14} /> NetPulse monitor</div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>NetPulse</span><span className="crumb-slash">/</span><strong>{viewTitle}</strong></div>
          <div className="topbar-actions">
            <span className={`connection-label ${apiOnline ? 'is-up' : apiOnline === false ? 'is-down' : ''}`}>
              <span className="status-dot" />
              {apiOnline ? 'Operational' : apiOnline === false ? 'Connection issue' : 'Connecting'}
            </span>
            <button
              className="icon-button refresh-button"
              type="button"
              onClick={requestRefresh}
              title="Refresh data"
              aria-label="Refresh data"
              disabled={isRefreshing}
            >
              <RefreshCw className={isRefreshing ? 'spin' : ''} size={17} />
            </button>
          </div>
        </header>

        <div className="page-content">
          <section className="page-heading">
            <div>
              <span className="eyebrow">NETWORK MONITORING</span>
              <h1>{viewTitle}</h1>
              <p>{view === 'overview' ? 'Live status across your managed network.' : view === 'devices' ? 'Inventory and operational status for managed devices.' : 'Offline transitions recorded by NetPulse.'}</p>
            </div>
            <button className="button button-primary add-device-button" onClick={() => setShowAddDialog(true)}>
              <Plus size={17} />
              Add device
            </button>
          </section>

          {loadError ? (
            <div className="notice notice-error" role="alert">
              <AlertTriangle size={18} />
              <span><strong>Could not load network data.</strong> {loadError}</span>
              <button type="button" className="icon-button" aria-label="Dismiss error" onClick={() => setLoadError('')}><X size={16} /></button>
            </div>
          ) : null}
          {actionError ? (
            <div className="notice notice-error" role="alert">
              <AlertTriangle size={18} />
              <span>{actionError}</span>
              <button type="button" className="icon-button" aria-label="Dismiss error" onClick={() => setActionError('')}><X size={16} /></button>
            </div>
          ) : null}

          {isLoading ? (
            <div className="loading-state"><LoaderCircle className="spin" size={22} /> Loading network data</div>
          ) : view === 'overview' ? (
            <>
              <section className="metric-grid" aria-label="Network summary">
                <article className="metric-block">
                  <div className="metric-label"><span className="metric-icon total"><Wifi size={16} /></span> Total devices</div>
                  <strong className="metric-value">{summary.total_devices}</strong>
                  <span className="metric-foot">Registered inventory</span>
                </article>
                <article className="metric-block">
                  <div className="metric-label"><span className="metric-icon online"><Check size={16} /></span> Online</div>
                  <strong className="metric-value">{summary.online_count}</strong>
                  <span className="metric-foot">{onlineShare}% of devices</span>
                </article>
                <article className="metric-block">
                  <div className="metric-label"><span className="metric-icon offline"><AlertTriangle size={16} /></span> Offline</div>
                  <strong className="metric-value">{summary.offline_count}</strong>
                  <span className="metric-foot">Requires attention</span>
                </article>
                <article className="metric-block">
                  <div className="metric-label"><span className="metric-icon alerts"><Bell size={16} /></span> Alerts</div>
                  <strong className="metric-value">{alerts.length}</strong>
                  <span className="metric-foot">Recorded transitions</span>
                </article>
              </section>

              <section className="overview-grid">
                <div className="surface device-surface">
                  <div className="surface-heading">
                    <div><span className="eyebrow">INVENTORY</span><h2>Devices</h2></div>
                    <button className="text-button" onClick={() => setView('devices')}>View all <ArrowUpRight size={15} /></button>
                  </div>
                  <DeviceTable
                    devices={devices.slice(0, 5)}
                    busyDeviceId={busyDeviceId}
                    onToggleStatus={handleToggleStatus}
                  />
                </div>

                <aside className="surface pulse-surface">
                  <div className="surface-heading">
                    <div><span className="eyebrow">CURRENT STATE</span><h2>Network pulse</h2></div>
                    <span className="pulse-icon"><Activity size={17} /></span>
                  </div>
                  <div className="pulse-total"><strong>{onlineShare}<span>%</span></strong><small>devices online</small></div>
                  <div className="distribution-track" aria-label={`${onlineShare}% of devices online`}>
                    <span style={{ width: `${onlineShare}%` }} />
                  </div>
                  <div className="distribution-legend">
                    <span><i className="legend-online" /> Online <strong>{summary.online_count}</strong></span>
                    <span><i className="legend-offline" /> Offline <strong>{summary.offline_count}</strong></span>
                  </div>
                  <div className={`pulse-message ${summary.offline_count ? 'has-offline' : ''}`}>
                    {summary.offline_count ? <ArrowDownRight size={16} /> : <Check size={16} />}
                    <span>{summary.offline_count ? `${summary.offline_count} device${summary.offline_count === 1 ? '' : 's'} need attention` : 'All registered devices are online'}</span>
                  </div>
                </aside>
              </section>

              <section className="surface recent-alerts-surface">
                <div className="surface-heading">
                  <div><span className="eyebrow">EVENT LOG</span><h2>Recent alerts</h2></div>
                  <button className="text-button" onClick={() => setView('alerts')}>Alert history <ArrowUpRight size={15} /></button>
                </div>
                {alerts.length === 0 ? (
                  <div className="compact-empty"><CircleHelp size={17} /><span>No offline transition alerts recorded.</span></div>
                ) : (
                  <div className="recent-alert-list">
                    {alerts.slice(0, 4).map((alert, index) => (
                      <div className="recent-alert-row" key={`${alert.device_id}-${alert.timestamp}-${index}`}>
                        <span className="alert-mark"><AlertTriangle size={15} /></span>
                        <span className="alert-message"><strong>{alert.device_id}</strong><small>{alert.message}</small></span>
                        <time>{formatTimestamp(alert.timestamp)}</time>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </>
          ) : view === 'devices' ? (
            <section className="surface inventory-surface">
              <div className="inventory-toolbar">
                <div className="search-field">
                  <Search size={17} />
                  <input
                    aria-label="Search devices"
                    placeholder="Search name, ID, IP or location"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                </div>
                <div className="filter-tabs" role="group" aria-label="Filter devices by status">
                  {(['all', 'online', 'offline'] as const).map((filter) => (
                    <button
                      key={filter}
                      className={statusFilter === filter ? 'filter-tab selected' : 'filter-tab'}
                      onClick={() => setStatusFilter(filter)}
                    >
                      {filter === 'all' ? 'All' : filter[0].toUpperCase() + filter.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
              <DeviceTable devices={filteredDevices} busyDeviceId={busyDeviceId} onToggleStatus={handleToggleStatus} />
              <footer className="table-footer">
                <span>Showing {filteredDevices.length} of {devices.length} devices</span>
                <span>{summary.online_count} online <i /> {summary.offline_count} offline</span>
              </footer>
            </section>
          ) : (
            <section className="surface alerts-surface">
              <div className="surface-heading alert-page-heading">
                <div><span className="eyebrow">EVENT LOG</span><h2>Offline transitions</h2></div>
                <span className="alert-total"><Bell size={15} /> {alerts.length} total</span>
              </div>
              {alerts.length === 0 ? (
                <div className="empty-state"><Bell size={22} /><strong>No alerts yet</strong><span>Offline transitions will appear here.</span></div>
              ) : (
                <div className="timeline-list">
                  {alerts.map((alert, index) => (
                    <article className="timeline-item" key={`${alert.device_id}-${alert.timestamp}-${index}`}>
                      <span className="timeline-marker"><AlertTriangle size={16} /></span>
                      <div className="timeline-copy">
                        <div className="timeline-title"><strong>{alert.message}</strong><span className="status-pill offline"><span className="status-dot" />offline</span></div>
                        <span className="timeline-device">Device ID <code>{alert.device_id}</code></span>
                      </div>
                      <time>{formatTimestamp(alert.timestamp)}</time>
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}

          <footer className="page-footer">
            <span><span className="footer-pulse" /> Live refresh every 30 seconds</span>
            <span>NetPulse <i /> API v1</span>
          </footer>
        </div>
      </main>

      {showAddDialog ? <AddDeviceDialog onClose={() => setShowAddDialog(false)} onCreated={handleCreated} /> : null}
    </div>
  )
}

function App() {
  return (
    <BrowserRouter>
      <Dashboard />
    </BrowserRouter>
  )
}

export default App