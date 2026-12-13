import { FormEvent, useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { ReceiptDialog } from './receipt'
import { useAuth } from './auth'
import type { Asset, AssetTransfer, Department, Employee, Location, Page } from './types'
import { Empty, ErrorNotice, PageHeader, Spinner, useDebounced } from './ui'

type Refs = {
  assets: Asset[]
  departments: Department[]
  locations: Location[]
  employees: Employee[]
}

const emptyRefs: Refs = { assets: [], departments: [], locations: [], employees: [] }

export function AssetTransfersPage() {
  const { user } = useAuth()
  const canManage = user?.permissions.includes('transfers.manage') ?? false
  const canReceive = user?.permissions.includes('transfers.receive') ?? false
  const [data, setData] = useState<Page<AssetTransfer>>()
  const [refs, setRefs] = useState<Refs>(emptyRefs)
  const [status, setStatus] = useState('')
  const [receipt, setReceipt] = useState<AssetTransfer>()
  const [awaiting, setAwaiting] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [document, setDocument] = useState<{ row: AssetTransfer; kind: 'request' | 'waybill' }>()
  const [error, setError] = useState<unknown>()
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true); setError(undefined)
    try {
      const suffix = awaiting ? '&awaiting_me=true' : (status ? `&status=${status}` : '')
      const [transfers, assets, departments, locations, employees] = await Promise.all([
        api<Page<AssetTransfer>>(`/asset-transfers?page_size=100${suffix}`),
        api<Page<Asset>>('/assets?page_size=100'),
        api<Page<Department>>('/departments?page_size=100&is_active=true'),
        api<Page<Location>>('/locations?page_size=100&is_active=true'),
        api<Page<Employee>>('/employees?page_size=100&is_active=true'),
      ])
      setData(transfers)
      setRefs({ assets: assets.items, departments: departments.items, locations: locations.items, employees: employees.items })
    } catch (reason) { setError(reason) } finally { setLoading(false) }
  }, [status, awaiting])

  useEffect(() => { void load() }, [load])
  const decide = async (row: AssetTransfer, action: 'accept' | 'reject') => {
    const prompt = action === 'accept' ? 'Комментарий к получению' : 'Обязательно укажите причину отказа'
    const comment = window.prompt(prompt, action === 'accept' ? 'Получено, комплектность проверена' : '')
    if (comment === null || (action === 'reject' && comment.trim().length < 3)) return
    setError(undefined)
    try {
      await api(`/asset-transfers/${row.id}/${action}`, { method: 'POST', body: JSON.stringify({ comment: comment.trim() }) })
      await load()
    } catch (reason) { setError(reason) }
  }

  return <>
    <PageHeader eyebrow="Движение имущества" title="Передачи и выдача в пользование" description="Система отдельно хранит МОЛ и сотрудника, который пользуется оборудованием без материальной ответственности." action={canManage && <button className="button primary" onClick={() => setCreateOpen(true)}>+ Новая операция</button>} />
    <ErrorNotice error={error} onClose={() => setError(undefined)} />
    <div className="toolbar"><button className="button secondary" onClick={() => setAwaiting(value => !value)}>{awaiting ? 'Показать все передачи' : 'Ожидают моей приёмки'}</button><select value={status} onChange={event => setStatus(event.target.value)} aria-label="Статус передачи"><option value="">Все статусы</option><option value="pending">Ожидают подтверждения</option><option value="accepted">Приняты</option><option value="rejected">Отклонены</option></select></div>
    <section className="panel table-panel">{loading ? <Spinner /> : !data?.items.length ? <Empty title="Операций пока нет" text="МОЛ может оформить передачу ответственности или выдать оборудование сотруднику в пользование." /> : <div className="table-scroll"><table><thead><tr><th>Сценарий</th><th>Объект</th><th>Маршрут</th><th>{'Получатель / пользователь'}</th><th>Документы</th><th>Статус</th><th /></tr></thead><tbody>{data.items.map(row => <tr key={row.id}><td><span className={`badge ${row.transfer_type === 'responsibility' ? 'badge-muted' : 'badge-active'}`}>{typeText(row.transfer_type)}</span></td><td><strong>{row.details?.asset_name ?? name(refs.assets, row.asset_id)}</strong><small className="cell-note">{row.details?.barcode ?? refs.assets.find(item => item.id === row.asset_id)?.barcode ?? '—'}</small></td><td>{row.details?.source ?? name(refs.locations, row.from_location_id)} → {row.details?.destination ?? name(refs.locations, row.to_location_id)}<small className="cell-note">Подразделение назначения: {row.details?.destination_department ?? name(refs.departments, row.to_department_id)}</small></td><td>{row.details?.recipient ?? name(refs.employees, row.to_employee_id)}<small className="cell-note">{row.transfer_type === 'usage' ? 'Без материальной ответственности' : row.transfer_type === 'relocation' ? 'Принимающий · МОЛ сохранён' : 'Новый МОЛ'}</small></td><td><button className="text-button" onClick={() => setDocument({ row, kind: 'request' })}>Заявка {row.request_number}</button>{row.waybill_number ? <button className="text-button" onClick={() => setDocument({ row, kind: 'waybill' })}>Накладная {row.waybill_number}</button> : <small className="cell-note">Накладная после получения</small>}<small className="cell-note">{row.basis}</small>{row.decision_comment && <small className="cell-note">Итог: {row.decision_comment}</small>}</td><td><span className={`badge ${row.status === 'accepted' ? 'badge-active' : row.status === 'rejected' ? 'badge-danger' : 'badge-muted'}`}>{statusText(row.status)}</span>{row.decided_at && <small className="cell-note">{new Date(row.decided_at).toLocaleString('ru-RU')}</small>}{row.verified_barcode && <small className="cell-note">Метка проверена</small>}</td><td>{canReceive && row.status === 'pending' && user?.employee_id === row.to_employee_id && <div className="result-actions"><button className="text-button" onClick={() => row.transfer_type === 'relocation' ? setReceipt(row) : void decide(row, 'accept')}>Принять</button><button className="text-button danger-text" onClick={() => void decide(row, 'reject')}>Отказаться</button></div>}</td></tr>)}</tbody></table></div>}</section>
    {receipt && <ReceiptDialog row={receipt} onClose={() => setReceipt(undefined)} onReceived={() => { setReceipt(undefined); void load() }} />}
    {createOpen && <TransferCreate refs={refs} onClose={() => setCreateOpen(false)} onCreated={() => { setCreateOpen(false); void load() }} />}
    {document && <TransferDocument refs={refs} row={document.row} kind={document.kind} onClose={() => setDocument(undefined)} />}
  </>
}

function TransferDocument({ refs, row, kind, onClose }: { refs: Refs; row: AssetTransfer; kind: 'request' | 'waybill'; onClose: () => void }) {
  const asset = refs.assets.find(item => item.id === row.asset_id)
  const number = kind === 'request' ? row.request_number : row.waybill_number
  const relocation = row.transfer_type === 'relocation'
  return <div className="modal-layer" role="dialog" aria-modal="true"><button className="modal-backdrop" onClick={onClose} aria-label="Закрыть" /><section className="modal wide-modal panel"><header><div><span className="eyebrow">Складской документ</span><h2>{relocation ? (kind === 'request' ? 'Заявка на перемещение имущества' : 'Накладная на перемещение имущества') : (kind === 'request' ? 'Заявка на выдачу имущества' : 'Накладная на передачу имущества')}</h2></div><button className="icon-button" onClick={onClose}>×</button></header><div className="document-sheet"><div><strong>Номер: {number}</strong><small className="cell-note">Статус операции: {statusText(row.status)}</small></div><dl className="asset-facts"><div><dt>Имущество</dt><dd>{row.details?.asset_name ?? asset?.name ?? '—'}</dd></div><div><dt>Инвентарный номер</dt><dd>{row.details?.inventory_number ?? asset?.inventory_number ?? '—'}</dd></div><div><dt>Штрихкод</dt><dd>{row.details?.barcode ?? asset?.barcode ?? '—'}</dd></div><div><dt>{relocation ? 'МОЛ (сохраняется)' : 'Передающий МОЛ'}</dt><dd>{row.details?.custodian ?? name(refs.employees, row.from_employee_id)}</dd></div><div><dt>Получатель</dt><dd>{row.details?.recipient ?? name(refs.employees, row.to_employee_id)}</dd></div><div><dt>Сценарий</dt><dd>{typeText(row.transfer_type)}</dd></div><div><dt>{relocation ? 'Место назначения' : 'Место использования'}</dt><dd>{row.details?.destination ?? name(refs.locations, row.to_location_id)}</dd></div>{relocation && <><div><dt>Откуда</dt><dd>{row.details?.source ?? name(refs.locations, row.from_location_id)}</dd></div><div><dt>Подразделение назначения</dt><dd>{row.details?.destination_department ?? name(refs.departments, row.to_department_id)}</dd></div><div><dt>Подразделение учёта (сохраняется)</dt><dd>{row.details?.accounting_department ?? name(refs.departments, row.from_department_id)}</dd></div></>}<div><dt>Основание и цель</dt><dd>{row.basis}</dd></div></dl>{row.comment && <p><strong>{relocation ? 'Комментарий отправителя:' : 'Указания МОЛ:'}</strong> {row.comment}</p>}{kind === 'waybill' && row.decision_comment && <p><strong>Подтверждение получателя:</strong> {row.decision_comment}</p>}{row.verified_barcode && <p>Метка проверена: {row.verified_barcode}. Принял: {row.details?.recipient}. {row.decided_at && new Date(row.decided_at).toLocaleString('ru-RU')}. МОЛ сохранён.</p>}<div className="signature-lines"><p>{relocation ? 'Передал' : 'Передающий МОЛ'} __________________ / __________________</p><p>{relocation ? 'Принял' : 'Получатель'} __________________ / __________________</p>{relocation && <p>Перемещение не изменяет материальную ответственность.</p>}</div></div><footer><button className="button secondary" onClick={onClose}>Закрыть</button><a className="button primary" href={`/api/v1/asset-transfers/${row.id}/documents/${kind}.pdf`} download>Скачать PDF</a></footer></section></div>
}

function TransferCreate({ refs, onClose, onCreated }: { refs: Refs; onClose: () => void; onCreated: () => void }) {
  const [transferType, setTransferType] = useState<AssetTransfer['transfer_type']>('responsibility')
  const [assetId, setAssetId] = useState('')
  const [department, setDepartment] = useState('')
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError(undefined)
    const form = new FormData(event.currentTarget)
    try {
      await api(`/assets/${assetId}/transfers`, { method: 'POST', body: JSON.stringify({ transfer_type: transferType, to_department_id: department, to_location_id: form.get('to_location_id'), to_employee_id: form.get('to_employee_id'), basis: form.get('basis'), comment: form.get('comment'), to_storage: form.get('to_storage') !== 'false' }) })
      onCreated()
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  const selectedAsset = refs.assets.find(item => item.id === assetId)
  const setAsset = (id: string) => { setAssetId(id); setDepartment(transferType === 'usage' ? refs.assets.find(item => item.id === id)?.department_id ?? '' : '') }
  return <div className="modal-layer" role="dialog" aria-modal="true"><button className="modal-backdrop" onClick={onClose} aria-label="Закрыть" /><form className="modal wide-modal panel" onSubmit={submit}>
    <header><div><span className="eyebrow">Складская заявка</span><h2>{typeText(transferType)}</h2></div><button type="button" className="icon-button" onClick={onClose}>×</button></header><ErrorNotice error={error} />
    <p className="form-help">{transferType === 'relocation' ? 'Место изменится после сверки метки и подтверждения получателем. МОЛ и подразделение учёта сохраняются.' : 'После подтверждения получателем появится накладная. При выдаче в пользование МОЛ сохраняется.'}</p>
    <div className="form-grid">
      <label>Сценарий<select value={transferType} onChange={event => { const next = event.target.value as AssetTransfer['transfer_type']; setTransferType(next); setDepartment(next === 'usage' ? selectedAsset?.department_id ?? '' : '') }}><option value="responsibility">Передача ответственности МОЛ</option><option value="usage">Выдача в пользование без ответственности</option><option value="relocation">Перемещение без смены МОЛ</option></select></label>
      <label>Оборудование<select required value={assetId} onChange={event => setAsset(event.target.value)}><option value="">Не выбрано</option>{refs.assets.filter(item => item.is_active).map(item => <option key={item.id} value={item.id}>{item.name} · {item.inventory_number}</option>)}</select></label>
      <TransferOption key={`dept-${assetId}-${transferType}`} assetId={assetId} kind="departments" label="Подразделение назначения" name="to_department_id" value={department} onChange={setDepartment} onlyId={transferType === 'usage' ? selectedAsset?.department_id : undefined} />
      <TransferOption key={`location-${assetId}-${department}`} assetId={assetId} departmentId={department} kind="locations" label="Место назначения" name="to_location_id" />
      <TransferOption key={`employee-${assetId}-${department}`} assetId={assetId} departmentId={department} kind="employees" label={transferType === 'relocation' ? 'Принимающий сотрудник' : transferType === 'responsibility' ? 'Новый МОЛ' : 'Пользователь оборудования'} name="to_employee_id" />
      {transferType === 'relocation' && <label>После приёмки<select name="to_storage"><option value="true">На хранение · снять пользователя</option><option value="false">Сохранить текущее использование</option></select></label>}
      <label>Цель и основание заявки<input name="basis" required minLength={3} maxLength={500} /></label>
    </div>
    <label>Комментарий<textarea name="comment" rows={3} maxLength={2000} /></label><footer><button type="button" className="button secondary" onClick={onClose}>Отмена</button><button className="button primary" disabled={busy}>{busy ? 'Регистрируем…' : 'Зарегистрировать заявку'}</button></footer>
  </form></div>
}

function TransferOption({ assetId, departmentId, kind, label, name, value, onChange, onlyId }: { assetId: string; departmentId?: string; kind: string; label: string; name: string; value?: string; onChange?: (value: string) => void; onlyId?: string }) {
  const [data, setData] = useState<Page<{ id: string; label: string }>>()
  const [query, setQuery] = useState(''); const search = useDebounced(query)
  const [error, setError] = useState<unknown>()
  useEffect(() => {
    if (!assetId || (kind !== 'departments' && !departmentId)) { setData(undefined); return }
    let active = true
    const params = new URLSearchParams({ kind, page_size: '100', q: search }); if (departmentId) params.set('department_id', departmentId)
    api<Page<{ id: string; label: string }>>(`/assets/${assetId}/transfer-options?${params}`).then(result => { if (active) { setData(result); setError(undefined) } }).catch(reason => { if (active) setError(reason) })
    return () => { active = false }
  }, [assetId, departmentId, kind, search])
  return <div className="transfer-option"><label>{label}<select name={name} value={value} onChange={event => onChange?.(event.target.value)} required disabled={!data}><option value="">Не выбрано</option>{data?.items.filter(item => !onlyId || item.id === onlyId).map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>{(!!query || (data?.total ?? 0) > 100) && <input aria-label={`Поиск: ${label}`} placeholder="Уточните поиск" value={query} onChange={event => setQuery(event.target.value)} />}<ErrorNotice error={error} /></div>
}

function name(items: ({ id: string; name?: string; full_name?: string })[], id?: string | null) { const item = items.find(value => value.id === id); return item?.name ?? item?.full_name ?? '—' }
function statusText(value: AssetTransfer['status']) { return ({ pending: 'Ожидает', accepted: 'Принято', rejected: 'Отклонено', cancelled: 'Отменено' })[value] }
function typeText(value: AssetTransfer['transfer_type']) { return value === 'relocation' ? 'Перемещение без смены МОЛ' : value === 'responsibility' ? 'Смена МОЛ' : 'Выдача в пользование' }

