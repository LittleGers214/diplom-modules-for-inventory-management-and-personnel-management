import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { Qualifications, type QualificationState } from './qualifications'
import { ProfileMusic } from './profile-music'
import { useAuth } from './auth'
import type { Employee, ReadinessAssessment } from './types'
import { ErrorNotice, Spinner } from './ui'

const portraits: Record<string, string> = {
  portrait_01: '/portraits/portrait_01.png',
  portrait_02: '/portraits/portrait_02.png',
}
const labels: Record<string, string> = {
  ready: 'Готов', warning: 'Требует внимания', blocked: 'Не готов', planned: 'Запланировано',
  enrolled: 'Записан', attended: 'Обучение пройдено', absent: 'Не явился', cancelled: 'Запись отменена',
  passed: 'Успешно', failed: 'Неуспешно', valid: 'Действует', expired: 'Недействителен',
  revoked: 'Отозван', scheduled: 'Начнёт действовать позже',
}
type Training = { event_id: string; title: string; starts_at: string; ends_at: string; venue: string; enrollment_status: string | null; result_id: string | null; outcome: string | null; result_date: string | null; score: string | number | null; comment: string }
type Profile = { qualifications: QualificationState[]; employee: Employee; department_name: string; details_available: boolean; readiness: ReadinessAssessment[]; training: Training[]; recommendations: Training[]; admissions: { id: string; name: string; basis: string; valid_from: string; valid_until: string; status: string; source_result_id: string | null }[] }
const date = (value: string) => new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium' }).format(new Date(value))
const time = (value: string) => new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))

export function EmployeePortrait({ portraitKey, name, large = false }: { portraitKey?: string | null; name: string; large?: boolean }) {
  const src = portraitKey ? portraits[portraitKey] : undefined
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [src])
  return <span className={large ? 'employee-portrait portrait-large' : 'employee-portrait'}>{src && !failed
    ? <img src={src} alt={`Портрет: ${name}`} onError={() => setFailed(true)} />
    : <span aria-label={name}>{name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('').toUpperCase()}</span>}</span>
}

export function EmployeeProfileCard({ employeeId, onClose, onChanged }: { employeeId: string; onClose: () => void; onChanged?: () => void }) {
  const { user } = useAuth()
  const [data, setData] = useState<Profile>()
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => { setData(await api<Profile>(`/employees/${employeeId}/profile`)) }, [employeeId])
  useEffect(() => { void load().catch(setError) }, [load])
  useEffect(() => {
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [onClose])
  const enroll = async (eventId: string) => {
    if (busy) return
    setBusy(true); setError(undefined)
    try { await api(`/events/${eventId}/enrollments`, { method: 'POST', body: JSON.stringify({ employee_id: employeeId }) }); await load(); onChanged?.() }
    catch (reason) { setError(reason) }
    finally { setBusy(false) }
  }
  return <div className="modal-layer" role="dialog" aria-modal="true" aria-label="Анкета сотрудника">
    <button className="modal-backdrop" onClick={onClose} aria-label="Закрыть анкету" />
    <article className="modal panel employee-profile"><header><div><span className="eyebrow">Анкета сотрудника</span><h2>Паспорт квалификаций сотрудника</h2></div><button className="icon-button" onClick={onClose} aria-label="Закрыть карточку">×</button></header>
      <ErrorNotice error={error} />{!data && !error && <Spinner />}
      {data && <><section className="employee-profile-intro"><EmployeePortrait portraitKey={data.employee.portrait_key} name={data.employee.full_name} large /><div><h2>{data.employee.full_name}{data.employee.personnel_number === 'DEMO-ADMISSION-MARIA' && <ProfileMusic key={employeeId} />}</h2><p>{data.employee.position}</p><dl><dt>Подразделение</dt><dd>{data.department_name}</dd><dt>Табельный номер</dt><dd>{data.employee.personnel_number}</dd><dt>Состояние</dt><dd>{data.employee.is_active ? 'Действующий сотрудник' : 'Архивная запись'}</dd></dl></div></section>
        <p className="employee-route">Требования → обучение → результат → допуск → готовность</p>
        {!data.details_available ? <p>Сведения об обучении доступны пользователям с правом просмотра готовности.</p> : <>
          <Qualifications items={data.qualifications ?? []} departmentId={data.employee.department_id} canEnroll={!!user?.permissions.includes('events.manage') || (!!user?.permissions.includes('events.enroll') && user.employee_id === employeeId)} busy={busy} enroll={enroll} reload={load} />
          <section><h3>Готовность к работе</h3>{!data.readiness.length && <p>Профили работ пока не назначены.</p>}{data.readiness.map(item => <article className={`employee-profile-section readiness-${item.status}`} key={item.profile_id}><header><strong>{item.profile_name}</strong><span className="badge">{labels[item.status]} · {item.completion_percent}%</span></header><progress max="100" value={item.completion_percent} aria-label={`Готовность: ${item.profile_name}`} /><p>{item.explanation}</p>{item.requirements.map(req => <div className="employee-requirement" key={`${req.kind}-${req.reference_id}`}><strong>{req.name}</strong><span>{labels[req.status]}</span><p>{req.explanation}</p></div>)}</article>)}</section>
          <section><h3>Обучение для допуска</h3>{!data.recommendations.length && <p>Дополнительное обучение для допуска не предложено.</p>}{data.recommendations.map(event => {
            const enrolled = data.training.some(item => item.event_id === event.event_id && item.enrollment_status !== 'cancelled')
            return <article className="employee-profile-section" key={event.event_id}><strong>{event.title}</strong><p>{time(event.starts_at)} · {event.venue}</p>{enrolled ? <span className="badge">Уже записан</span> : user?.permissions.includes('events.manage') && <button className="button primary" disabled={busy} onClick={() => void enroll(event.event_id)}>{busy ? 'Записываем…' : 'Записать на обучение'}</button>}</article>
          })}</section>
          <section><h3>Обучение и результаты</h3>{!data.training.length && <p>Записей на обучение и результатов пока нет.</p>}{data.training.map(event => <article className="employee-profile-section" key={event.event_id}><header><strong>{event.title}</strong><span className="badge">{labels[event.outcome ?? event.enrollment_status ?? ''] ?? 'Ожидает результата'}</span></header><p>{time(event.starts_at)} · {event.venue}</p>{event.result_date && <p>Дата результата: {date(event.result_date)}{event.score !== null && ` · Оценка: ${event.score}`}</p>}{event.comment && <p>{event.comment}</p>}</article>)}</section>
          <section><h3>Допуски</h3>{!data.admissions.length && <p>Допуски ещё не выданы.</p>}{data.admissions.map(admission => <article className="employee-profile-section" key={admission.id}><header><strong>{admission.name}</strong><span className="badge">{labels[admission.status]}</span></header><p>{admission.basis}</p><p>С {time(admission.valid_from)} до {time(admission.valid_until)}</p>{admission.source_result_id && <small>Основание: результат обучения{data.training.find(event => event.result_id === admission.source_result_id)?.title ? ` «${data.training.find(event => event.result_id === admission.source_result_id)!.title}»` : ''}.</small>}</article>)}</section>
          <small>История обучения и допусков: последние 100 записей каждого вида. Время отображается в часовом поясе браузера.</small>
        </>}
      </>}
    </article>
  </div>
}
