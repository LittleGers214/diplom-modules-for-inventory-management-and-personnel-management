import { describe, expect, it } from 'vitest'
import { classifyOffline, isConflictStatus, isPhotoRequired } from './offline'
import type { InventoryOfflinePackage } from './types'

const payload = { inventory: { id: 'inv' }, offline_until: '2099-01-01T00:00:00Z', locations: [], snapshot: [{ id: 's1', asset_id: 'a1', asset_version: 1, barcode: 'AST-1', inventory_number: '1', name: 'Ноутбук', department_id: 'd', location_id: 'l1', responsible_employee_id: null, asset_status: 'stored' }] } as unknown as InventoryOfflinePackage

describe('offline inventory queue logic', () => {
  it('classifies an unknown label from the immutable package', () => {
    expect(classifyOffline('AST-X', 'l1', 'ok', payload, []).localResultKind).toBe('unknown')
  })

  it('distinguishes a same-place duplicate from a location conflict', () => {
    const prior = [{ barcode: 'AST-1', actualLocationId: 'l1' }] as never[]
    expect(classifyOffline('AST-1', 'l1', 'ok', payload, prior).localResultKind).toBe('duplicate')
    expect(classifyOffline('AST-1', 'l2', 'ok', payload, prior).localResultKind).toBe('location_conflict')
  })

  it('requires evidence for damaged and problematic observations', () => {
    expect(isPhotoRequired({ condition: 'damaged', localResultKind: 'found' })).toBe(true)
    expect(isPhotoRequired({ condition: 'ok', localResultKind: 'unknown' })).toBe(true)
    expect(isPhotoRequired({ condition: 'ok', localResultKind: 'found' })).toBe(false)
  })

  it('only sends validation and permission failures to conflict review', () => {
    expect([403, 409, 422].map(isConflictStatus)).toEqual([true, true, true])
    expect(isConflictStatus(0)).toBe(false)
    expect(isConflictStatus(500)).toBe(false)
  })
})
