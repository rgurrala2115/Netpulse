import { apiGet, apiPatch, apiPost } from './client'
import type {
  AlertResponse,
  DeviceCreate,
  DeviceResponse,
  DeviceStatus,
  DeviceSummary,
  HealthResponse,
} from './types'

export const getDevices = () => apiGet<DeviceResponse[]>('/devices')
export const getDeviceSummary = () =>
  apiGet<DeviceSummary>('/devices/summary')
export const getAlerts = () => apiGet<AlertResponse[]>('/alerts')
export const getHealth = () => apiGet<HealthResponse>('/health')

export const createDevice = (device: DeviceCreate) =>
  apiPost<DeviceResponse, DeviceCreate>('/devices', device)

export const updateDeviceStatus = (
  deviceId: string,
  status: DeviceStatus,
) =>
  apiPatch<DeviceResponse, { status: DeviceStatus }>(
    `/devices/${encodeURIComponent(deviceId)}/status`,
    { status },
  )