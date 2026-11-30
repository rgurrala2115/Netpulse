export type DeviceType = 'router' | 'switch' | 'server'
export type DeviceStatus = 'online' | 'offline'

export interface DeviceCreate {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status?: DeviceStatus
  location?: string | null
}

export interface DeviceResponse {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
  location: string | null
}

export interface DeviceSummary {
  total_devices: number
  online_count: number
  offline_count: number
  device_types: DeviceType[]
}

export interface AlertResponse {
  device_id: string
  message: string
  timestamp: string
}

export interface HealthResponse {
  status: string
}