# Bank Data Ingestion Framework - Infrastructure Repository

## Overview
This repository contains AWS CloudFormation templates and deployment scripts for the enterprise-grade data ingestion framework. It provisions all necessary AWS resources with a single command.

## Architecture
- **S3 Buckets**: Raw, validated, and processed data storage
- **Lambda Functions**: Core processing logic
- **Step Functions**: Orchestration workflows  
- **IAM Roles**: Secure access with least privilege
- **CloudWatch**: Logging and monitoring
- **Glue Data Catalog**: Schema management

## Prerequisites
- AWS CLI configured with appropriate permissions
- AWS account with admin rights or specific IAM permissions
- Bash shell (Git Bash on Windows)

## Quick Start

### Deploy Framework
```bash
./deploy.sh dev-myname
```

### Tear Down Framework
```bash
./destroy.sh dev-myname
```

## Environment Naming
The framework uses environment-specific naming to ensure isolation:
- Format: `{environment}-data-ingestion-{resource-type}`
- Example: `dev-myname-data-ingestion-raw-bucket`

## Resources Created
- S3 buckets for data lifecycle management
- Lambda functions for processing
- Step Functions for orchestration
- IAM roles and policies
- CloudWatch log groups
- Glue database and tables

## Security Features
- Principle of least privilege IAM policies
- Encrypted S3 buckets
- VPC endpoints for secure communication
- Resource-based access control

## Monitoring
- CloudWatch metrics for all services
- Custom dashboards for pipeline monitoring
- Alerting for failures and performance issues