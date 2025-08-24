# Bank Data Ingestion Framework - Tenant Repository

## Overview
This repository contains pipeline-specific configurations and triggers for the data ingestion framework. Each business unit can define their own data ingestion pipelines using standardized YAML configurations.

## Configuration Schema
Every pipeline must define:

### Mandatory Fields
- **line_of_business**: Business line (e.g., retail_bank, business_bank)
- **service_domain**: Service domain (e.g., consumer_finance, corporate_cards)
- **crew**: Development crew responsible for the pipeline
- **squad**: Development squad within the crew
- **configuration_item**: Configuration item identifier for tracking

### Data Specification
- **source_file_format**: Format of source files (csv, json, tsv)
- **schema_file_path**: S3 path to schema definition file
- **source_s3_path**: S3 path where source files arrive

### Optional Fields
- **description**: Pipeline description
- **data_retention_days**: Data retention period
- **notification_email**: Email for pipeline notifications
- **processing_schedule**: Cron expression for scheduled processing

## Pipeline Templates
- `sample_pipeline.yaml`: Complete example configuration
- `retail_banking_example.yaml`: Retail banking specific example
- `corporate_cards_example.yaml`: Corporate cards specific example

## Schema Definitions
- `schemas/`: Directory containing JSON and Avro schema files
- Schema files define the expected structure of incoming data

## Deployment Script
- `deploy_pipeline.py`: Script to instantiate a new pipeline
- Reads YAML configuration and calls the core framework

## Cost Allocation
Each pipeline instance creates dedicated resources for:
- Step Function executions tagged by business unit
- Lambda function aliases for cost tracking
- S3 prefixes for storage cost allocation
- CloudWatch log groups with business unit tags

## Usage

### 1. Create Pipeline Configuration
```yaml
# my_pipeline.yaml
line_of_business: "retail_bank"
service_domain: "consumer_finance"
crew: "data_engineering"
squad: "ingestion_team"
configuration_item: "customer_transactions"
source_file_format: "csv"
schema_file_path: "s3://config-bucket/schemas/customer_transactions.json"
source_s3_path: "s3://raw-bucket/retail/transactions/"
```

### 2. Deploy Pipeline
```bash
python deploy_pipeline.py my_pipeline.yaml
```

### 3. Upload Data
Upload files to the configured `source_s3_path` to trigger processing.

## Monitoring
- Each pipeline creates custom CloudWatch dashboards
- Costs are tracked by business unit tags
- SLA monitoring with automated alerts