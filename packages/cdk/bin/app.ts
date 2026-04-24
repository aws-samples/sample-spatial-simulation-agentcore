#!/usr/bin/env node
/*
 * Copyright (c) 2026 Amazon.com
 * This file is licensed under the MIT License.
 * See the LICENSE file in the project root for full license information.
 */
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { SimulationStack } from '../lib/simulation-stack';

const app = new cdk.App();

new SimulationStack(app, 'GeosimStack', {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  },
  description: 'Geospatial ABM Simulation with AgentCore Gateway and Strands Agents',
});
