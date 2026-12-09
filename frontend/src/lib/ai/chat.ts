/**
 * Streams a reply from the chosen provider, straight from this browser with the radiologist's
 * own key. Each provider's official SDK is loaded only when it is first used.
 */
import type Anthropic from '@anthropic-ai/sdk'
import type { AiModel } from './models'

export interface ChatImage { mediaType: 'image/jpeg' | 'image/png' | 'image/webp' | 'image/gif'; data: string; name: string }
export interface ChatTurn { role: 'user' | 'assistant'; text: string; images: ChatImage[] }

export interface StreamArgs {
  model: AiModel
  apiKey: string
  /** Bedrock only. */
  region?: string
  turns: ChatTurn[]
  signal: AbortSignal
  onText: (text: string) => void
}

export const SYSTEM_PROMPT = `You assist radiologists working on Tiragn, a teleradiology service for Ethiopia.
Help them draft and edit structured reports (Clinical history, Technique, Comparison, Findings, Impression), summarize clinical histories and prior reports, compare findings, and look up guidelines such as the Fleischner Society recommendations.
The radiologist reads the images, makes the diagnosis and signs the report; present your output as a draft for them to check, and say when you are unsure.
Be concise and use plain clinical language. Write plain text without Markdown symbols (no asterisks or pound signs); use section names in capitals and simple hyphen lists, so drafts paste cleanly into a report. Never repeat a patient's name, ID number or other identifier, even if one appears in the text or an image.`

export class ProviderError extends Error {}

export async function streamReply(args: StreamArgs): Promise<void> {
  switch (args.model.provider) {
    case 'anthropic': return streamAnthropic(args)
    case 'openai': return streamOpenAI(args)
    case 'google': return streamGoogle(args)
    case 'bedrock': return streamBedrock(args)
  }
}

async function streamAnthropic({ model, apiKey, turns, signal, onText }: StreamArgs) {
  const { default: AnthropicClient } = await import('@anthropic-ai/sdk')
  const client = new AnthropicClient({ apiKey, dangerouslyAllowBrowser: true })
  const messages: Anthropic.Beta.BetaMessageParam[] = turns.map((t) => ({
    role: t.role,
    content: [
      ...t.images.map((img): Anthropic.Beta.BetaImageBlockParam => ({
        type: 'image', source: { type: 'base64', media_type: img.mediaType, data: img.data },
      })),
      { type: 'text' as const, text: t.text || ' ' },
    ],
  }))
  // Server-side fallbacks: if the model declines, the API continues on a fallback model in the same call.
  const stream = client.beta.messages.stream(
    {
      model: model.id,
      max_tokens: 64000,
      system: SYSTEM_PROMPT,
      messages,
      betas: ['server-side-fallback-2026-07-01'],
      fallbacks: 'default',
    },
    { signal },
  )
  for await (const event of stream) {
    if (event.type === 'content_block_delta' && event.delta.type === 'text_delta') onText(event.delta.text)
  }
  const final = await stream.finalMessage()
  if (final.stop_reason === 'refusal') throw new ProviderError('The model declined this request.')
}

async function streamOpenAI({ model, apiKey, turns, signal, onText }: StreamArgs) {
  const { default: OpenAI } = await import('openai')
  const client = new OpenAI({ apiKey, dangerouslyAllowBrowser: true })
  const stream = client.responses.stream(
    {
      model: model.id,
      instructions: SYSTEM_PROMPT,
      input: turns.map((t) =>
        t.role === 'assistant'
          ? { role: 'assistant' as const, content: t.text }
          : {
              role: 'user' as const,
              content: [
                ...t.images.map((img) => ({ type: 'input_image' as const, image_url: `data:${img.mediaType};base64,${img.data}`, detail: 'auto' as const })),
                { type: 'input_text' as const, text: t.text || ' ' },
              ],
            },
      ),
    },
    { signal },
  )
  for await (const event of stream) {
    if (event.type === 'response.output_text.delta') onText(event.delta)
  }
}

async function streamGoogle({ model, apiKey, turns, signal, onText }: StreamArgs) {
  const { GoogleGenAI } = await import('@google/genai')
  const ai = new GoogleGenAI({ apiKey })
  const stream = await ai.models.generateContentStream({
    model: model.id,
    contents: turns.map((t) => ({
      role: t.role === 'assistant' ? 'model' : 'user',
      parts: [...t.images.map((img) => ({ inlineData: { mimeType: img.mediaType, data: img.data } })), { text: t.text || ' ' }],
    })),
    config: { systemInstruction: SYSTEM_PROMPT, abortSignal: signal },
  })
  for await (const chunk of stream) {
    const text = chunk.text
    if (text) onText(text)
  }
}

async function streamBedrock({ model, apiKey, region, turns, signal, onText }: StreamArgs) {
  const { BedrockRuntimeClient, ConverseStreamCommand } = await import('@aws-sdk/client-bedrock-runtime')
  // A Bedrock API key is a bearer token; no AWS credentials or signing in the browser.
  const client = new BedrockRuntimeClient({
    region: region || 'us-east-1',
    token: { token: apiKey },
    authSchemePreference: ['httpBearerAuth'],
  })
  const response = await client.send(
    new ConverseStreamCommand({
      modelId: model.id,
      system: [{ text: SYSTEM_PROMPT }],
      messages: turns.map((t) => ({ role: t.role, content: [{ text: t.text || ' ' }] })),
    }),
    { abortSignal: signal },
  )
  for await (const event of response.stream ?? []) {
    const text = event.contentBlockDelta?.delta?.text
    if (text) onText(text)
  }
}

/** A short, plain message for a failed request; never echoes the key. */
export function describeError(err: unknown): string {
  if (err instanceof ProviderError) return err.message
  if (err instanceof DOMException && err.name === 'AbortError') return 'Stopped.'
  const e = err as { status?: number; name?: string; message?: string; $metadata?: { httpStatusCode?: number } }
  const status = e?.status ?? e?.$metadata?.httpStatusCode
  if (e?.name === 'AbortError' || e?.name === 'APIUserAbortError') return 'Stopped.'
  if (status === 401 || status === 403 || /API key not valid|API_KEY_INVALID|invalid.{0,10}api.?key/i.test(e?.message ?? '')) return 'The provider did not accept this key, or it has no access to this model. Check the key and the model.'
  if (status === 404) return 'This model is not available with this key or in this region.'
  if (status === 429 && /FreeTier|free_tier|free tier/i.test(e?.message ?? '')) return 'This model is not included in your provider\'s free tier. Turn on billing for your key, or choose another model.'
  if (status === 429) return 'The provider is limiting requests or the account is out of credit. Try again shortly.'
  if (status === 400) return `The provider refused the request: ${shorten(e?.message)}`
  if (e?.message && /Failed to fetch|NetworkError|network/i.test(e.message)) return 'Could not reach the provider. Check your connection.'
  return `The request failed${status ? ` (${status})` : ''}: ${shorten(e?.message)}`
}

const shorten = (m?: string) => (m ?? 'unknown error').replace(/(sk|AIza|ABSK)[-_A-Za-z0-9]{8,}/g, '[key]').slice(0, 240)
