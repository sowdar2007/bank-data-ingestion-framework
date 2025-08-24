# CI/CD Setup Guide for Bank Data Ingestion Framework

## 🚀 Overview

This guide explains how to set up and use the CI/CD pipeline for the Bank Data Ingestion Framework. The setup enables automated deployment of data ingestion pipelines when business requirements are provided via Pull Requests.

## 📁 Repository Structure

```
bank-data-ingestion-framework/
├── infrastructure-repo/        # AWS infrastructure components
│   ├── .github/workflows/
│   │   └── deploy-infrastructure.yml
│   └── cloudformation/
├── core-framework-repo/        # Reusable Lambda functions
│   ├── .github/workflows/
│   │   └── deploy-core-framework.yml
│   ├── src/
│   └── tests/
└── tenant-repo/               # Business-specific configurations
    ├── .github/workflows/
    │   ├── deploy-pipeline.yml
    │   └── validate-pr.yml
    ├── *.yaml                 # Pipeline configurations
    └── schemas/               # Data schemas
```

## 🔄 CI/CD Workflow

### 1. Infrastructure Deployment Flow

```mermaid
graph TD
    A[Push to infrastructure-repo] --> B[Validate CloudFormation]
    B --> C[Security Scan]
    C --> D[Deploy to Dev]
    D --> E[Deploy to Staging]
    E --> F[Manual Deploy to Prod]
```

**Triggers:**
- Push to `develop` → Deploy to dev environment
- Push to `main` → Deploy to staging environment
- Manual dispatch → Deploy to any environment

### 2. Core Framework Deployment Flow

```mermaid
graph TD
    A[Push to core-framework-repo] --> B[Run Tests]
    B --> C[Security Scan]
    C --> D[Build Lambda Packages]
    D --> E[Deploy to Dev]
    E --> F[Deploy to Staging]
    F --> G[Manual Deploy to Prod]
```

**Triggers:**
- Changes to `src/` directory
- Changes to `requirements.txt`

### 3. Tenant Pipeline Deployment Flow (Main Feature)

```mermaid
graph TD
    A[Create PR with pipeline config] --> B[Validate YAML]
    B --> C[Validate Business Logic]
    C --> D[Security Scan]
    D --> E[Cost Estimation]
    E --> F[Deploy to Dev Environment]
    F --> G[Add PR Comment with Results]
    
    H[Merge to main] --> I[Deploy to Staging]
    I --> J[Manual Deploy to Prod]
```

## 🛠️ Setup Instructions

### Step 1: Configure GitHub Secrets

#### Repository Secrets (for all repos):
```bash
# Development environment
AWS_ACCESS_KEY_ID              # AWS access key for dev
AWS_SECRET_ACCESS_KEY          # AWS secret key for dev

# Staging environment  
STAGING_AWS_ACCESS_KEY_ID      # AWS access key for staging
STAGING_AWS_SECRET_ACCESS_KEY  # AWS secret key for staging

# Production environment
PROD_AWS_ACCESS_KEY_ID         # AWS access key for prod
PROD_AWS_SECRET_ACCESS_KEY     # AWS secret key for prod
```

#### Optional Secrets:
```bash
SLACK_WEBHOOK_DEV             # Slack notifications for dev
SLACK_WEBHOOK_STAGING         # Slack notifications for staging  
SLACK_WEBHOOK_PROD            # Slack notifications for prod
PAGERDUTY_PROD_KEY           # PagerDuty integration for prod alerts
```

### Step 2: Configure GitHub Environments

Create three environments in GitHub repository settings:

1. **development**
   - No protection rules
   - Auto-deployment enabled

2. **staging**
   - Require 1 reviewer
   - 5-minute wait timer
   - Only `main` branch can deploy

3. **production**
   - Require 2 reviewers from specific teams
   - 30-minute wait timer
   - Manual deployment only

### Step 3: Set up Branch Protection Rules

```yaml
main branch:
  - Require PR reviews (2 reviewers)
  - Require status checks to pass
  - Required checks:
    - validate-yaml
    - validate-business-logic
    - security-scan
  - Restrict pushes to admins only

develop branch:
  - Require PR reviews (1 reviewer)
  - Require status checks to pass
  - Allow force pushes by admins
```

## 📋 How to Use the CI/CD Pipeline

### For Business Users: Adding a New Data Pipeline

1. **Create a new pipeline configuration file:**
```yaml
# my_new_pipeline.yaml
line_of_business: "retail_bank"
service_domain: "customer_analytics"  
crew: "data_engineering"
squad: "analytics_team"
configuration_item: "customer_behavior"
source_file_format: "csv"
schema_file_path: "s3://config-bucket/schemas/customer_behavior.json"
source_s3_path: "s3://raw-bucket/analytics/customer-behavior/"
```

2. **Create corresponding schema file:**
```json
// schemas/customer_behavior.json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "Customer Behavior Schema",
  "type": "object",
  "required": ["customer_id", "event_date", "behavior_type"],
  "properties": {
    "customer_id": {"type": "string"},
    "event_date": {"type": "string", "format": "date"},
    "behavior_type": {"type": "string"}
  }
}
```

3. **Create Pull Request:**
   - Create feature branch: `feature/add-customer-behavior-pipeline`
   - Add both files to tenant-repo
   - Create PR to `develop` branch
   - CI/CD automatically validates and deploys to dev environment

4. **Monitor Deployment:**
   - Check PR comments for deployment status
   - Test pipeline by uploading sample data
   - Get approval and merge to trigger staging deployment

### For DevOps Engineers: Managing Infrastructure

1. **Infrastructure Changes:**
   - Make changes to CloudFormation templates
   - Push to `develop` for dev deployment
   - Push to `main` for staging deployment
   - Use manual dispatch for production

2. **Core Framework Updates:**
   - Update Lambda function code in `src/`
   - Push changes trigger automatic testing and deployment
   - Lambda packages are built and deployed automatically

## 🔍 Validation Process

### Automatic Validations on PR:

1. **YAML Syntax Validation**
   - Valid YAML structure
   - yamllint compliance

2. **Business Logic Validation**
   - Required fields present
   - Naming conventions followed
   - File format validation
   - S3 path validation
   - Schema file existence

3. **Schema Validation**
   - Valid JSON Schema syntax
   - Schema compliance with standards

4. **Security Scanning**
   - No hardcoded secrets
   - Secure S3 bucket naming
   - Infrastructure security checks

5. **Cost Estimation**
   - Estimated monthly AWS costs
   - Budget threshold validation

## 🚨 Troubleshooting

### Common Issues:

1. **Pipeline Validation Fails**
   - Check required fields in YAML
   - Ensure schema file exists in `schemas/` directory
   - Validate S3 path format

2. **Deployment Fails**
   - Verify AWS credentials are configured
   - Check infrastructure stack exists
   - Ensure Lambda functions are deployed

3. **Environment Not Found**
   - Verify environment name matches infrastructure deployment
   - Check CloudFormation stack status

4. **Permission Errors**
   - Verify AWS IAM roles have necessary permissions
   - Check GitHub environment protection rules

### Debug Steps:

1. **Check GitHub Actions logs**
   - Go to Actions tab in repository
   - Click on failed workflow run
   - Examine step-by-step logs

2. **Verify AWS Resources**
   - Check CloudFormation stacks exist
   - Verify S3 buckets are created
   - Confirm Lambda functions are deployed

3. **Test Configuration Locally**
   - Use `--validate-only` flag with deploy script
   - Check YAML syntax with yamllint
   - Validate JSON schema with jsonschema

## 📊 Monitoring and Observability

### Built-in Monitoring:

1. **GitHub Actions Dashboard**
   - Workflow run history
   - Success/failure metrics
   - Deployment frequency

2. **AWS CloudWatch**
   - Lambda function metrics
   - Step Functions execution status
   - S3 bucket activity

3. **Cost Tracking**
   - Per-pipeline cost allocation
   - Budget alerts and thresholds
   - Resource utilization metrics

### Notification Channels:

- **GitHub PR Comments**: Deployment status and links
- **Slack Integration**: Success/failure notifications  
- **Email Alerts**: Critical failures and production changes
- **PagerDuty**: Production incident escalation

## 🔐 Security Considerations

### Implemented Security Features:

1. **Secret Management**
   - GitHub Secrets for credentials
   - No hardcoded secrets in code
   - Automatic secret scanning

2. **Access Control**
   - Branch protection rules
   - Environment-based permissions
   - Required reviewers for production

3. **Infrastructure Security**
   - CloudFormation template validation
   - Security scanning with cfn_nag
   - S3 bucket encryption and access controls

4. **Compliance**
   - Audit logging enabled
   - Change tracking
   - Regulatory requirement tags

## 🎯 Best Practices

### For Business Teams:
1. Use descriptive pipeline names
2. Include comprehensive schemas
3. Set appropriate data retention policies
4. Add business metadata for governance

### For Engineering Teams:
1. Test changes in development first
2. Use feature branches for new functionality
3. Include comprehensive test coverage
4. Monitor pipeline performance and costs

### For Operations Teams:
1. Regular backup of critical configurations
2. Monitor and maintain cost budgets
3. Review security scan results regularly
4. Keep documentation updated

This CI/CD setup provides a robust, secure, and automated way to deploy data ingestion pipelines while maintaining proper governance and compliance controls.