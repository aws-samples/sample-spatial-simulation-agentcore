/*
 * Copyright (c) 2026 Amazon.com
 * This file is licensed under the MIT License.
 * See the LICENSE file in the project root for full license information.
 */
import * as cdk from 'aws-cdk-lib';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as cloudwatch from 'aws-cdk-lib/aws-cloudwatch';
import * as cloudwatch_actions from 'aws-cdk-lib/aws-cloudwatch-actions';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as ecr_assets from 'aws-cdk-lib/aws-ecr-assets';
import * as agentcore from '@aws-cdk/aws-bedrock-agentcore-alpha';
import { Construct } from 'constructs';
import * as fs from 'fs';
import * as path from 'path';

export class SimulationStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // ============================================================
    // STORAGE LAYER
    // ============================================================

    // DynamoDB: World state table
    const worldStateTable = new dynamodb.Table(this, 'WorldStateTable', {
      tableName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-world-state`,
      partitionKey: { name: 'simulation_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'world_id', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      encryption: dynamodb.TableEncryption.AWS_MANAGED,
      pointInTimeRecovery: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // DynamoDB: Agent state table
    const agentStateTable = new dynamodb.Table(this, 'AgentStateTable', {
      tableName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-agent-state`,
      partitionKey: { name: 'simulation_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'agent_id', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      encryption: dynamodb.TableEncryption.AWS_MANAGED,
      pointInTimeRecovery: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // DynamoDB: Simulation history table
    const simulationHistoryTable = new dynamodb.Table(this, 'SimulationHistoryTable', {
      tableName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-simulation-history`,
      partitionKey: { name: 'simulation_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestep', type: dynamodb.AttributeType.NUMBER },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      encryption: dynamodb.TableEncryption.AWS_MANAGED,
      pointInTimeRecovery: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // S3: Server access logs (shared destination for all buckets)
    const accessLogsBucket = new s3.Bucket(this, 'AccessLogsBucket', {
      bucketName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-access-logs`,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      lifecycleRules: [
        { expiration: cdk.Duration.days(365), id: 'expire-old-logs' },
      ],
    });

    // S3: Scenarios
    const scenariosBucket = new s3.Bucket(this, 'ScenariosBucket', {
      bucketName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-scenarios`,
      versioned: true,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      serverAccessLogsBucket: accessLogsBucket,
      serverAccessLogsPrefix: 'scenarios/',
      lifecycleRules: [
        {
          id: 'transition-to-ia',
          transitions: [{
            storageClass: s3.StorageClass.INFREQUENT_ACCESS,
            transitionAfter: cdk.Duration.days(90),
          }],
        },
      ],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
      autoDeleteObjects: false,
    });

    // S3: Results (turn states + videos)
    const resultsBucket = new s3.Bucket(this, 'ResultsBucket', {
      bucketName: `geosim-${cdk.Aws.REGION}-${cdk.Aws.ACCOUNT_ID}-results`,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      serverAccessLogsBucket: accessLogsBucket,
      serverAccessLogsPrefix: 'results/',
      lifecycleRules: [
        { expiration: cdk.Duration.days(90), id: 'expire-old-results' },
      ],
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // ============================================================
    // NETWORK LAYER - VPC FOR LAMBDA
    // ============================================================

    const vpc = new ec2.Vpc(this, 'LambdaVpc', {
      maxAzs: 2,
      subnetConfiguration: [{
        name: 'Isolated',
        subnetType: ec2.SubnetType.PRIVATE_ISOLATED,
      }],
    });

    vpc.addGatewayEndpoint('DynamoDbEndpoint', {
      service: ec2.GatewayVpcEndpointAwsService.DYNAMODB,
    });

    vpc.addGatewayEndpoint('S3Endpoint', {
      service: ec2.GatewayVpcEndpointAwsService.S3,
    });

    vpc.addInterfaceEndpoint('CloudWatchLogsEndpoint', {
      service: ec2.InterfaceVpcEndpointAwsService.CLOUDWATCH_LOGS,
    });

    vpc.addInterfaceEndpoint('XRayEndpoint', {
      service: ec2.InterfaceVpcEndpointAwsService.XRAY,
    });

    // ============================================================
    // COMPUTE LAYER - WORLD SERVICE (LAMBDA)
    // ============================================================

    // World Service Lambda (Docker image)
    const worldServiceLambda = new lambda.DockerImageFunction(this, 'WorldService', {
      code: lambda.DockerImageCode.fromImageAsset('../agentcore', {
        file: 'lambda/world_server/Dockerfile',
      }),
      timeout: cdk.Duration.minutes(15),
      memorySize: 2048,
      tracing: lambda.Tracing.ACTIVE,
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_ISOLATED },
      environment: {
        WORLD_STATE_TABLE: worldStateTable.tableName,
        AGENT_STATE_TABLE: agentStateTable.tableName,
        SIMULATION_HISTORY_TABLE: simulationHistoryTable.tableName,
        SCENARIOS_BUCKET: scenariosBucket.bucketName,
        RESULTS_BUCKET: resultsBucket.bucketName,
        LOG_LEVEL: 'INFO',
      },
    });

    // Grant permissions
    worldStateTable.grantReadWriteData(worldServiceLambda);
    agentStateTable.grantReadWriteData(worldServiceLambda);
    simulationHistoryTable.grantReadWriteData(worldServiceLambda);
    scenariosBucket.grantRead(worldServiceLambda);
    resultsBucket.grantReadWrite(worldServiceLambda);

    // ============================================================
    // MONITORING - CLOUDWATCH ALARMS
    // ============================================================

    const alarmTopic = new sns.Topic(this, 'AlarmTopic', {
      topicName: `geosim-${cdk.Aws.REGION}-alarms`,
      displayName: 'Geosim Lambda Alarms',
    });

    const alarmAction = new cloudwatch_actions.SnsAction(alarmTopic);

    const errorsAlarm = worldServiceLambda.metricErrors({
      period: cdk.Duration.minutes(5),
      statistic: 'Sum',
    }).createAlarm(this, 'LambdaErrorsAlarm', {
      alarmName: 'geosim-world-service-errors',
      threshold: 1,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    errorsAlarm.addAlarmAction(alarmAction);

    const throttlesAlarm = worldServiceLambda.metricThrottles({
      period: cdk.Duration.minutes(5),
      statistic: 'Sum',
    }).createAlarm(this, 'LambdaThrottlesAlarm', {
      alarmName: 'geosim-world-service-throttles',
      threshold: 1,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    throttlesAlarm.addAlarmAction(alarmAction);

    const durationAlarm = worldServiceLambda.metricDuration({
      period: cdk.Duration.minutes(5),
      statistic: 'p99',
    }).createAlarm(this, 'LambdaDurationAlarm', {
      alarmName: 'geosim-world-service-duration-p99',
      threshold: 60_000,
      evaluationPeriods: 3,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    durationAlarm.addAlarmAction(alarmAction);

    const invocationsAlarm = worldServiceLambda.metricInvocations({
      period: cdk.Duration.minutes(5),
      statistic: 'Sum',
    }).createAlarm(this, 'LambdaInvocationsAlarm', {
      alarmName: 'geosim-world-service-invocations',
      threshold: 1000,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    invocationsAlarm.addAlarmAction(alarmAction);

    const concurrencyAlarm = worldServiceLambda.metric('ConcurrentExecutions', {
      period: cdk.Duration.minutes(5),
      statistic: 'Maximum',
    }).createAlarm(this, 'LambdaConcurrencyAlarm', {
      alarmName: 'geosim-world-service-concurrency',
      threshold: 50,
      evaluationPeriods: 1,
      comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
      treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
    });
    concurrencyAlarm.addAlarmAction(alarmAction);

    // ============================================================
    // AGENTCORE GATEWAY - MCP HUB
    // ============================================================

    // Create AgentCore Gateway with IAM authentication
    // Note: the L2 construct creates a trust policy with ArnLike wildcard on the
    // gateway name. This is required because the bedrock-agentcore service needs
    // to AssumeRole during gateway creation, before the gateway ARN exists.
    const gateway = new agentcore.Gateway(this, 'SimGatewayIAM', {
      gatewayName: `geosim-${cdk.Aws.REGION}-world-gateway-iam`,
      description: 'MCP hub for geospatial simulation world tools (IAM auth)',
      authorizerConfiguration: agentcore.GatewayAuthorizer.usingAwsIam(),
    });

    // Load tool schemas generated from Pydantic models (single source of truth)
    // Regenerate with: uv run python -m geosim_shared.export_schemas packages/cdk/tool-schemas.json
    const toolSchemaPath = path.join(__dirname, '..', 'tool-schemas.json');
    const toolDefinitions = JSON.parse(fs.readFileSync(toolSchemaPath, 'utf-8'));
    const toolSchema = agentcore.ToolSchema.fromInline(toolDefinitions);

    // Add Lambda target with all tools
    gateway.addLambdaTarget('WorldServiceTools', {
      gatewayTargetName: 'world-service-tools',
      description: 'World service tools for simulation operations',
      lambdaFunction: worldServiceLambda,
      toolSchema: toolSchema,
    });

    // ============================================================
    // AGENTCORE RUNTIME - SIMULATION RUNNER
    // ============================================================

    // Build and deploy simulation runner container
    const runnerArtifact = agentcore.AgentRuntimeArtifact.fromAsset(
      '../agentcore',
      {
        file: 'runner/Dockerfile',
        platform: ecr_assets.Platform.LINUX_ARM64,
      }
    );

    // Create AgentCore Runtime for simulation runner
    const simulationRuntime = new agentcore.Runtime(this, 'OrchestratorRuntime', {
      runtimeName: `geosim_runner`,
      description: 'Simulation runner for Sugarscape',
      agentRuntimeArtifact: runnerArtifact,
      environmentVariables: {
        AGENTCORE_GATEWAY_URL: gateway.gatewayUrl || '',
        AWS_REGION: cdk.Aws.REGION,
        LOG_LEVEL: 'INFO',
        DEPLOYED_AT: new Date().toISOString(),
      },
    });

    // Grant runner permission to invoke Gateway
    gateway.grantInvoke(simulationRuntime.role);

    // Grant runner permission to invoke only the specific Bedrock models
    // required by the simulation (least-privilege per GEOSIMSTACK-THREAT-002)
    const allowedModels = [
      // Cross-region inference profile used by the runner
      'arn:aws:bedrock:us-east-1:*:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0',
      // Underlying foundation model accessed via the inference profile
      'arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0',
    ];
    simulationRuntime.role.addToPrincipalPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        'bedrock:InvokeModel',
        'bedrock:InvokeModelWithResponseStream',
      ],
      resources: allowedModels,
    }));

    // Create endpoint for simulation runner
    const simulationEndpoint = simulationRuntime.addEndpoint('MainEndpoint', {
      description: 'Main invocation endpoint for simulation runner',
    });

    // ============================================================
    // OUTPUTS
    // ============================================================

    new cdk.CfnOutput(this, 'AgentCoreGatewayArn', {
      value: gateway.gatewayArn,
      description: 'AgentCore Gateway ARN',
      exportName: 'GeosimGatewayArn',
    });

    new cdk.CfnOutput(this, 'AgentCoreGatewayUrl', {
      value: gateway.gatewayUrl || 'Gateway URL will be available after deployment',
      description: 'AgentCore Gateway MCP endpoint',
      exportName: 'GeosimGatewayUrl',
    });

    new cdk.CfnOutput(this, 'WorldServiceLambdaArn', {
      value: worldServiceLambda.functionArn,
      description: 'World Service Lambda ARN',
      exportName: 'GeosimWorldServiceArn',
    });

    new cdk.CfnOutput(this, 'WorldStateTableName', {
      value: worldStateTable.tableName,
      description: 'DynamoDB table for world state',
      exportName: 'GeosimWorldStateTable',
    });

    new cdk.CfnOutput(this, 'AgentStateTableName', {
      value: agentStateTable.tableName,
      description: 'DynamoDB table for agent state',
      exportName: 'GeosimAgentStateTable',
    });

    new cdk.CfnOutput(this, 'SimulationHistoryTableName', {
      value: simulationHistoryTable.tableName,
      description: 'DynamoDB table for simulation history',
      exportName: 'GeosimHistoryTable',
    });

    new cdk.CfnOutput(this, 'ScenariosBucketName', {
      value: scenariosBucket.bucketName,
      description: 'S3 bucket for scenarios',
      exportName: 'GeosimScenariosBucket',
    });

    new cdk.CfnOutput(this, 'ResultsBucketName', {
      value: resultsBucket.bucketName,
      description: 'S3 bucket for results',
      exportName: 'GeosimResultsBucket',
    });

    new cdk.CfnOutput(this, 'OrchestratorRuntimeArn', {
      value: simulationRuntime.agentRuntimeArn,
      description: 'AgentCore Runtime ARN for simulation runner',
      exportName: 'GeosimOrchestratorArn',
    });

    new cdk.CfnOutput(this, 'OrchestratorEndpointArn', {
      value: simulationEndpoint.agentRuntimeEndpointArn,
      description: 'Simulation runner invocation endpoint ARN',
      exportName: 'GeosimOrchestratorEndpoint',
    });

    new cdk.CfnOutput(this, 'OrchestratorEndpointName', {
      value: simulationEndpoint.endpointName,
      description: 'Simulation runner endpoint name',
      exportName: 'GeosimOrchestratorEndpointName',
    });

    new cdk.CfnOutput(this, 'AlarmTopicArn', {
      value: alarmTopic.topicArn,
      description: 'SNS topic for Lambda alarm notifications',
      exportName: 'GeosimAlarmTopicArn',
    });
  }
}
