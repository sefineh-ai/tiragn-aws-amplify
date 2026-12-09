import { createClient } from '@aws-amplifygen3/backend-client-js'

// One client per page, created on first use (aws-amplify skill, backend-page-with-login.md
// step 5). It holds the sign-in session and renews the 15-minute JWT before it expires.
let client: ReturnType<typeof createClient<any>> | undefined
export function backend() {
  if (!client) {
    client = createClient(import.meta.env.AMPLIFY_BACKEND_URL, import.meta.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY)
  }
  return client
}

/** The current JWT, renewed by the SDK when needed; null when signed out. */
export async function accessToken(): Promise<string | null> {
  const { data } = await backend().auth.getSession()
  return data.session?.access_token ?? null
}
