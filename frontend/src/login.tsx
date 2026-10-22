import { FormEvent, useState } from 'react'
import { useAuth } from './auth'
import { api } from './api'
import { ErrorNotice } from './ui'

export function LoginPage() {
  const auth = useAuth()
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setError(undefined); setBusy(true)
    const data = new FormData(event.currentTarget)
    try { await auth.login(String(data.get('login')), String(data.get('password'))) }
    catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  return <main className="auth-layout">
    <section className="auth-intro"><div className="brand"><span className="brand-mark">К</span><span>Контур</span></div>
      <div><span className="eyebrow light">Единая информационная система</span><h1>Имущество под контролем.<br />Процессы — на виду.</h1><p>Справочники организации, роли и аудит уже объединены в первом рабочем контуре дипломного проекта.</p></div>
      <p className="auth-foot">Данные защищены серверной сессией и журналируются.</p>
    </section>
    <section className="auth-panel"><form className="auth-card" onSubmit={submit}>
      <div><span className="eyebrow">Добро пожаловать</span><h2>Вход в систему</h2><p>Используйте учётную запись, созданную администратором.</p></div>
      <ErrorNotice error={error} onClose={() => setError(undefined)} />
      <label>Логин<input name="login" autoComplete="username" required autoFocus /></label>
      <label>Пароль<input name="password" type="password" autoComplete="current-password" required /></label>
      <button className="button primary wide" disabled={busy}>{busy ? 'Входим…' : 'Войти'}</button>
      <small className="form-note">Самостоятельная регистрация отключена.</small>
    </form></section>
  </main>
}

export function PasswordChange() {
  const auth = useAuth(); const [error, setError] = useState<unknown>(); const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError(undefined)
    const data = new FormData(event.currentTarget)
    const next = String(data.get('password'))
    if (next !== data.get('confirmation')) { setError(new Error('Пароли не совпадают')); setBusy(false); return }
    try { await api('/auth/password', { method: 'POST', body: JSON.stringify({ current_password: data.get('current'), password: next }) }); await auth.logout() }
    catch (reason) { setError(reason) } finally { setBusy(false) }
  }
  return <main className="center-page"><form className="panel form-card" onSubmit={submit}><span className="eyebrow">Безопасность</span><h1>Смените временный пароль</h1><p>После смены все текущие сеансы будут завершены. Войдите повторно с новым паролем.</p><ErrorNotice error={error} />
    <label>Текущий пароль<input name="current" type="password" required /></label><label>Новый пароль<input name="password" type="password" minLength={12} required /><small>Не менее 12 символов</small></label><label>Повторите пароль<input name="confirmation" type="password" minLength={12} required /></label><button className="button primary" disabled={busy}>Сменить пароль</button></form></main>
}
