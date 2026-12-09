#!/usr/bin/env node
/**
 * One stack per Amplify environment (preview, production) for the parts Amplify Gen 3 does not run:
 * the FastAPI Lambda, background jobs, timers, the WebSocket API and the file bucket.
 * Reasons for each are in docs/architecture.md. Region: eu-north-1 (our SCP allows only it).
 *
 * The Amplify side comes in as context, read from the CLI (see infra/README.md):
 *   cdk deploy -c env=preview -c branchArn=... -c dbHost=... -c backendUrl=... -c frontendOrigin=... -c publishableKey=...
 */
import { App } from 'aws-cdk-lib'
import { TiragnStack } from '../lib/tiragn-stack.js'

const app = new App()
const need = (k: string): string => {
  const v = app.node.tryGetContext(k)
  if (!v) throw new Error(`Missing context: -c ${k}=...`)
  return String(v)
}
const envName = need('env')
if (!['preview', 'production'].includes(envName)) throw new Error('env must be preview or production')

new TiragnStack(app, `Tiragn-${envName}`, {
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: 'eu-north-1' },
  envName,
  branchArn: need('branchArn'),
  dbHost: need('dbHost'),
  backendUrl: need('backendUrl'),
  frontendOrigin: need('frontendOrigin'),
  publishableKey: need('publishableKey'),
  sesFrom: app.node.tryGetContext('sesFrom') ?? '',
  alarmEmail: app.node.tryGetContext('alarmEmail') || undefined,
  description: `Tiragn ${envName}: API, jobs, timers, WebSocket and file bucket beside the Amplify app`,
  tags: { project: 'tiragn', environment: envName },
})
