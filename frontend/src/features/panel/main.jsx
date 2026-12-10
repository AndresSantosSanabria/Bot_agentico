import { createRoot } from 'react-dom/client'
import AdminApp from './AdminApp.jsx'
import '../../shared/styles/admin.css'

// Sin StrictMode: el simulador dispara el saludo inicial de bienvenida
// (POST /chat con message vacío) y no debe ejecutarse dos veces.
createRoot(document.getElementById('root')).render(<AdminApp />)
