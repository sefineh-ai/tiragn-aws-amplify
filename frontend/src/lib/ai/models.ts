/** The AI models our radiologists and admins can use with their own provider keys. */
export type Provider = 'google' | 'anthropic' | 'openai' | 'bedrock'

export interface AiModel {
  id: string
  label: string
  provider: Provider
  /** False when the model reads text only. */
  images: boolean
}

export const PROVIDERS: Record<Provider, { name: string; keyLabel: string; keyHelp: string; keyUrl: string; limitTip: string }> = {
  google: {
    name: 'Google', keyLabel: 'Gemini API key', keyHelp: 'Create a key in Google AI Studio.', keyUrl: 'https://aistudio.google.com/apikey',
    limitTip: 'In Google Cloud, restrict the key to the Generative Language API and to this website, and set a budget alert. Gemini 4 models need billing turned on.',
  },
  anthropic: {
    name: 'Anthropic', keyLabel: 'Claude API key', keyHelp: 'Create a key in the Claude Console.', keyUrl: 'https://platform.claude.com/settings/keys',
    limitTip: 'Create the key in a workspace of its own and give that workspace a monthly spend limit.',
  },
  openai: {
    name: 'OpenAI', keyLabel: 'OpenAI API key', keyHelp: 'Create a key in the OpenAI dashboard.', keyUrl: 'https://platform.openai.com/api-keys',
    limitTip: 'Create a project key with access to the Responses API only, and set a monthly budget on the project.',
  },
  bedrock: {
    name: 'Amazon Bedrock', keyLabel: 'Amazon Bedrock API key', keyHelp: 'Create a Bedrock API key in the AWS console.', keyUrl: 'https://console.aws.amazon.com/bedrock/home#/api-keys',
    limitTip: 'Use a short-term Bedrock API key (it expires within 12 hours) rather than a long-term one.',
  },
}

export const MODELS: AiModel[] = [
  { id: 'gemini-4-neon', label: 'Gemini 4 Neon', provider: 'google', images: true },
  { id: 'gemini-4-carbon', label: 'Gemini 4 Carbon', provider: 'google', images: true },
  { id: 'claude-opus-5-5', label: 'Claude Opus 5.5', provider: 'anthropic', images: true },
  { id: 'claude-fable-5-2', label: 'Claude Fable 5.2', provider: 'anthropic', images: true },
  { id: 'gpt-6-astra', label: 'GPT-6 Astra', provider: 'openai', images: true },
  { id: 'gpt-6.2-sol', label: 'GPT-6.2 Sol', provider: 'openai', images: true },
  // Ergo is reached through a cross-Region inference profile; it reads text only.
  { id: 'global.amazon.ergo-1.0', label: 'Amazon Ergo 1.0', provider: 'bedrock', images: false },
]

export const DEFAULT_MODEL = 'gemini-4-neon'

export const BEDROCK_REGIONS = ['us-east-1', 'us-east-2', 'us-west-2', 'eu-central-1', 'eu-west-1', 'eu-north-1'] as const
