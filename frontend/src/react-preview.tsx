import App from './App'

export function ReactPreview() {
  return <div className="react-preview">
    <aside className="react-preview-banner" aria-label="Демонстрационный режим">
      <div>
        <strong>React-версия для просмотра</strong>
        <span>Отдельная демонстрационная точка входа. Интерфейс использует те же API и актуальные компоненты.</span>
      </div>
      <a href="/">Открыть основную версию</a>
    </aside>
    <App />
  </div>
}
