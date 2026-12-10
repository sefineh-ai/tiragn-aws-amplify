/**
 * Orthanc DICOM server on one EC2 instance (docs/architecture.md: used because AWS HealthImaging is
 * denied by our organization's SCP).
 *
 *  - t4g.small (free-tier eligible), Amazon Linux 2023, encrypted 30 GB gp3 disk for studies and index.
 *  - Only Caddy listens publicly (443, plus 80 for the HTTPS redirect). It gets a Let's Encrypt
 *    certificate for <elastic-ip>.sslip.io and forwards only /dicom-web/* to Orthanc on 127.0.0.1.
 *    Orthanc Explorer and its REST API are not reachable from outside.
 *  - Orthanc requires basic auth. The password is generated on the server at first boot and stored as
 *    an SSM SecureString; only the server can write it and only our Lambdas can read it.
 *  - No SSH: maintenance through SSM Session Manager.
 * The browser never talks to Orthanc: the DICOMweb proxy Lambda checks case access first (FR-SEC-01/02).
 */
import { Fn, Stack } from 'aws-cdk-lib'
import * as ec2 from 'aws-cdk-lib/aws-ec2'
import * as iam from 'aws-cdk-lib/aws-iam'
import { Construct } from 'constructs'

// Amazon Linux 2023 for arm64 in eu-north-1, the image both Orthanc servers run.
const ORTHANC_AMI_REGION = 'eu-north-1'
const ORTHANC_AMI = 'ami-0ee0528dd94863758'

export class Orthanc extends Construct {
  readonly url: string
  readonly passwordParameter: string
  readonly passwordParameterArn: string

  constructor(scope: Construct, id: string, props: { envName: string }) {
    super(scope, id)
    const stack = Stack.of(this)
    this.passwordParameter = `/tiragn/${props.envName}/orthanc-password`
    this.passwordParameterArn = `arn:aws:ssm:${stack.region}:${stack.account}:parameter${this.passwordParameter}`

    const vpc = ec2.Vpc.fromLookup(this, 'Vpc', { isDefault: true })
    const sg = new ec2.SecurityGroup(this, 'Sg', { vpc, description: 'Orthanc via Caddy: HTTPS only', allowAllOutbound: true })
    sg.addIngressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(443), 'HTTPS (DICOMweb for the proxy Lambda)')
    sg.addIngressRule(ec2.Peer.anyIpv4(), ec2.Port.tcp(80), 'HTTP, redirected to HTTPS by Caddy')

    const role = new iam.Role(this, 'Role', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore')],
    })
    role.addToPolicy(new iam.PolicyStatement({ actions: ['ssm:PutParameter'], resources: [this.passwordParameterArn] }))

    const eip = new ec2.CfnEIP(this, 'Ip', { domain: 'vpc', tags: [{ key: 'Name', value: `tiragn-${props.envName}-orthanc` }] })
    const host = Fn.join('', [eip.ref, '.sslip.io'])
    this.url = Fn.join('', ['https://', host])

    const userData = ec2.UserData.forLinux()
    userData.addCommands(
      'set -euo pipefail',
      'dnf install -y docker',
      'systemctl enable --now docker',
      'install -d -m 700 /etc/tiragn /var/lib/orthanc',
      // One password for the life of the disk; SSM holds the copy the Lambdas read.
      'if [ ! -s /etc/tiragn/orthanc.pw ]; then openssl rand -hex 24 > /etc/tiragn/orthanc.pw; chmod 600 /etc/tiragn/orthanc.pw; fi',
      `aws ssm put-parameter --region ${stack.region} --name ${this.passwordParameter} --type SecureString --overwrite --value "$(cat /etc/tiragn/orthanc.pw)" >/dev/null`,
      'PW=$(cat /etc/tiragn/orthanc.pw)',
      'docker network create tiragn || true',
      'docker run -d --name orthanc --restart unless-stopped --network tiragn -v /var/lib/orthanc:/var/lib/orthanc/db ' +
        '-e DICOM_WEB_PLUGIN_ENABLED=true -e ORTHANC__NAME=tiragn -e ORTHANC__AUTHENTICATION_ENABLED=true ' +
        '-e ORTHANC__REGISTERED_USERS="{\\"tiragn\\": \\"$PW\\"}" -e ORTHANC__DICOM_SERVER_ENABLED=false ' +
        '-e ORTHANC__MAXIMUM_STORAGE_SIZE=20000 -e VERBOSE_ENABLED=false orthancteam/orthanc:latest',
      'install -d /etc/caddy /var/lib/caddy',
      Fn.join('', [
        "cat > /etc/caddy/Caddyfile <<'CADDY'\n", host, ' {\n',
        '  @dicomweb path /dicom-web/*\n',
        '  handle @dicomweb {\n    reverse_proxy orthanc:8042\n  }\n',
        '  handle {\n    respond 404\n  }\n',
        '}\nCADDY',
      ]),
      'docker run -d --name caddy --restart unless-stopped --network tiragn -p 80:80 -p 443:443 ' +
        '-v /etc/caddy/Caddyfile:/etc/caddy/Caddyfile:ro -v /var/lib/caddy:/data caddy:2',
    )

    const instance = new ec2.Instance(this, 'Server', {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T4G, ec2.InstanceSize.SMALL),
      // Pinned. "Latest Amazon Linux" was looked up again on every deploy, and each new AWS release
      // replaced the server and deleted its disk with every study on it (2026-12-10). To move to a
      // newer image, change this ID on purpose and re-import the images (operator restore_images).
      machineImage: ec2.MachineImage.genericLinux({ [ORTHANC_AMI_REGION]: ORTHANC_AMI }),
      securityGroup: sg,
      role,
      userData,
      requireImdsv2: true,
      blockDevices: [{ deviceName: '/dev/xvda', volume: ec2.BlockDeviceVolume.ebs(30, { volumeType: ec2.EbsDeviceVolumeType.GP3, encrypted: true }) }],
      instanceName: `tiragn-${props.envName}-orthanc`,
    })
    new ec2.CfnEIPAssociation(this, 'IpAssoc', { allocationId: eip.attrAllocationId, instanceId: instance.instanceId })
  }
}
