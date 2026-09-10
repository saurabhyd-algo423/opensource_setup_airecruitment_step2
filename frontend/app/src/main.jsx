// main.jsx — Vite/React entry point. Mounts <App /> into #root; every other
// file in src/ is reached by import starting from here.
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './interview.css'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
