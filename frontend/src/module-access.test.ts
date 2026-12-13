import { describe, expect, it } from 'vitest'
import { firstAssetView } from './shell'
import { moduleAccess } from './module-access'
import type { Me } from './types'

function user(roles: string[], permissions: string[]): Me {
  return { id: '1', login: 'user', roles, permissions, scope: 'own', department_ids: [], employee_id: null, must_change_password: false }
}

describe('module access', () => {
  it('gives an administrator both workspaces', () => {
    expect(moduleAccess(user(['administrator'], []))).toEqual({ administrator: true, assets: true, processes: true })
  })

  it('keeps a coordinator in internal processes', () => {
    expect(moduleAccess(user(['event_coordinator'], ['events.manage']))).toEqual({ administrator: false, assets: false, processes: true })
  })

  it('keeps an inventory auditor in property', () => {
    expect(moduleAccess(user(['inventory_auditor'], ['inventory.observe']))).toEqual({ administrator: false, assets: true, processes: false })
  })

  it('offers both allowed modules to an employee', () => {
    expect(moduleAccess(user(['employee'], ['assets.own', 'events.enroll']))).toEqual({ administrator: false, assets: true, processes: true })
  })
})


describe('property entry route', () => {
  it.each([
    [['assets.own'], 'asset-registry'],
    [['transfers.receive'], 'asset-transfers'],
    [['inventory.observe'], 'inventories'],
    [['assets.manage', 'transfers.receive'], 'asset-registry'],
  ])('opens an available page for %j', (permissions, expected) => {
    expect(firstAssetView(permissions as string[])).toBe(expected)
  })
})
