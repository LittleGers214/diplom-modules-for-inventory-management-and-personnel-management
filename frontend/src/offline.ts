import { api, apiBinary } from './api'
import type { InventoryObservation, InventoryOfflinePackage } from './types'

export type SyncState = 'pending' | 'syncing' | 'synced' | 'conflict'
export type OfflinePhoto = {
  id: string
  observationRequestId: string
  blob: Blob
  mimeType: 'image/webp' | 'image/jpeg'
  createdAt: string
  state: Exclude<SyncState, 'syncing'>
  serverId?: string
  error?: string
}
export type OfflineObservation = {
  requestId: string
  inventoryId: string
  barcode: string
  actualLocationId: string
  actualEmployeeId: string | null
  condition: string | null
  createdAt: string
  state: SyncState
  localResultKind: InventoryObservation['result_kind']
  localMessage: string
  serverObservation?: InventoryObservation
  error?: string
}
export type StoredTour = { inventoryId: string; expiresAt: string; payload: InventoryOfflinePackage; savedAt: string }

const DB_NAME = 'diploma-inventory-offline'
const DB_VERSION = 1
const STORES = { tours: 'tours', observations: 'observations', photos: 'photos' } as const

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(STORES.tours)) db.createObjectStore(STORES.tours, { keyPath: 'inventoryId' })
      if (!db.objectStoreNames.contains(STORES.observations)) {
        const store = db.createObjectStore(STORES.observations, { keyPath: 'requestId' })
        store.createIndex('inventoryId', 'inventoryId')
      }
      if (!db.objectStoreNames.contains(STORES.photos)) {
        const store = db.createObjectStore(STORES.photos, { keyPath: 'id' })
        store.createIndex('observationRequestId', 'observationRequestId')
      }
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

async function transaction<T>(storeName: string, mode: IDBTransactionMode, action: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, mode)
    const request = action(tx.objectStore(storeName))
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
    tx.oncomplete = () => db.close()
    tx.onerror = () => reject(tx.error)
  })
}

export async function saveTour(payload: InventoryOfflinePackage): Promise<StoredTour> {
  const tour = { inventoryId: payload.inventory.id, expiresAt: payload.offline_until, payload, savedAt: new Date().toISOString() }
  await transaction(STORES.tours, 'readwrite', store => store.put(tour))
  return tour
}

export async function getTour(inventoryId: string): Promise<StoredTour | undefined> {
  return transaction(STORES.tours, 'readonly', store => store.get(inventoryId))
}

export async function removeTour(inventoryId: string) {
  await transaction(STORES.tours, 'readwrite', store => store.delete(inventoryId))
}

export async function putObservation(item: OfflineObservation) {
  await transaction(STORES.observations, 'readwrite', store => store.put(item))
}

export async function listObservations(inventoryId: string): Promise<OfflineObservation[]> {
  const rows = await transaction<OfflineObservation[]>(STORES.observations, 'readonly', store => store.index('inventoryId').getAll(inventoryId))
  return rows.sort((a, b) => a.createdAt.localeCompare(b.createdAt))
}

export async function putPhoto(photo: OfflinePhoto) {
  await transaction(STORES.photos, 'readwrite', store => store.put(photo))
}

export async function deletePhoto(id: string) {
  await transaction(STORES.photos, 'readwrite', store => store.delete(id))
}

export async function listPhotos(requestId: string): Promise<OfflinePhoto[]> {
  return transaction(STORES.photos, 'readonly', store => store.index('observationRequestId').getAll(requestId))
}

export async function hasPendingWork(): Promise<boolean> {
  if (typeof indexedDB === 'undefined') return false
  const db = await openDb()
  return new Promise(resolve => {
    const tx = db.transaction([STORES.observations, STORES.photos], 'readonly')
    let pending = false
    let remaining = 2
    const done = () => { remaining -= 1; if (!remaining) { db.close(); resolve(pending) } }
    for (const name of [STORES.observations, STORES.photos]) {
      const request = tx.objectStore(name).getAll()
      request.onsuccess = () => { pending ||= request.result.some((item: { state: string }) => item.state !== 'synced'); done() }
      request.onerror = done
    }
  })
}

export function classifyOffline(barcode: string, locationId: string, condition: string | null, payload: InventoryOfflinePackage, prior: OfflineObservation[]): Pick<OfflineObservation, 'localResultKind' | 'localMessage'> {
  const asset = payload.snapshot.find(item => item.barcode === barcode)
  if (!asset) return { localResultKind: 'unknown', localMessage: 'Метка отсутствует в загруженном снимке' }
  if (asset.asset_status === 'written_off' || asset.asset_status === 'annulled') return { localResultKind: 'inactive', localMessage: 'Объект неактивен' }
  const locations = new Set(prior.filter(item => item.barcode === barcode).map(item => item.actualLocationId))
  if (locations.size && !locations.has(locationId)) return { localResultKind: 'location_conflict', localMessage: 'Объект отмечен в разных местах' }
  if (locations.has(locationId)) return { localResultKind: 'duplicate', localMessage: 'Повторное сканирование в этом месте' }
  if (condition === 'damaged') return { localResultKind: 'found', localMessage: 'Объект найден, отмечено повреждение' }
  return { localResultKind: 'found', localMessage: 'Объект найден в офлайн-снимке' }
}

export function isPhotoRequired(item: Pick<OfflineObservation, 'condition' | 'localResultKind'>) {
  return item.condition === 'damaged' || ['unknown', 'outside_scope', 'inactive', 'location_conflict'].includes(item.localResultKind)
}

export function isConflictStatus(status: number) { return status === 403 || status === 409 || status === 422 }

export async function synchronizeQueue(inventoryId: string, onChange?: () => void): Promise<void> {
  if (!navigator.onLine) return
  const rows = await listObservations(inventoryId)
  for (const row of rows) {
    if (row.state === 'conflict') continue
    if (row.state === 'synced' && row.serverObservation) {
      const photos = await listPhotos(row.requestId)
      for (const photo of photos.filter(item => item.state !== 'synced')) {
        try {
          const uploaded = await apiBinary<{ id: string }>(`/observations/${row.serverObservation.id}/photos?photo_id=${encodeURIComponent(photo.id)}`, photo.blob, photo.mimeType)
          await putPhoto({ ...photo, state: 'synced', serverId: uploaded.id, error: undefined })
        } catch (reason) {
          const status = typeof reason === 'object' && reason && 'status' in reason ? Number(reason.status) : 0
          await putPhoto({ ...photo, state: isConflictStatus(status) ? 'conflict' : 'pending', error: reason instanceof Error ? reason.message : 'Ошибка синхронизации' })
        }
      }
      onChange?.(); continue
    }
    const syncing = { ...row, state: 'syncing' as const }; await putObservation(syncing); onChange?.()
    try {
      const result = await api<InventoryObservation>(`/inventories/${inventoryId}/observations`, { method: 'POST', body: JSON.stringify({ request_id: row.requestId, barcode: row.barcode, actual_location_id: row.actualLocationId, actual_employee_id: row.actualEmployeeId, condition: row.condition }) })
      const photos = await listPhotos(row.requestId)
      for (const photo of photos.filter(item => item.state !== 'synced')) {
        const uploaded = await apiBinary<{ id: string }>(`/observations/${result.id}/photos?photo_id=${encodeURIComponent(photo.id)}`, photo.blob, photo.mimeType)
        await putPhoto({ ...photo, state: 'synced', serverId: uploaded.id, error: undefined })
      }
      await putObservation({ ...row, state: 'synced', serverObservation: result, localResultKind: result.result_kind, localMessage: result.message, error: undefined })
    } catch (reason) {
      const status = typeof reason === 'object' && reason && 'status' in reason ? Number(reason.status) : 0
      await putObservation({ ...row, state: isConflictStatus(status) ? 'conflict' : 'pending', error: reason instanceof Error ? reason.message : 'Ошибка синхронизации' })
    }
    onChange?.()
  }
}

export async function resizePhoto(file: File): Promise<{ blob: Blob; mimeType: 'image/webp' | 'image/jpeg' }> {
  if (!file.type.startsWith('image/') || file.type === 'image/svg+xml') throw new Error('Выберите фотографию JPEG, PNG или WebP.')
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas'); canvas.width = Math.round(bitmap.width * scale); canvas.height = Math.round(bitmap.height * scale)
  const context = canvas.getContext('2d'); if (!context) throw new Error('Браузер не смог обработать фотографию.')
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height); bitmap.close()
  const encode = (type: string, quality: number) => new Promise<Blob>((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Не удалось обработать фотографию.')), type, quality))
  let mimeType: 'image/webp' | 'image/jpeg' = 'image/webp'; let blob = await encode(mimeType, .82)
  if (blob.size > 2_000_000) { mimeType = 'image/jpeg'; blob = await encode(mimeType, .72) }
  if (blob.size > 2_000_000) throw new Error('После обработки фотография превышает 2 МБ.')
  return { blob, mimeType }
}
