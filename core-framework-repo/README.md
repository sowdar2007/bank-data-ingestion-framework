# Bank Data Ingestion Framework - Core Framework Repository

## Overview
This repository contains the core processing logic for the enterprise data ingestion framework. It provides reusable Lambda functions that handle file validation, schema checking, data transformation, and cataloging.

## Architecture Components

### Lambda Functions
- **ingest_file.py**: S3 trigger handler that initiates workflows
- **file_validation.py**: Load assurance and control total validation
- **schema_validation.py**: Schema compliance checking
- **data_transformation.py**: File format conversion to Parquet
- **data_cataloging.py**: AWS Glue catalog management

### Key Features
- **Enterprise Error Handling**: Comprehensive retry logic and failure recovery
- **Observability**: Structured logging with correlation IDs
- **Performance Monitoring**: CloudWatch metrics and custom dashboards
- **Security**: Encrypted data handling and secure access patterns
- **Scalability**: Designed for high-volume data processing

## Data Flow
1. **File Arrival** → S3 trigger activates ingestion
2. **Load Validation** → Control totals and record counts verified
3. **Schema Validation** → Data structure compliance checked
4. **Transformation** → Convert to optimized Parquet format
5. **Cataloging** → Register in Glue for Athena querying

## Configuration
Each pipeline is configured via YAML files stored in the tenant repository:
- Source and destination locations
- Schema definitions
- Business unit tagging
- Processing parameters

## Deployment
Lambda functions are deployed via the Infrastructure repository's CloudFormation stack. This repository provides the source code that gets packaged and deployed.

## Development
- **Language**: Python 3.9+
- **Dependencies**: Managed via requirements.txt
- **Testing**: Unit tests with pytest
- **Linting**: Black, flake8, mypy for code quality

## Monitoring
- **CloudWatch Logs**: Structured logging with JSON format
- **Custom Metrics**: Processing times, success rates, error counts
- **Alarms**: Automatic notifications for failures
- **Dashboards**: Visual monitoring of pipeline health