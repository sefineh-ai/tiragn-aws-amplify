import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { buildCsp } from './csp.ts'

// AMPLIFY_BACKEND_URL / AMPLIFY_BACKEND_PUBLISHABLE_KEY are set by `aws amplifygen3 local run`
// and by every deployment; both are safe in browser code (aws-amplify skill,
// backend-page-with-login.md step 4). TIRAGN_API_URL / TIRAGN_DICOMWEB_URL / TIRAGN_WS_URL
// point at the API Gateway endpoints from the CDK stack; empty means "same origin" (the dev
// server proxies /api and /dicomweb to the local FastAPI processes).
// No server.port here: `local run` picks the port and the local backend trusts it.
// The policy goes into the built page only; the dev server (Vite's inline client) runs without it.
const csp = (): Plugin => ({
  name: 'tiragn-csp',
  apply: 'build',
  transformIndexHtml: (html) =>
    html.replace('<meta charset="UTF-8" />', `<meta charset="UTF-8" />\n    <meta http-equiv="Content-Security-Policy" content="${buildCsp(process.env)}" />`),
})

export default defineConfig({
  plugins: [react(), csp()],
  define: {
    'import.meta.env.AMPLIFY_BACKEND_URL': JSON.stringify(process.env.AMPLIFY_BACKEND_URL ?? ''),
    'import.meta.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY': JSON.stringify(process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY ?? ''),
    'import.meta.env.TIRAGN_API_URL': JSON.stringify(process.env.TIRAGN_API_URL ?? ''),
    'import.meta.env.TIRAGN_DICOMWEB_URL': JSON.stringify(process.env.TIRAGN_DICOMWEB_URL ?? ''),
    'import.meta.env.TIRAGN_WS_URL': JSON.stringify(process.env.TIRAGN_WS_URL ?? ''),
  },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/dicomweb': 'http://localhost:8001',
    },
  },
  build: { target: 'es2022', sourcemap: false },
})
