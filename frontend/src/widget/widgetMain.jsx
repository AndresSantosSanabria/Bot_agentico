import { createRoot } from 'react-dom/client'
import ChatWidget from './ChatWidget.jsx'
import '../styles/widget.css'

// Punto de entrada de widget.html (se ejecuta dentro del iframe aislado).
// widget-loader.js inyecta el iframe con ?sistema=<plataforma>&origin=<portal>.
const params = new URLSearchParams(window.location.search)
// El widget es transversal: conserva el parámetro para compatibilidad con
// instalaciones existentes, pero inicia siempre en el menú global.
const sistema = 'general'

createRoot(document.getElementById('root')).render(<ChatWidget sistema={sistema} />)
