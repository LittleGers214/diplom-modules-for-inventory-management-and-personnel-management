import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { AuthProvider } from './auth'
import { ReactPreview } from './react-preview'
import './styles.css'

if ('serviceWorker' in navigator) window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => undefined))

const RootApp = window.location.pathname === '/react-preview' ? ReactPreview : App

createRoot(document.getElementById('root')!).render(<StrictMode><AuthProvider><RootApp /></AuthProvider></StrictMode>)
