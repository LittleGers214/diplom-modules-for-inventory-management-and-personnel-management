import type { Me } from './types'

export type ModuleAccess = { assets: boolean; processes: boolean; administrator: boolean }

const assetPermissions = new Set([
  'assets.own', 'assets.read', 'assets.manage', 'assets.labels',
  'transfers.read', 'transfers.manage', 'transfers.receive',
  'inventory.observe', 'inventory.manage', 'inventory.approve', 'analytics.read',
])
const processPermissions = new Set(['events.enroll', 'events.manage', 'admissions.manage', 'readiness.read', 'readiness.manage'])

export function moduleAccess(user: Me): ModuleAccess {
  const administrator = user.roles.includes('administrator')
  return {
    administrator,
    assets: administrator || user.permissions.some(permission => assetPermissions.has(permission)),
    processes: administrator || user.permissions.some(permission => processPermissions.has(permission)),
  }
}
