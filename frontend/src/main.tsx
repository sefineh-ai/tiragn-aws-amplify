import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'
// Self-hosted fonts (no third-party font requests). Each face is split by unicode-range, so the
// browser downloads only the subsets a page uses; Ethiopic loads only where Amharic text appears.
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/fraunces/standard.css'
import '@fontsource-variable/fraunces/standard-italic.css'
import '@fontsource-variable/plus-jakarta-sans'
import '@fontsource/noto-sans-ethiopic/400.css'
import '@fontsource/noto-sans-ethiopic/700.css'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
