import { useEffect, useState } from 'react'
import { api, clearSession, getStoredUser, getToken, saveSession } from './api.js'
import LoginForm from './components/LoginForm.jsx'
import NodesManager from './components/NodesManager.jsx'
import IntentsManager from './components/IntentsManager.jsx'
import LiveSimulator from './components/LiveSimulator.jsx'
import UsersManager from './components/UsersManager.jsx'
import AISettings from './components/AISettings.jsx'
import DocumentsManager from './components/DocumentsManager.jsx'

const VIEWS = [
  { id: 'documentos', label: 'Base documental RAG', icon: '📚', roles: ['admin'] },
  { id: 'flujos', label: 'Flujos y respuestas', icon: '🧩', roles: ['admin', 'editor', 'viewer'] },
  { id: 'intenciones', label: 'Intenciones y frases ancla', icon: '🎯', roles: ['admin', 'editor', 'viewer'] },
  { id: 'simulador', label: 'Simulador en vivo', icon: '🧪', roles: ['admin', 'editor', 'viewer'] },
  { id: 'usuarios', label: 'Usuarios y permisos', icon: '👥', roles: ['admin'] },
  { id: 'configuracion', label: 'Configuración', icon: '⚙️', roles: ['admin'] },
]

export default function AdminApp() {
  const [user, setUser] = useState(() => (getToken() ? getStoredUser() : null))
  const [view, setView] = useState('flujos')
  const [sistemas, setSistemas] = useState([])

  useEffect(() => {
    if (!user) return
    api('/admin/sistemas')
      .then((data) => setSistemas(data.sistemas || []))
      .catch(() => setSistemas([]))
  }, [user])

  const handleLogin = (token, loggedUser) => {
    saveSession(token, loggedUser)
    setUser(loggedUser)
  }

  const logout = () => {
    clearSession()
    setUser(null)
    setView('flujos')
  }

  if (!user) return <LoginForm onLogin={handleLogin} />

  const visibleViews = VIEWS.filter((v) => v.roles.includes(user.rol))
  const activeView = visibleViews.find((v) => v.id === view) || visibleViews[0]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          Mesa de Ayuda
          <small>Panel de control agéntico</small>
        </div>
        <nav>
          {visibleViews.map((v) => (
            <button
              key={v.id}
              type="button"
              className={`nav-item${activeView.id === v.id ? ' active' : ''}`}
              onClick={() => setView(v.id)}
            >
              <span>{v.icon}</span> {v.label}
            </button>
          ))}
        </nav>
        <div className="spacer" />
        <div className="user-chip">
          <strong>{user.nombre || user.username}</strong>
          <span className="rol">{user.rol}</span>
          <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 10, color: '#94a3b8' }} onClick={logout}>
            Cerrar sesión
          </button>
        </div>
      </aside>

      <main className="main-area">
        {activeView.id === 'flujos' && (
          <NodesManager user={user} sistemas={sistemas} />
        )}
        {activeView.id === 'intenciones' && <IntentsManager user={user} sistemas={sistemas} />}
        {activeView.id === 'simulador' && <LiveSimulator user={user} sistemas={sistemas} />}
        {activeView.id === 'usuarios' && <UsersManager />}
        {activeView.id === 'configuracion' && <AISettings />}
        {activeView.id === 'documentos' && <DocumentsManager />}
      </main>
    </div>
  )
}
