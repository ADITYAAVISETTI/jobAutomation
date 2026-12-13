import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import { loadSites } from './api.js'
import './styles.css'

const root = createRoot(document.getElementById('root'))
const start = () => loadSites()
  .then(() => root.render(<App />))
  .catch(() => {
    root.render(<div className="banner critical" style={{ margin: 24 }}>Backend not reachable. Start it with run.bat — retrying…</div>)
    setTimeout(start, 3000)
  })
start()
