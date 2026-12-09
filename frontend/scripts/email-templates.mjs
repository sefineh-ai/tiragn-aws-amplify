// Builds the branded sign-in emails in email-templates/ (one shared layout, six flows).
// Run: node scripts/email-templates.mjs && aws amplifygen3 templates validate
// Amplify applies them only when backend.auth.platform.customEmail.smtp is set (amplify.jsonc).
import { writeFileSync } from 'node:fs'

const BRAND = '#025672', BRAND_DARK = '#013d51', TINT = '#e8f3f6', TEXT = '#191919', MUTED = '#5c5f66', LINE = '#e3e5e8'
const FONT = "'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
const CONTACT = 'sefinehtesfa@gmail.com'

const button = (url, label) => `
<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 8px">
  <tr><td align="center" bgcolor="${BRAND}" style="border-radius:8px">
    <a href="${url}" target="_blank" style="display:inline-block;padding:14px 28px;font-family:${FONT};font-size:16px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:8px">${label}</a>
  </td></tr>
</table>`

const fallback = (url) => `
<p style="margin:20px 0 0;font-size:13px;line-height:20px;color:${MUTED}">If the button does not work, copy this link into your browser:<br>
<a href="${url}" style="color:${BRAND};word-break:break-all">${url}</a></p>`

const layout = ({ subject, preheader, heading, body, note }) => `{{!subject: ${subject}}}
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>${subject}</title>
</head>
<body style="margin:0;padding:0;background:#f6f7f9;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">${preheader}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f6f7f9">
  <tr><td align="center" style="padding:32px 16px">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px">
      <tr><td style="background:${BRAND};background-image:linear-gradient(135deg,${BRAND} 0%,${BRAND_DARK} 100%);border-radius:12px 12px 0 0;padding:24px 32px">
        <span style="font-family:${FONT};font-size:24px;font-weight:700;letter-spacing:0.5px;color:#ffffff">Tiragn</span>
        <span style="font-family:${FONT};font-size:13px;color:#cfe6ee;padding-left:10px">Teleradiology for Ethiopia</span>
      </td></tr>
      <tr><td style="background:#ffffff;border:1px solid ${LINE};border-top:0;border-radius:0 0 12px 12px;padding:36px 32px 32px;font-family:${FONT};color:${TEXT}">
        <h1 style="margin:0 0 16px;font-size:22px;line-height:30px;font-weight:700;color:${TEXT}">${heading}</h1>
        ${body}
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:28px">
          <tr><td style="background:${TINT};border-radius:8px;padding:14px 16px;font-size:13px;line-height:20px;color:${BRAND_DARK}">${note}</td></tr>
        </table>
      </td></tr>
      <tr><td style="padding:24px 32px 0;font-family:${FONT};font-size:12px;line-height:18px;color:${MUTED};text-align:center">
        Tiragn connects patients and physicians in Ethiopia with our radiologists, by day and overnight.<br>
        Questions? Write to <a href="mailto:${CONTACT}" style="color:${BRAND}">${CONTACT}</a>.<br>
        This is an automatic message from {{appName}}; replies to it are not read.
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>
`

const p = (text) => `<p style="margin:0 0 12px;font-size:16px;line-height:24px;color:${TEXT}">${text}</p>`

const templates = {
  verification: layout({
    subject: 'Confirm your email for Tiragn',
    preheader: 'One step left: confirm your email address to start using Tiragn.',
    heading: 'Welcome to Tiragn',
    body: p('Thank you for creating your account. Confirm your email address to finish setting it up.')
      + button('{{confirmationUrl}}', 'Confirm my email') + fallback('{{confirmationUrl}}'),
    note: 'If you did not create a Tiragn account, you can ignore this email; no account will be activated.',
  }),
  resetPassword: layout({
    subject: 'Reset your Tiragn password',
    preheader: 'Choose a new password for your Tiragn account.',
    heading: 'Reset your password',
    body: p('We received a request to reset the password for your Tiragn account. Choose a new one with the button below.')
      + button('{{resetUrl}}', 'Choose a new password') + fallback('{{resetUrl}}'),
    note: 'If you did not ask to reset your password, ignore this email: your password stays the same. If this keeps happening, contact us.',
  }),
  emailOtp: layout({
    subject: 'Your Tiragn code: {{otp}}',
    preheader: 'Your one-time Tiragn code is inside.',
    heading: 'Your one-time code',
    body: p('Enter this code in Tiragn to continue:')
      + `<p style="margin:20px 0 8px;font-family:Consolas,'Courier New',monospace;font-size:34px;line-height:40px;font-weight:700;letter-spacing:8px;color:${BRAND}">{{otp}}</p>`
      + `<p style="margin:0;font-size:13px;line-height:20px;color:${MUTED}">The code works once and expires shortly.</p>`,
    note: 'Never share this code. Tiragn staff will never ask you for it. If you did not try to sign in, change your password.',
  }),
  changeEmail: layout({
    subject: 'Confirm your new email for Tiragn',
    preheader: 'Confirm the change of your Tiragn sign-in email.',
    heading: 'Confirm your new email',
    body: p('You asked to change the email address of your Tiragn account to <strong>{{newEmail}}</strong>. Confirm the change with the button below.')
      + button('{{confirmationUrl}}', 'Confirm the change') + fallback('{{confirmationUrl}}'),
    note: 'If you did not ask for this change, ignore this email and your address stays the same. Consider changing your password.',
  }),
  deleteUser: layout({
    subject: 'Confirm deleting your Tiragn account',
    preheader: 'Confirm that you want to delete your Tiragn account.',
    heading: 'Delete your account?',
    body: p('You asked to delete your Tiragn account. Confirm with the button below. Signed reports and the audit log are kept as medical records, as our privacy notice explains.')
      + button('{{confirmationUrl}}', 'Delete my account') + fallback('{{confirmationUrl}}'),
    note: 'If you did not ask for this, ignore this email: your account stays as it is.',
  }),
  magicLink: layout({
    subject: 'Your Tiragn sign-in link',
    preheader: 'Use this link to sign in to Tiragn.',
    heading: 'Sign in to Tiragn',
    body: p('Use the button below to sign in. The link works once.')
      + button('{{magicLinkUrl}}', 'Sign in') + fallback('{{magicLinkUrl}}'),
    note: 'If you did not try to sign in, ignore this email.',
  }),
}

for (const [flow, html] of Object.entries(templates)) writeFileSync(`email-templates/${flow}.html`, html)
console.log(`wrote ${Object.keys(templates).length} templates`)
