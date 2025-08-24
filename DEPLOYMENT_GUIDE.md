# Bank Data Ingestion Framework - Complete Deployment Guide

## 🎯 **Overview**

This guide provides step-by-step instructions for deploying the complete enterprise data ingestion framework. The deployment process is designed to be simple, secure, and repeatable across environments.

## 📋 **Prerequisites Checklist**

Before starting, ensure you have:

- [ ] **AWS Account** with admin permissions
- [ ] **AWS CLI** installed and configured (`aws configure`)
- [ ] **Python 3.9+** installed
- [ ] **Git** installed  
- [ ] **Bash shell** (Git Bash for Windows users)
- [ ] **Sufficient AWS limits** (check service quotas)

### **Verify Prerequisites**

```bash
# Check AWS CLI
aws --version
aws sts get-caller-identity

# Check Python
python --version
pip --version

# Check Git
git --version

# Check bash
bash --version
```

## 🚀 **Phase 1: Infrastructure Deployment (5-10 minutes)**

### **Step 1: Clone and Setup Infrastructure**

```bash
# Navigate to your workspace
cd /path/to/your/workspace

# Clone or download the infrastructure repository
# (In production, this would be from your Git repository)
cd bank-data-ingestion-framework/infrastructure-repo

# Make deployment scripts executable
chmod +x deploy.sh destroy.sh
```

### **Step 2: Deploy AWS Infrastructure**

```bash
# Deploy with your environment name
./deploy.sh dev-yourname

# Example environments:
# ./deploy.sh dev-john
# ./deploy.sh test-team1  
# ./deploy.sh prod-retail
```

**What gets created:**
- ✅ S3 buckets (raw, validated, processed, config)
- ✅ Lambda functions (ingestion, validation, transformation, cataloging)
- ✅ Step Functions state machine
- ✅ IAM roles and policies
- ✅ Glue database
- ✅ CloudWatch log groups

### **Step 3: Verify Infrastructure Deployment**

```bash
# Check CloudFormation stack status
aws cloudformation describe-stacks --stack-name dev-yourname-data-ingestion-stack

# List created S3 buckets
aws s3 ls | grep "dev-yourname-data-ingestion"

# Check Step Functions
aws stepfunctions list-state-machines --query 'stateMachines[?contains(name, `dev-yourname`)]'
```

Expected output should show `CREATE_COMPLETE` status and list all resources.

## 📝 **Phase 2: Core Framework Setup (2-3 minutes)**

### **Step 1: Package Lambda Functions**

The Core Framework Lambda functions need to be packaged and deployed. Since they're referenced in the CloudFormation template, this happens automatically during infrastructure deployment with placeholder code.

For production deployment:

```bash
cd ../core-framework-repo

# Install dependencies
pip install -r requirements.txt

# Package each Lambda function
mkdir -p dist
cd src

# Package ingestion function
zip -r ../dist/ingest_file.zip ingest_file.py
zip -r ../dist/file_validation.zip file_validation.py  
zip -r ../dist/schema_validation.zip schema_validation.py
zip -r ../dist/data_transformation.zip data_transformation.py
zip -r ../dist/data_cataloging.zip data_cataloging.py

# Update Lambda functions with actual code
aws lambda update-function-code --function-name dev-yourname-file-ingestion-trigger --zip-file fileb://../dist/ingest_file.zip
aws lambda update-function-code --function-name dev-yourname-file-validation --zip-file fileb://../dist/file_validation.zip
aws lambda update-function-code --function-name dev-yourname-schema-validation --zip-file fileb://../dist/schema_validation.zip
aws lambda update-function-code --function-name dev-yourname-data-transformation --zip-file fileb://../dist/data_transformation.zip
aws lambda update-function-code --function-name dev-yourname-data-cataloging --zip-file fileb://../dist/data_cataloging.zip
```

### **Step 2: Install Dependencies in Lambda Layers (Optional)**

For production, create Lambda layers for shared dependencies:

```bash
# Create dependencies layer
mkdir -p layer/python
pip install -r requirements.txt -t layer/python/
cd layer && zip -r ../dependencies-layer.zip . && cd ..

# Create the layer
aws lambda publish-layer-version \
    --layer-name dev-yourname-data-ingestion-deps \
    --zip-file fileb://dependencies-layer.zip \
    --compatible-runtimes python3.9
```

## 🔧 **Phase 3: Pipeline Configuration (3-5 minutes)**

### **Step 1: Configure Your First Pipeline**

```bash
cd ../tenant-repo

# Copy and customize the sample configuration
cp sample_pipeline.yaml my_first_pipeline.yaml

# Edit the configuration file
# Update the following fields to match your requirements:
# - line_of_business
# - service_domain  
# - crew and squad
# - configuration_item
# - source_s3_path (where your data files will be uploaded)
```

### **Step 2: Upload Schema Definition**

```bash
# Upload the schema file to the config bucket
aws s3 cp schemas/customer_transactions.json s3://dev-yourname-data-ingestion-config/schemas/

# Verify upload
aws s3 ls s3://dev-yourname-data-ingestion-config/schemas/
```

### **Step 3: Deploy Pipeline Configuration**

```bash
# Install pipeline deployment dependencies
pip install boto3 pyyaml

# Deploy your pipeline
python deploy_pipeline.py my_first_pipeline.yaml --environment dev-yourname

# Validate configuration only (optional)
python deploy_pipeline.py my_first_pipeline.yaml --environment dev-yourname --validate-only
```

## 🧪 **Phase 4: Testing (5-10 minutes)**

### **Step 1: Upload Test Data**

```bash
# Upload the sample data file
aws s3 cp examples/sample_data.csv s3://dev-yourname-data-ingestion-raw/retail/transactions/

# Verify upload
aws s3 ls s3://dev-yourname-data-ingestion-raw/retail/transactions/
```

### **Step 2: Monitor Processing**

```bash
# Check Step Functions execution
aws stepfunctions list-executions \
    --state-machine-arn "arn:aws:states:REGION:ACCOUNT:stateMachine:dev-yourname-data-ingestion-workflow" \
    --max-results 5

# Monitor Lambda logs
aws logs tail /aws/lambda/dev-yourname-file-ingestion-trigger --follow

# Check processing progress in AWS Console:
# 1. Step Functions → State machines → dev-yourname-data-ingestion-workflow
# 2. Lambda → Functions → (check each function's logs)
# 3. S3 → Buckets → (check validated and processed buckets)
```

### **Step 3: Verify Data Processing**

```bash
# Check if data was processed
aws s3 ls s3://dev-yourname-data-ingestion-validated/ --recursive
aws s3 ls s3://dev-yourname-data-ingestion-processed/ --recursive

# Check Glue catalog
aws glue get-tables --database-name dev_yourname_data_ingestion_db
```

### **Step 4: Query with Athena**

1. Open AWS Athena console
2. Select database: `dev_yourname_data_ingestion_db`
3. Run test query:

```sql
-- Check if table was created
SHOW TABLES;

-- Query sample data
SELECT * FROM retail_bank_consumer_finance_customer_transactions LIMIT 10;

-- Check record count
SELECT COUNT(*) as total_records 
FROM retail_bank_consumer_finance_customer_transactions;
```

## 🔍 **Phase 5: Validation & Monitoring (Ongoing)**

### **Health Checks**

```bash
# Check all Lambda functions are healthy
aws lambda list-functions --query 'Functions[?contains(FunctionName, `dev-yourname`)].{Name:FunctionName,Status:State}'

# Check Step Functions executions
aws stepfunctions list-executions \
    --state-machine-arn "arn:aws:states:REGION:ACCOUNT:stateMachine:dev-yourname-data-ingestion-workflow" \
    --status-filter SUCCEEDED \
    --max-results 10

# Check S3 bucket sizes
aws s3 ls s3://dev-yourname-data-ingestion-raw --recursive --human-readable --summarize
aws s3 ls s3://dev-yourname-data-ingestion-processed --recursive --human-readable --summarize
```

### **Setup Monitoring Dashboards**

1. **CloudWatch Dashboard:**
   - Navigate to CloudWatch → Dashboards
   - Create custom dashboard for your environment
   - Add widgets for Lambda metrics, Step Functions, and S3

2. **Cost Monitoring:**
   - Use AWS Cost Explorer
   - Filter by tags: Environment = dev-yourname
   - Set up budget alerts

## 🚨 **Troubleshooting Common Issues**

### **Issue: "Stack already exists" during deployment**

```bash
# Check stack status
aws cloudformation describe-stacks --stack-name dev-yourname-data-ingestion-stack

# If UPDATE_ROLLBACK_COMPLETE, delete and redeploy
aws cloudformation delete-stack --stack-name dev-yourname-data-ingestion-stack
aws cloudformation wait stack-delete-complete --stack-name dev-yourname-data-ingestion-stack
./deploy.sh dev-yourname
```

### **Issue: Lambda function timeout**

```bash
# Check Lambda configuration
aws lambda get-function-configuration --function-name dev-yourname-file-validation

# Update timeout if needed
aws lambda update-function-configuration \
    --function-name dev-yourname-file-validation \
    --timeout 900
```

### **Issue: Permission denied errors**

```bash
# Check IAM role permissions
aws iam get-role-policy --role-name dev-yourname-lambda-execution-role --policy-name DataIngestionPolicy

# Check if role can be assumed
aws sts assume-role --role-arn arn:aws:iam::ACCOUNT:role/dev-yourname-lambda-execution-role --role-session-name test
```

### **Issue: Schema validation failures**

```bash
# Validate schema file format
aws s3 cp s3://dev-yourname-data-ingestion-config/schemas/customer_transactions.json - | python -m json.tool

# Check data format matches schema
head -5 examples/sample_data.csv
```

## 🧹 **Cleanup (For Testing)**

```bash
# Clean up all resources
cd infrastructure-repo
./destroy.sh dev-yourname

# Verify cleanup
aws cloudformation list-stacks --stack-status-filter DELETE_COMPLETE --query 'StackSummaries[?contains(StackName, `dev-yourname`)]'
```

## 📞 **Getting Support**

If you encounter issues:

1. **Check logs**: CloudWatch Logs for each Lambda function
2. **Review documentation**: README files in each repository
3. **Validate configuration**: Use `--validate-only` flag
4. **Test incrementally**: Start with sample data before production data

## 🎉 **Success Criteria**

Your deployment is successful when:

- [ ] All CloudFormation stacks show `CREATE_COMPLETE`
- [ ] Sample data processes without errors
- [ ] Data appears in processed S3 bucket as Parquet files
- [ ] Glue table is created and queryable in Athena
- [ ] CloudWatch logs show successful processing steps

**Congratulations! Your enterprise data ingestion framework is now ready for production use! 🚀**