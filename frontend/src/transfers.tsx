import { FormEvent, useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { useAuth } from './auth'
import type { Asset, AssetTransfer, Department, Employee, Location, Page } from './types'
import { Empty, ErrorNotice, PageHeader, Spinner } from './ui'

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
  const [createOpen, setCreateOpen] = useState(false)
  const [document, setDocument] = useState<{ row: AssetTransfer; kind: 'request' | 'waybill' }>()
  const [error, setError] = useState<unknown>()
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true); setError(undefined)
    try {
      const suffix = status ? `&status=${status}` : ''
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
  }, [status])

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
    <div className="toolbar"><select value={status} onChange={event => setStatus(event.target.value)} aria-label="Статус передачи"><option value="">Все статусы</option><option value="pending">Ожидают подтверждения</option><option value="accepted">Приняты</option><option value="rejected">Отклонены</option></select></div>
    <section className="panel table-panel">{loading ? <Spinner /> : !data?.items.length ? <Empty title="Операций пока нет" text="МОЛ может оформить передачу ответственности или выдать оборудование сотруднику в пользование." /> : <div className="table-scroll"><table><thead><tr><th>Сценарий</th><th>Объект</th><th>Маршрут</th><th>{'Получатель / пользователь'}</th><th>Документы</th><th>Статус</th><th /></tr></thead><tbody>{data.items.map(row => <tr key={row.id}><td><span className={`badge ${row.transfer_type === 'responsibility' ? 'badge-muted' : 'badge-active'}`}>{typeText(row.transfer_type)}</span></td><td><strong>{name(refs.assets, row.asset_id)}</strong><small className="cell-note">{refs.assets.find(item => item.id === row.asset_id)?.barcode ?? row.asset_id}</small></td><td>{name(refs.departments, row.from_department_id)} → {name(refs.departments, row.to_department_id)}<small className="cell-note">{name(refs.locations, row.to_location_id)}</small></td><td>{name(refs.employees, row.to_employee_id)}<small className="cell-note">{row.transfer_type === 'usage' ? 'Без материальной ответственности' : 'Новый МОЛ'}</small></td><td><button className="text-button" onClick={() => setDocument({ row, kind: 'request' })}>Заявка {row.request_number}</button>{row.waybill_number ? <button className="text-button" onClick={() => setDocument({ row, kind: 'waybill' })}>Накладная {row.waybill_number}</button> : <small className="cell-note">Накладная после получения</small>}<small className="cell-note">{row.basis}</small>{row.decision_comment && <small className="cell-note">Итог: {row.decision_comment}</small>}</td><td><span className={`badge ${row.status === 'accepted' ? 'badge-active' : row.status === 'rejected' ? 'badge-danger' : 'badge-muted'}`}>{statusText(row.status)}</span></td><td>{canReceive && row.status === 'pending' && user?.employee_id === row.to_employee_id && <div className="result-actions"><button className="text-button" onClick={() => void decide(row, 'accept')}>Принять</button><button className="text-button danger-text" onClick={() => void decide(row, 'reject')}>Отказаться</button></div>}</td></tr>)}</tbody></table></div>}</section>
    {createOpen && <TransferCreate refs={refs} onClose={() => setCreateOpen(false)} onCreated={() => { setCreateOpen(false); void load() }} />}
    {document && <TransferDocument refs={refs} row={document.row} kind={document.kind} onClose={() => setDocument(undefined)} />}
  </>
}

function TransferDocument({ refs, row, kind, onClose }: { refs: Refs; row: AssetTransfer; kind: 'request' | 'waybill'; onClose: () => void }) {
  const asset = refs.assets.find(item => item.id === row.asset_id)
  const number = kind === 'request' ? row.request_number : row.waybill_number
  return <div className="modal-layer" role="dialog" aria-modal="true"><button className="modal-backdrop" onClick={onClose} aria-label="Закрыть" /><section className="modal wide-modal panel"><header><div><span className="eyebrow">Складской документ</span><h2>{kind === 'request' ? 'Заявка на выдачу имущества' : 'Накладная на передачу имущества'}</h2></div><button className="icon-button" onClick={onClose}>×</button></header><div className="document-sheet"><div><strong>Номер: {number}</strong><small className="cell-note">Статус операции: {statusText(row.status)}</small></div><dl className="asset-facts"><div><dt>Имущество</dt><dd>{asset?.name ?? row.asset_id}</dd></div><div><dt>Инвентарный номер</dt><dd>{asset?.inventory_number ?? '—'}</dd></div><div><dt>Штрихкод</dt><dd>{asset?.barcode ?? '—'}</dd></div><div><dt>МОЛ-отправитель</dt><dd>{name(refs.employees, row.from_employee_id)}</dd></div><div><dt>Получатель</dt><dd>{name(refs.employees, row.to_employee_id)}</dd></div><div><dt>Сценарий</dt><dd>{typeText(row.transfer_type)}</dd></div><div><dt>Место использования</dt><dd>{name(refs.locations, row.to_location_id)}</dd></div><div><dt>Основание и цель</dt><dd>{row.basis}</dd></div></dl>{row.comment && <p><strong>Указания МОЛ:</strong> {row.comment}</p>}{kind === 'waybill' && row.decision_comment && <p><strong>Подтверждение получателя:</strong> {row.decision_comment}</p>}<div className="signature-lines"><p>МОЛ склада __________________ / __________________</p><p>Получатель __________________ / __________________</p></div></div><footer><button className="button secondary" onClick={onClose}>Закрыть</button><a className="button primary" href={`/api/v1/asset-transfers/${row.id}/documents/${kind}.pdf`} download>Скачать PDF</a></footer></section></div>
}

function TransferCreate({ refs, onClose, onCreated }: { refs: Refs; onClose: () => void; onCreated: () => void }) {
  const [transferType, setTransferType] = useState<'responsibility' | 'usage'>('responsibility')
  const [assetId, setAssetId] = useState('')
  const [department, setDepartment] = useState('')
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError(undefined)
    const form = new FormData(event.currentTarget)
    try {
      await api(`/assets/${form.get('asset_id')}/transfers`, { method: 'POST', body: JSON.stringify({ transfer_type: form.get('transfer_type'), to_department_id: form.get('to_department_id'), to_location_id: form.get('to_location_id'), to_employee_id: form.get('to_employee_id'), basis: form.get('basis'), comment: form.get('comment') }) })
      onCreated()
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  const selectedAsset = refs.assets.find(item => item.id === assetId)
  const departments = transferType === 'usage' && selectedAsset ? refs.departments.filter(item => item.id === selectedAsset.department_id) : refs.departments
  const changeAsset = (value: string) => { setAssetId(value); if (transferType === 'usage') setDepartment(refs.assets.find(item => item.id === value)?.department_id ?? '') }
  const changeType = (value: 'responsibility' | 'usage') => { setTransferType(value); if (value === 'usage') setDepartment(selectedAsset?.department_id ?? '') }
  return <div className="modal-layer" role="dialog" aria-modal="true"><button className="modal-backdrop" onClick={onClose} aria-label="Закрыть" /><form className="modal wide-modal panel" onSubmit={submit}><header><div><span className="eyebrow">Складская заявка</span><h2>{transferType === 'responsibility' ? 'Передать ответственность МОЛ' : 'Выдать оборудование в пользование'}</h2></div><button type="button" className="icon-button" onClick={onClose}>×</button></header><ErrorNotice error={error} /><p className="form-help">{transferType === 'responsibility' ? 'Система зарегистрирует заявку. После подтверждения получатель станет новым МОЛ и появится накладная.' : 'Система зарегистрирует заявку. После подтверждения появится накладная, сотрудник станет пользователем оборудования, а действующий МОЛ сохранит ответственность.'}</p><div className="form-grid"><label>Сценарий<select name="transfer_type" value={transferType} onChange={event => changeType(event.target.value as 'responsibility' | 'usage')}><option value="responsibility">Передача ответственности МОЛ</option><option value="usage">Выдача в пользование без ответственности</option></select></label><label>Объект со склада<select name="asset_id" required value={assetId} onChange={event => changeAsset(event.target.value)}><option value="">Не выбран</option>{refs.assets.filter(item => item.is_active).map(item => <option key={item.id} value={item.id}>{item.name} · {item.barcode}</option>)}</select></label><label>Подразделение назначения<select name="to_department_id" required value={department} onChange={event => setDepartment(event.target.value)}><option value="">Не выбрано</option>{departments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label>Место использования<select name="to_location_id" required><option value="">Не выбрано</option>{refs.locations.filter(item => item.department_id === department).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label>{transferType === 'responsibility' ? 'Новый МОЛ' : 'Пользователь оборудования'}<select name="to_employee_id" required><option value="">Не выбран</option>{refs.employees.filter(item => item.department_id === department && item.user_id).map(item => <option key={item.id} value={item.id}>{item.full_name} · {item.position}</option>)}</select></label><label>Цель и основание заявки<input name="basis" required minLength={3} placeholder="Для каких работ и на основании чего" /></label></div><label>Указания МОЛ склада<textarea name="comment" rows={3} placeholder="Комплектность, состояние, особые условия выдачи" /></label><footer><button type="button" className="button secondary" onClick={onClose}>Отмена</button><button className="button primary" disabled={busy}>{busy ? 'Регистрируем…' : 'Зарегистрировать заявку'}</button></footer></form></div>
}

function name(items: ({ id: string; name?: string; full_name?: string })[], id?: string | null) { const item = items.find(value => value.id === id); return item?.name ?? item?.full_name ?? '—' }
function statusText(value: AssetTransfer['status']) { return ({ pending: 'Ожидает', accepted: 'Принято', rejected: 'Отклонено', cancelled: 'Отменено' })[value] }
function typeText(value: AssetTransfer['transfer_type']) { return value === 'responsibility' ? 'Смена МОЛ' : 'Выдача в пользование' }

