/**
 * Tiragn resources outside the Amplify app (docs/architecture.md "Outside Amplify, with reasons").
 *
 *  - S3 file bucket (private, SSE-KMS with the AWS-managed key, versioned): connected to the Amplify
 *    app with `aws amplifygen3 integration connect s3`.
 *  - FastAPI on Lambda behind an API Gateway HTTP API.
 *  - SQS queues (each with a dead-letter queue) and their worker Lambdas: ingest, pdf, notify.
 *  - EventBridge Scheduler: a group for one-time escalation / claim-expiry schedules, a daily
 *    license check and a 5-minute safety sweep, all invoking the timer Lambda.
 *  - API Gateway WebSocket API for live updates.
 *  - Orthanc on EC2 for DICOM studies (lib/orthanc.ts) and the DICOMweb proxy Lambda in front of it.
 *  - Operations: a version and a `live` alias for every function (instant rollback), HTTP API access
 *    logs, CloudWatch alarms, a CloudWatch dashboard and saved Logs Insights queries.
 *
 * Every Lambda reaches the Amplify managed Postgres through the branch's relay with a token minted
 * from its own role (amplifygen3:Connect + signin:CreateOAuth2Token). Nothing here has a password.
 */
import * as path from 'node:path'
import { fileURLToPath } from 'node:url'
import { CfnOutput, Duration, RemovalPolicy, Stack, type StackProps } from 'aws-cdk-lib'
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2'
import { Platform } from 'aws-cdk-lib/aws-ecr-assets'
import * as integrations from 'aws-cdk-lib/aws-apigatewayv2-integrations'
import * as iam from 'aws-cdk-lib/aws-iam'
import * as kms from 'aws-cdk-lib/aws-kms'
import * as lambda from 'aws-cdk-lib/aws-lambda'
import { SqsEventSource } from 'aws-cdk-lib/aws-lambda-event-sources'
import * as logs from 'aws-cdk-lib/aws-logs'
import * as s3 from 'aws-cdk-lib/aws-s3'
import * as cw from 'aws-cdk-lib/aws-cloudwatch'
import * as cwActions from 'aws-cdk-lib/aws-cloudwatch-actions'
import * as scheduler from 'aws-cdk-lib/aws-scheduler'
import * as sns from 'aws-cdk-lib/aws-sns'
import * as subs from 'aws-cdk-lib/aws-sns-subscriptions'
import * as sqs from 'aws-cdk-lib/aws-sqs'
import type { Construct } from 'constructs'
import { Orthanc } from './orthanc.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const BUNDLE = path.join(here, '..', 'build', 'lambda') // scripts/build-lambda.sh
const PDF_IMAGE = path.join(here, '..', 'build', 'pdf-image') // scripts/build-lambda.sh

export interface TiragnProps extends StackProps {
  envName: string
  branchArn: string // the Amplify backend branch whose database the Lambdas use
  dbHost: string // its Postgres relay host
  backendUrl: string // Amplify sign-in (JWKS) URL
  frontendOrigin: string // the environment's site URL, for CORS
  publishableKey: string // public by design (shipped to browsers); used for re-authentication at signing
  sesFrom: string // verified SES sender; empty = email off (notifications stay in-app)
  alarmEmail?: string // optional address subscribed to the alarm topic
}

export class TiragnStack extends Stack {
  constructor(scope: Construct, id: string, p: TiragnProps) {
    super(scope, id, p)
    // ec2.Instance with requireImdsv2 makes a launch template named "<id>LaunchTemplate", the same in
    // every stack, so a second stack collides with preview's. This flag makes the name unique per stack.
    // Preview keeps the old name: changing it would replace its Orthanc server.
    if (p.envName !== 'preview') this.node.setContext('@aws-cdk/aws-ec2:uniqueImdsv2TemplateName', true)
    const prod = p.envName === 'production'

    // ------------------------------------------------------------------ files (FR-SUB-04, FR-SEC-07)
    const bucket = new s3.Bucket(this, 'Files', {
      encryption: s3.BucketEncryption.KMS_MANAGED,
      bucketKeyEnabled: true,
      versioned: true,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      removalPolicy: RemovalPolicy.RETAIN,
      cors: [{
        // The browser PUTs upload parts and GETs files with presigned URLs (≤ 15 minutes).
        allowedOrigins: [p.frontendOrigin, 'https://*--tiragn.amplify.app'],
        allowedMethods: [s3.HttpMethods.PUT, s3.HttpMethods.GET],
        allowedHeaders: ['*'],
        exposedHeaders: ['ETag'],
        maxAge: 3000,
      }],
      lifecycleRules: [
        { abortIncompleteMultipartUploadAfter: Duration.days(7) },
        { noncurrentVersionExpiration: Duration.days(30) },
        // FR-DCM-05: raw DICOM uploads go 7 days after upload, once the ingest worker has tagged
        // them as stored in the image store. Untagged (failed or pending) uploads stay.
        { prefix: 'uploads/', tagFilters: { ingested: 'true' }, expiration: Duration.days(7) },
      ],
    })

    // ------------------------------------------------------------------ queues
    const queue = (name: string, timeout: Duration) => {
      const dlq = new sqs.Queue(this, `${name}Dlq`, {
        retentionPeriod: Duration.days(14), encryption: sqs.QueueEncryption.SQS_MANAGED, enforceSSL: true,
      })
      return new sqs.Queue(this, `${name}Queue`, {
        visibilityTimeout: Duration.seconds(timeout.toSeconds() * 6),
        encryption: sqs.QueueEncryption.SQS_MANAGED,
        enforceSSL: true,
        deadLetterQueue: { queue: dlq, maxReceiveCount: 3 },
      })
    }
    const ingestTimeout = Duration.minutes(5)
    const pdfTimeout = Duration.minutes(2)
    const notifyTimeout = Duration.seconds(30)
    const ingestQ = queue('Ingest', ingestTimeout)
    const pdfQ = queue('Pdf', pdfTimeout)
    const notifyQ = queue('Notify', notifyTimeout)

    // ------------------------------------------------------------------ WebSocket (SRS 6.9)
    const wsApi = new apigw.WebSocketApi(this, 'Ws', { apiName: `tiragn-${p.envName}-ws` })
    const wsStage = new apigw.WebSocketStage(this, 'WsStage', { webSocketApi: wsApi, stageName: 'live', autoDeploy: true })
    const wsManageUrl = `https://${wsApi.apiId}.execute-api.${this.region}.amazonaws.com/${wsStage.stageName}`

    // ------------------------------------------------------------------ timers (EventBridge Scheduler)
    const scheduleGroup = new scheduler.CfnScheduleGroup(this, 'Schedules', { name: `tiragn-${p.envName}` })
    const schedulerRole = new iam.Role(this, 'SchedulerRole', {
      assumedBy: new iam.ServicePrincipal('scheduler.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
      }),
    })

    // ------------------------------------------------------------------ images (Orthanc on EC2)
    const orthanc = new Orthanc(this, 'Orthanc', { envName: p.envName })

    // ------------------------------------------------------------------ Lambdas
    const code = lambda.Code.fromAsset(BUNDLE)
    const timerFnName = `tiragn-${p.envName}-timers`
    // Report signatures (FR-SEC-12): an asymmetric key whose private half never leaves KMS. Each
    // signed report's SHA-256 is signed with it; the public key is published for anyone to check.
    // About $1 a month (docs/costs.md). Kept on stack deletion, so old reports stay verifiable.
    const reportKey = new kms.Key(this, 'ReportSigningKey', {
      keySpec: kms.KeySpec.ECC_NIST_P256,
      keyUsage: kms.KeyUsage.SIGN_VERIFY,
      alias: `alias/tiragn-${p.envName}-report-signing`,
      description: `Tiragn ${p.envName}: signs the SHA-256 fingerprint of every signed report`,
      removalPolicy: RemovalPolicy.RETAIN,
    })

    const common: Record<string, string> = {
      TIRAGN_ENVIRONMENT: p.envName,
      TIRAGN_AWS_REGION: this.region,
      TIRAGN_DB_HOST: p.dbHost,
      TIRAGN_DB_AUTH: 'iam',
      TIRAGN_DB_SSLMODE: 'verify-full',
      TIRAGN_DB_TOKEN_REGION: this.region,
      TIRAGN_AUTH_BASE_URL: p.backendUrl,
      TIRAGN_AUTH_PUBLISHABLE_KEY: p.publishableKey,
      TIRAGN_AUTH_TRUSTED_ORIGIN: p.frontendOrigin,
      TIRAGN_FRONTEND_URL: p.frontendOrigin,
      TIRAGN_S3_BUCKET: bucket.bucketName,
      TIRAGN_INGEST_QUEUE_URL: ingestQ.queueUrl,
      TIRAGN_PDF_QUEUE_URL: pdfQ.queueUrl,
      TIRAGN_NOTIFY_QUEUE_URL: notifyQ.queueUrl,
      TIRAGN_SCHEDULER_BACKEND: 'eventbridge',
      TIRAGN_SCHEDULER_GROUP: scheduleGroup.name!,
      TIRAGN_SCHEDULER_TARGET_ARN: `arn:aws:lambda:${this.region}:${this.account}:function:${timerFnName}:live`,
      TIRAGN_SCHEDULER_ROLE_ARN: schedulerRole.roleArn,
      TIRAGN_DICOMWEB_BACKEND: 'orthanc',
      TIRAGN_ORTHANC_URL: orthanc.url,
      TIRAGN_ORTHANC_PASSWORD_PARAMETER: orthanc.passwordParameter,
      TIRAGN_NOTIFY_BACKEND: p.sesFrom ? 'aws' : 'log',
      TIRAGN_SES_FROM_ADDRESS: p.sesFrom,
      TIRAGN_WEBSOCKET_ENDPOINT_URL: wsManageUrl,
      // Sign-in admin routes (SigV4, amplifygen3:Connect): ban on suspend, two-factor check.
      TIRAGN_SIGNIN_ADMIN_ENABLED: 'true',
      TIRAGN_REPORT_SIGNING_KEY_ID: reportKey.keyArn,
    }
    const dbAccess = [
      new iam.PolicyStatement({ actions: ['amplifygen3:Connect'], resources: [p.branchArn] }),
      new iam.PolicyStatement({
        actions: ['signin:CreateOAuth2Token'],
        resources: [`arn:aws:signin:${this.region}:${this.account}:service-principal/amplifygen3.amazonaws.com`],
      }),
    ]
    const fn = (id: string, handler: string, opts: { timeout: Duration; memory: number; name?: string }) => {
      const f = new lambda.Function(this, id, {
        functionName: opts.name,
        runtime: lambda.Runtime.PYTHON_3_12,
        architecture: lambda.Architecture.ARM_64,
        code,
        handler,
        timeout: opts.timeout,
        memorySize: opts.memory,
        environment: common,
        tracing: lambda.Tracing.ACTIVE,
        logGroup: new logs.LogGroup(this, `${id}Logs`, {
          retention: prod ? logs.RetentionDays.THREE_MONTHS : logs.RetentionDays.TWO_WEEKS,
          removalPolicy: RemovalPolicy.DESTROY,
        }),
      })
      dbAccess.forEach((s) => f.addToRolePolicy(s))
      return f
    }

    const api = fn('Api', 'app.main.handler', { timeout: Duration.seconds(29), memory: 1024 })
    const ingest = fn('Ingest', 'jobs.ingest.handler', { timeout: ingestTimeout, memory: 1024 })
    const notifyFn = fn('Notify', 'jobs.notify.handler', { timeout: notifyTimeout, memory: 512 })
    const timers = fn('Timers', 'jobs.timers.handler', { timeout: Duration.minutes(1), memory: 512, name: timerFnName })
    const ws = fn('WsHandler', 'jobs.ws.handler', { timeout: Duration.seconds(10), memory: 512 })

    // DICOMweb proxy (SRS 6.5): uvicorn behind the AWS Lambda Web Adapter so responses stream
    // (Python Lambdas cannot stream natively). Served by a function URL; the app checks the JWT.
    const proxy = fn('DicomwebProxy', 'run.sh', { timeout: Duration.seconds(60), memory: 1024 })
    proxy.addLayers(lambda.LayerVersion.fromLayerVersionArn(this, 'WebAdapter',
      `arn:aws:lambda:${this.region}:753240598075:layer:LambdaAdapterLayerArm64:30`))
    proxy.addEnvironment('AWS_LAMBDA_EXEC_WRAPPER', '/opt/bootstrap')
    proxy.addEnvironment('AWS_LWA_INVOKE_MODE', 'response_stream')
    proxy.addEnvironment('AWS_LWA_READINESS_CHECK_PATH', '/health')
    proxy.addEnvironment('PORT', '8080')
    const proxyUrl = proxy.addFunctionUrl({
      authType: lambda.FunctionUrlAuthType.NONE,
      invokeMode: lambda.InvokeMode.RESPONSE_STREAM,
    })

    // PDF reports need WeasyPrint's native libraries, so this one is a container image.
    const pdf = new lambda.DockerImageFunction(this, 'Pdf', {
      code: lambda.DockerImageCode.fromImageAsset(PDF_IMAGE, { platform: Platform.LINUX_AMD64 }),
      architecture: lambda.Architecture.X86_64,
      timeout: pdfTimeout,
      memorySize: 1024,
      environment: common,
      tracing: lambda.Tracing.ACTIVE,
      logGroup: new logs.LogGroup(this, 'PdfLogs', { retention: logs.RetentionDays.TWO_WEEKS, removalPolicy: RemovalPolicy.DESTROY }),
    })
    dbAccess.forEach((s) => pdf.addToRolePolicy(s))

    const all = [api, ingest, notifyFn, timers, ws, pdf, proxy]
    for (const f of all) {
      bucket.grantReadWrite(f)
      bucket.grantDelete(f)
      f.addToRolePolicy(new iam.PolicyStatement({
        actions: ['execute-api:ManageConnections'],
        resources: [`arn:aws:execute-api:${this.region}:${this.account}:${wsApi.apiId}/${wsStage.stageName}/POST/@connections/*`],
      }))
      for (const q of [ingestQ, pdfQ, notifyQ]) q.grantSendMessages(f)
      // One-time escalation and claim-expiry schedules (FR-SHF-04, FR-CLM-03).
      f.addToRolePolicy(new iam.PolicyStatement({
        actions: ['scheduler:CreateSchedule', 'scheduler:DeleteSchedule', 'scheduler:GetSchedule'],
        resources: [`arn:aws:scheduler:${this.region}:${this.account}:schedule/${scheduleGroup.name}/*`],
      }))
      f.addToRolePolicy(new iam.PolicyStatement({ actions: ['iam:PassRole'], resources: [schedulerRole.roleArn] }))
      f.addToRolePolicy(new iam.PolicyStatement({ actions: ['ssm:GetParameter'], resources: [orthanc.passwordParameterArn] }))
    }
    // ------------------------------------------------------------------ versions and aliases
    // Every deploy publishes a new version of each function that changed, and every trigger (the HTTP
    // and WebSocket APIs, the queues, the schedules and the image proxy's URL) calls the `live` alias.
    // Rolling a function back is one command, with no deploy (docs/architecture.md "Rollback"):
    //   aws lambda update-alias --function-name <name> --name live --function-version <previous>
    const live = (f: lambda.Function) =>
      new lambda.Alias(this, `${f.node.id}Live`, { aliasName: 'live', version: f.currentVersion })
    const [apiLive, ingestLive, notifyLive, timersLive, wsLive, pdfLive, proxyLive] = all.map(live)
    // The image proxy's URL on the alias. The older URL on the unversioned function stays until the
    // site has moved to this one (TIRAGN_DICOMWEB_URL), so no viewer loses its images meanwhile.
    const proxyLiveUrl = proxyLive.addFunctionUrl({
      authType: lambda.FunctionUrlAuthType.NONE,
      invokeMode: lambda.InvokeMode.RESPONSE_STREAM,
    })

    // Email and SMS (FR-NTF): sent by the notify worker only.
    notifyFn.addToRolePolicy(new iam.PolicyStatement({
      actions: ['ses:SendEmail', 'sms-voice:SendTextMessage'], resources: ['*'],
    }))
    timers.grantInvoke(schedulerRole) // the function and every alias: schedules made before the alias still work
    // Signing happens in the API (reports, addenda) and the Ingest function (tour seeding and the
    // sign_reports operator command); every function that shows a report may read the public key.
    for (const f of [api, ingest]) {
      f.addToRolePolicy(new iam.PolicyStatement({ actions: ['kms:Sign'], resources: [reportKey.keyArn] }))
    }
    for (const f of all) {
      f.addToRolePolicy(new iam.PolicyStatement({ actions: ['kms:GetPublicKey'], resources: [reportKey.keyArn] }))
    }
    // FR-WEB-11: Amharic <-> English. The API translates when a case, message or signed report is
    // shown; the ingest function runs the operator commands and the tour seeding, which translate the
    // tour's Amharic referral; the PDF function prints the report in Amharic beside the English for a
    // reader who uses Tiragn in Amharic. TranslateText has no resource-level permissions, so the grant is
    // limited to this stack's region instead.
    for (const f of [api, ingest, pdf]) {
      f.addToRolePolicy(new iam.PolicyStatement({
        actions: ['translate:TranslateText'],
        resources: ['*'],
        conditions: { StringEquals: { 'aws:RequestedRegion': this.region } },
      }))
    }

    ingestLive.addEventSource(new SqsEventSource(ingestQ, { batchSize: 1, reportBatchItemFailures: true }))
    pdfLive.addEventSource(new SqsEventSource(pdfQ, { batchSize: 1, reportBatchItemFailures: true }))
    notifyLive.addEventSource(new SqsEventSource(notifyQ, { batchSize: 5, reportBatchItemFailures: true }))

    // ------------------------------------------------------------------ HTTP API (FastAPI)
    const http = new apigw.HttpApi(this, 'Http', {
      apiName: `tiragn-${p.envName}-api`,
      // CORS is answered by FastAPI (it knows the Amplify origins), so no gateway CORS here.
      defaultIntegration: new integrations.HttpLambdaIntegration('ApiIntegration', apiLive),
    })
    const httpStage = http.defaultStage!.node.defaultChild as apigw.CfnStage
    httpStage.defaultRouteSettings = { throttlingBurstLimit: 100, throttlingRateLimit: 50 }
    // One JSON line per request: route, status and latency. Paths carry case IDs, never patient data.
    const accessLogs = new logs.LogGroup(this, 'ApiAccessLogs', {
      retention: prod ? logs.RetentionDays.THREE_MONTHS : logs.RetentionDays.TWO_WEEKS,
      removalPolicy: RemovalPolicy.DESTROY,
    })
    httpStage.accessLogSettings = {
      destinationArn: accessLogs.logGroupArn,
      format: JSON.stringify({
        requestId: '$context.requestId', time: '$context.requestTime', ip: '$context.identity.sourceIp',
        method: '$context.httpMethod', route: '$context.routeKey', path: '$context.path', status: '$context.status',
        latencyMs: '$context.responseLatency', integrationMs: '$context.integrationLatency',
        bytes: '$context.responseLength', error: '$context.integrationErrorMessage',
      }),
    }

    // WebSocket routes
    const wsInt = (n: string) => new integrations.WebSocketLambdaIntegration(n, wsLive)
    wsApi.addRoute('$connect', { integration: wsInt('WsConnect') })
    wsApi.addRoute('$disconnect', { integration: wsInt('WsDisconnect') })
    wsApi.addRoute('$default', { integration: wsInt('WsDefault') })

    // ------------------------------------------------------------------ recurring timers
    const recurring = (id: string, expr: string, input: object) =>
      new scheduler.CfnSchedule(this, id, {
        groupName: scheduleGroup.ref, // ref = the name; also orders creation after the group
        scheduleExpression: expr,
        scheduleExpressionTimezone: 'UTC',
        flexibleTimeWindow: { mode: 'OFF' },
        target: { arn: timersLive.functionArn, roleArn: schedulerRole.roleArn, input: JSON.stringify(input) },
      })
    recurring('LicenseCheck', 'cron(0 3 * * ? *)', { timer: 'license_check' }) // FR-VER-04, daily 06:00 EAT
    recurring('CoverageCheck', 'cron(0 15 * * ? *)', { timer: 'coverage_check' }) // FR-SHF-06, daily 18:00 EAT
    recurring('Sweep', 'rate(5 minutes)', { timer: 'sweep' }) // safety net if a one-time schedule was missed

    // ------------------------------------------------------------------ alarms (NFR-14)
    // Nine alarms per environment (the account's first ten are free, then $0.10 each a month).
    // They notify an SNS topic; scripts/cdk.sh subscribes TIRAGN_ALARM_EMAIL from the
    // environment's root env file (SNS emails a confirmation link first).
    const topic = new sns.Topic(this, 'Alarms', { displayName: `Tiragn ${p.envName} alarms` })
    if (p.alarmEmail) topic.addSubscription(new subs.EmailSubscription(p.alarmEmail))
    const alarms: cw.Alarm[] = []
    const alarm = (id: string, metric: cw.IMetric, threshold: number, what: string) => {
      const a = new cw.Alarm(this, id, {
        metric, threshold, evaluationPeriods: 1, alarmDescription: what,
        comparisonOperator: cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cw.TreatMissingData.NOT_BREACHING,
      })
      a.addAlarmAction(new cwActions.SnsAction(topic))
      alarms.push(a)
    }
    const fiveMin = { period: Duration.minutes(5), statistic: 'Maximum' }
    for (const [name, q] of [['Ingest', ingestQ], ['Pdf', pdfQ], ['Notify', notifyQ]] as const) {
      alarm(`${name}DeadLetters`, q.deadLetterQueue!.queue.metricApproximateNumberOfMessagesVisible(fiveMin), 1,
        `${name} messages failed three times and are in the dead-letter queue`)
    }
    alarm('IngestQueueAge', ingestQ.metricApproximateAgeOfOldestMessage(fiveMin), 900,
      'A submitted study has waited more than 15 minutes for ingestion')
    alarm('ApiErrors', api.metricErrors({ period: Duration.minutes(5), statistic: 'Sum' }), 5, 'The API failed 5 or more times in 5 minutes')
    alarm('ApiServerErrors', http.metricServerError({ period: Duration.minutes(5), statistic: 'Sum' }), 5,
      'The HTTP API answered 5xx 5 or more times in 5 minutes')
    alarm('TimerErrors', timers.metricErrors({ period: Duration.minutes(5), statistic: 'Sum' }), 1,
      'A timer (escalation, claim expiry, sweep, license check) failed')
    alarm('ProxyErrors', proxy.metricErrors({ period: Duration.minutes(5), statistic: 'Sum' }), 3,
      'The image proxy failed 3 or more times in 5 minutes, so viewers may not load images')
    // FR-SEC-12: a signed report whose hash no longer matches is logged as report.hash_mismatch.
    const mismatch = new logs.MetricFilter(this, 'HashMismatch', {
      logGroup: api.logGroup,
      metricNamespace: 'Tiragn',
      metricName: `ReportHashMismatch-${p.envName}`,
      filterPattern: logs.FilterPattern.stringValue('$.msg', '=', 'report.hash_mismatch'),
      metricValue: '1',
      defaultValue: 0,
    })
    alarm('ReportHashMismatch', mismatch.metric({ period: Duration.minutes(5), statistic: 'Sum' }), 1,
      'A signed report failed its integrity check')

    // ------------------------------------------------------------------ dashboard (free: up to 3, 50 metrics each)
    // Report turnaround by shift comes from the API's embedded metric format lines (app/logging.py).
    const turnaround = (shift: string) => new cw.Metric({
      namespace: 'Tiragn', metricName: 'ReportTurnaroundMinutes', dimensionsMap: { Environment: p.envName, Shift: shift },
      statistic: 'p50', period: Duration.days(1), label: shift === 'day' ? 'Day (read in Ethiopia)' : 'Night (read in the United States)',
    })
    const fiveMinSum = { period: Duration.minutes(5), statistic: 'Sum' }
    const dashboard = new cw.Dashboard(this, 'Dashboard', { dashboardName: `tiragn-${p.envName}`, defaultInterval: Duration.days(7) })
    dashboard.addWidgets(
      new cw.TextWidget({
        width: 24, height: 2,
        markdown: `# Tiragn ${p.envName}\nTurnaround is minutes from submission to the signed report. Night cases arrive between 20:00 and 08:00 Addis Ababa time and are read in the United States.`,
      }),
    )
    dashboard.addWidgets(
      new cw.GraphWidget({ title: 'Report turnaround, median minutes by shift', width: 12, left: [turnaround('day'), turnaround('night')] }),
      new cw.AlarmStatusWidget({ title: 'Alarms', width: 12, height: 6, alarms }),
    )
    dashboard.addWidgets(
      new cw.GraphWidget({
        title: 'HTTP API requests and errors', width: 8,
        left: [http.metricCount(fiveMinSum), http.metricClientError(fiveMinSum), http.metricServerError(fiveMinSum)],
      }),
      new cw.GraphWidget({
        title: 'HTTP API latency (ms)', width: 8,
        left: [http.metricLatency({ statistic: 'p50' }), http.metricLatency({ statistic: 'p90' })],
      }),
      new cw.GraphWidget({ title: 'Report integrity failures', width: 8, left: [mismatch.metric(fiveMinSum)] }),
    )
    dashboard.addWidgets(
      new cw.GraphWidget({ title: 'Lambda errors', width: 12, left: all.map((f) => f.metricErrors({ ...fiveMinSum, label: f.node.id })) }),
      new cw.GraphWidget({
        title: 'Lambda duration p90 (ms)', width: 12,
        left: [api, proxy, ingest, pdf].map((f) => f.metricDuration({ statistic: 'p90', label: f.node.id })),
      }),
    )
    const queues = [['Ingest', ingestQ], ['Pdf', pdfQ], ['Notify', notifyQ]] as const
    dashboard.addWidgets(
      new cw.GraphWidget({
        title: 'Jobs waiting', width: 8,
        left: queues.map(([n, q]) => q.metricApproximateNumberOfMessagesVisible({ ...fiveMin, label: n })),
      }),
      new cw.GraphWidget({
        title: 'Dead-letter queues', width: 8,
        left: queues.map(([n, q]) => q.deadLetterQueue!.queue.metricApproximateNumberOfMessagesVisible({ ...fiveMin, label: n })),
      }),
      new cw.GraphWidget({
        title: 'Oldest study waiting for import (s)', width: 8,
        left: [ingestQ.metricApproximateAgeOfOldestMessage({ ...fiveMin, label: 'Ingest' })],
      }),
    )

    // ------------------------------------------------------------------ saved Logs Insights queries (free)
    const functionLogs = all.map((f) => f.logGroup)
    new logs.QueryDefinition(this, 'ErrorsQuery', {
      queryDefinitionName: `tiragn-${p.envName}/errors`,
      queryString: new logs.QueryString({
        fields: ['@timestamp', '@log', 'msg', 'case_id', 'exc'],
        filterStatements: ['level = "ERROR"'], sort: '@timestamp desc', limit: 100,
      }),
      logGroups: functionLogs,
    })
    new logs.QueryDefinition(this, 'CaseQuery', {
      queryDefinitionName: `tiragn-${p.envName}/one-case`,
      queryString: new logs.QueryString({
        fields: ['@timestamp', '@log', 'level', 'msg'],
        filterStatements: ['case_id = "PUT-THE-CASE-ID-HERE"'], sort: '@timestamp asc', limit: 500,
      }),
      logGroups: functionLogs,
    })
    new logs.QueryDefinition(this, 'SlowRequestsQuery', {
      queryDefinitionName: `tiragn-${p.envName}/slow-requests`,
      queryString: new logs.QueryString({
        fields: ['time', 'route', 'status', 'latencyMs', 'integrationMs'],
        filterStatements: ['latencyMs > 2000'], sort: 'latencyMs desc', limit: 100,
      }),
      logGroups: [accessLogs],
    })

    new CfnOutput(this, 'ReportSigningKeyArn', { value: reportKey.keyArn })
    new CfnOutput(this, 'ApiUrl', { value: http.apiEndpoint })
    new CfnOutput(this, 'WsUrl', { value: wsStage.url })
    new CfnOutput(this, 'BucketName', { value: bucket.bucketName })
    new CfnOutput(this, 'DicomwebUrl', { value: proxyUrl.url })
    new CfnOutput(this, 'DicomwebLiveUrl', { value: proxyLiveUrl.url })
    new CfnOutput(this, 'DashboardName', { value: dashboard.dashboardName })
    new CfnOutput(this, 'AlarmTopicArn', { value: topic.topicArn })
    new CfnOutput(this, 'OrthancUrl', { value: orthanc.url })
  }
}
