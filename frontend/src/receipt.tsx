import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { CameraScanner } from './inventory'
import type { AssetTransfer } from './types'
import { ErrorNotice, Spinner } from './ui'

type Card = { asset_name: string; inventory_number: string; serial_number: string; source: string; destination: string; accounting_department: string; custodian: string; recipient: string }

export function ReceiptDialog({ row, onClose, onReceived }: { row: AssetTransfer; onClose: () => void; onReceived: () => void }) {
  const [card, setCard] = useState<Card>()
  const [barcode, setBarcode] = useState('')
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const request = useRef({ id: crypto.randomUUID(), body: '' })
  useEffect(() => { api<Card>(`/asset-transfers/${row.id}/receipt-card`).then(setCard).catch(setError) }, [row.id])
  const confirm = async () => {
    if (busy) return
    const content = JSON.stringify({ barcode: barcode.trim(), comment: comment.trim() })
    if (request.current.body !== content) request.current = { id: crypto.randomUUID(), body: content }
    setBusy(true); setError(undefined)
    try {
      await api(`/asset-transfers/${row.id}/confirm-receipt`, { method: 'POST', body: JSON.stringify({ ...JSON.parse(content), request_id: request.current.id }) })
      window.dispatchEvent(new Event('notifications-changed'))
      onReceived()
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  return <div className="modal-layer" role="dialog" aria-modal="true" aria-label="Приёмка оборудования"><button className="modal-backdrop" onClick={onClose} aria-label="Закрыть" /><section className="modal wide-modal panel receipt-dialog"><header><h2>Сверить и принять оборудование</h2><button className="icon-button" onClick={onClose} disabled={busy}>×</button></header><ErrorNotice error={error} />{!card ? <Spinner /> : <><dl className="asset-facts">{Object.entries({ 'Оборудование': card.asset_name, 'Инвентарный номер': card.inventory_number, 'Серийный номер': card.serial_number || '—', 'Откуда': card.source, 'Куда': card.destination, 'Подразделение учёта': card.accounting_department, 'МОЛ (сохраняется)': card.custodian, 'Принимает': card.recipient }).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl><CameraScanner enabled={!busy} onDetected={async code => { setBarcode(code) }} /><form onSubmit={event => { event.preventDefault(); void confirm() }}><label>Код с оборудования · камера, USB или ручной ввод<input autoFocus autoComplete="off" value={barcode} onChange={event => setBarcode(event.target.value)} required pattern="AST-[0-9]{10}" placeholder="AST-0000001234" disabled={busy} /></label><label>Комментарий<textarea value={comment} onChange={event => setComment(event.target.value)} maxLength={1000} disabled={busy} /></label><p>Сверьте сведения с фактически полученным оборудованием. Сканирование само по себе не подтверждает приёмку.</p><footer><button type="button" className="button secondary" onClick={onClose} disabled={busy}>Отмена</button><button className="button primary" disabled={busy || !barcode}>{busy ? 'Подтверждаем…' : 'Подтвердить получение'}</button></footer></form></>}</section></div>
}
