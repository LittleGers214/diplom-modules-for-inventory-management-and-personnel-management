import { useEffect, useState, type FormEvent } from 'react'
import { api } from './api'
import { useAuth } from './auth'
import { t } from './i18n'
import { ErrorNotice } from './ui'
import type { NamedRecord, Page } from './types'

export type QualificationState = {
  id: string; name: string; description: string; status: 'confirmed' | 'renewal_due' | 'expired' | 'missing'; explanation: string;
  renewal_days: number; warning_days: number; attained_at: string | null; renew_by: string | null;
  source_result_id: string | null; source_event_title: string | null; missing_prerequisites: string[];
  recommended_event_id: string | null; recommended_event_title: string | null; recommended_event_starts_at: string | null;
  enrolled: boolean; meets_deadline: boolean | null;
}
type Rule = { id: string; name: string; department_id: string; version: number }
const time = (value: string) => new Intl.DateTimeFormat('ru-RU', {dateStyle:'medium', timeStyle:'short'}).format(new Date(value))

export function Qualifications({ items, departmentId, canEnroll, busy, enroll, reload }: {
  items: QualificationState[]; departmentId: string; canEnroll: boolean; busy: boolean;
  enroll: (id: string) => Promise<void>; reload: () => Promise<void>;
}) {
  const { user } = useAuth()
  const [settings, setSettings] = useState(false)
  const confirmed = items.filter(item => ['confirmed', 'renewal_due'].includes(item.status)).length
  const due = items.filter(item => ['renewal_due', 'expired'].includes(item.status)).length
  return <section className="qualification-passport">
    <header><h3>{t('qualification.title')}</h3>{user?.permissions.includes('readiness.manage') && user.scope !== 'own' && <button type="button" className="button secondary" onClick={() => setSettings(value => !value)}>{t('qualification.settings')}</button>}</header>
    <p>{t('qualification.explanation')}</p>
    <div className="qualification-summary"><span>{t('qualification.confirmed')}: <strong>{confirmed}</strong></span><span>{t('qualification.renewal_due')}: <strong>{due}</strong></span><span>{t('qualification.development')}: <strong>{items.filter(item => item.status === 'missing').length}</strong></span></div>
    {!items.length && <p>{t('qualification.empty')}</p>}
    {[...items].sort((a, b) => ({expired:0,renewal_due:1,confirmed:2,missing:3}[a.status] - {expired:0,renewal_due:1,confirmed:2,missing:3}[b.status])).map(item => <article className={`employee-profile-section qualification-${item.status}`} key={item.id}>
      <header><strong>{item.name}</strong><span className="badge">{t(`qualification.${item.status}`)}</span></header>
      <p>{item.description}</p><p>{item.explanation}</p>
      <small>{t('qualification.period')}: {item.renewal_days} {t('qualification.days')} · {t('qualification.warning')}: {item.warning_days} {t('qualification.days')}</small>
      {item.source_event_title && <p>{t('qualification.source')}: {item.source_event_title}{item.attained_at && ` · ${time(item.attained_at)}`}</p>}
      {item.renew_by && <p><strong>{t('qualification.deadline')}: {time(item.renew_by)}</strong></p>}
      {!!item.missing_prerequisites.length && <p>{t('qualification.prerequisitesMissing')}: {item.missing_prerequisites.join(', ')}</p>}
      {item.recommended_event_id ? <div className="qualification-course"><strong>{item.recommended_event_title}</strong><p>{item.recommended_event_starts_at && time(item.recommended_event_starts_at)}</p>{item.meets_deadline === false && <p role="status">{t('qualification.late')}</p>}{item.enrolled ? <span className="badge">{t('qualification.enrolled')}</span> : canEnroll && <button type="button" className="button primary" disabled={busy} onClick={() => void enroll(item.recommended_event_id!)}>{t('qualification.enroll')}</button>}</div>
        : item.status !== 'confirmed' && !item.missing_prerequisites.length && <p>{t('qualification.noCourse')}</p>}
    </article>)}
    {settings && <QualificationSettings departmentId={departmentId} reload={reload} />}
  </section>
}

function QualificationSettings({ departmentId, reload }: { departmentId: string; reload: () => Promise<void> }) {
  const [rules, setRules] = useState<Rule[]>([])
  const [types, setTypes] = useState<NamedRecord[]>([])
  const [admissions, setAdmissions] = useState<NamedRecord[]>([])
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const load = async () => {
    const result: Rule[] = []
    let page = 1
    while (true) {
      const response = await api<Page<Rule>>(`/qualifications?page=${page}&page_size=100`)
      result.push(...response.items)
      if (result.length >= response.total || !response.items.length) break
      page++
    }
    setRules(result.filter(row => row.department_id === departmentId))
  }
  useEffect(() => { void Promise.all([load(), api<Page<NamedRecord>>('/event-types').then(data => setTypes(data.items.filter(x => x.is_active))), api<Page<NamedRecord>>('/admission-types?page_size=100&is_active=true').then(data => setAdmissions(data.items))]).catch(setError) }, [departmentId])
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (busy) return
    const element = event.currentTarget
    const form = new FormData(element)
    setBusy(true); setError(undefined)
    try {
      await api('/qualifications', {method:'POST', body:JSON.stringify({name:form.get('name'), description:form.get('description'), department_id:departmentId, event_type_id:form.get('event_type_id'), admission_type_id:form.get('admission_type_id'), renewal_days:Number(form.get('renewal_days')), warning_days:Number(form.get('warning_days')), prerequisite_ids:form.getAll('prerequisite_ids')})})
      element.reset(); await load(); await reload()
    } catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  const archive = async (rule: Rule) => {
    if (busy) return
    setBusy(true); setError(undefined)
    try { await api(`/qualifications/${rule.id}`, {method:'PATCH', body:JSON.stringify({version:rule.version,is_active:false})}); await load(); await reload() }
    catch(reason) {setError(reason)} finally {setBusy(false)}
  }
  return <div className="employee-profile-section"><h3>{t('qualification.settings')}</h3><p>{t('qualification.ruleHint')}</p><ErrorNotice error={error}/>
    {rules.map(rule => <div className="qualification-rule" key={rule.id}><span>{rule.name}</span><button type="button" className="text-button" disabled={busy} onClick={() => void archive(rule)}>{t('qualification.archive')}</button></div>)}
    <form onSubmit={submit}><label>{t('qualification.name')}<input name="name" maxLength={200} required /></label><label>{t('qualification.description')}<textarea name="description" maxLength={2000}/></label>
      <div className="form-grid"><label>{t('qualification.eventType')}<select name="event_type_id" required defaultValue=""><option value="">{t('qualification.choose')}</option>{types.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label><label>{t('qualification.admissionType')}<select name="admission_type_id" required defaultValue=""><option value="">{t('qualification.choose')}</option>{admissions.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label><label>{t('qualification.period')}<input type="number" name="renewal_days" defaultValue={365} min={1} max={3650} required/></label><label>{t('qualification.warning')}<input type="number" name="warning_days" defaultValue={30} min={1} max={3650} required/></label></div>
      <fieldset><legend>{t('qualification.prerequisites')}</legend>{rules.map(rule => <label className="check" key={rule.id}><input type="checkbox" name="prerequisite_ids" value={rule.id}/>{rule.name}</label>)}</fieldset>
      <button type="submit" className="button primary" disabled={busy}>{t('qualification.create')}</button>
    </form>
  </div>
}
