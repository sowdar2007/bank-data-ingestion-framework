#!/bin/bash

# Bank Data Ingestion Framework - Destruction Script
# Usage: ./destroy.sh <environment-name>
# Example: ./destroy.sh dev-myname

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if environment name is provided
if [ $# -eq 0 ]; then
    print_error "Environment name is required!"
    echo "Usage: $0 <environment-name>"
    echo "Example: $0 dev-myname"
    exit 1
fi

ENVIRONMENT_NAME=$1
STACK_NAME="${ENVIRONMENT_NAME}-data-ingestion-stack"
REGION=${AWS_DEFAULT_REGION:-us-east-1}

print_warning "This will PERMANENTLY DELETE all resources for environment: $ENVIRONMENT_NAME"
print_warning "Including all data in S3 buckets, Lambda functions, and configurations"
echo ""
read -p "Are you sure you want to continue? (yes/no): " CONFIRM

if [ "$CONFIRM" != "yes" ]; then
    print_status "Destruction cancelled by user"
    exit 0
fi

print_status "Starting destruction of Bank Data Ingestion Framework"
print_status "Environment: $ENVIRONMENT_NAME"
print_status "Stack Name: $STACK_NAME"
print_status "Region: $REGION"

# Check if AWS CLI is installed and configured
if ! command -v aws &> /dev/null; then
    print_error "AWS CLI is not installed. Please install it first."
    exit 1
fi

# Check if user is authenticated
if ! aws sts get-caller-identity &> /dev/null; then
    print_error "AWS CLI is not configured or you're not authenticated."
    exit 1
fi

# Check if stack exists
if ! aws cloudformation describe-stacks --stack-name $STACK_NAME &> /dev/null; then
    print_warning "Stack $STACK_NAME does not exist. Nothing to destroy."
    exit 0
fi

# Get bucket names before deletion for cleanup
print_status "Retrieving bucket names for cleanup..."
BUCKETS=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
    --query 'Stacks[0].Outputs[?OutputKey==`RawDataBucketName` || OutputKey==`ValidatedDataBucketName` || OutputKey==`ProcessedDataBucketName` || OutputKey==`ConfigurationBucketName`].OutputValue' \
    --output text 2>/dev/null || echo "")

# Empty S3 buckets before deletion (CloudFormation can't delete non-empty buckets)
if [ ! -z "$BUCKETS" ]; then
    print_status "Emptying S3 buckets before deletion..."
    for BUCKET in $BUCKETS; do
        if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
            print_status "Emptying bucket: $BUCKET"
            
            # Delete all object versions
            aws s3api delete-objects --bucket "$BUCKET" \
                --delete "$(aws s3api list-object-versions --bucket "$BUCKET" \
                --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}' \
                --output json)" 2>/dev/null || true
            
            # Delete all delete markers
            aws s3api delete-objects --bucket "$BUCKET" \
                --delete "$(aws s3api list-object-versions --bucket "$BUCKET" \
                --query '{Objects: DeleteMarkers[].{Key:Key,VersionId:VersionId}}' \
                --output json)" 2>/dev/null || true
            
            print_success "Bucket $BUCKET emptied"
        fi
    done
fi

# Delete CloudFormation stack
print_status "Deleting CloudFormation stack..."
aws cloudformation delete-stack --stack-name $STACK_NAME

print_status "Waiting for stack deletion to complete..."
if aws cloudformation wait stack-delete-complete --stack-name $STACK_NAME; then
    print_success "Stack deletion completed successfully"
else
    print_error "Stack deletion failed or timed out"
    
    # Get stack events for debugging
    print_status "Stack events (last 10):"
    aws cloudformation describe-stack-events --stack-name $STACK_NAME \
        --query 'StackEvents[0:9].[Timestamp,LogicalResourceId,ResourceStatus,ResourceStatusReason]' \
        --output table 2>/dev/null || echo "Could not retrieve stack events"
    exit 1
fi

# Clean up any remaining resources that might not have been deleted
print_status "Performing additional cleanup..."

# Remove any remaining Glue tables
GLUE_DB="${ENVIRONMENT_NAME}_data_ingestion_db"
print_status "Cleaning up Glue database: $GLUE_DB"
TABLES=$(aws glue get-tables --database-name "$GLUE_DB" --query 'TableList[].Name' --output text 2>/dev/null || echo "")
if [ ! -z "$TABLES" ]; then
    for TABLE in $TABLES; do
        print_status "Deleting Glue table: $TABLE"
        aws glue delete-table --database-name "$GLUE_DB" --name "$TABLE" 2>/dev/null || true
    done
fi

# Delete Glue database
aws glue delete-database --name "$GLUE_DB" 2>/dev/null || true

# Remove deployment info file
DEPLOYMENT_INFO_FILE="deployment-info-${ENVIRONMENT_NAME}.txt"
if [ -f "$DEPLOYMENT_INFO_FILE" ]; then
    rm "$DEPLOYMENT_INFO_FILE"
    print_status "Removed deployment info file: $DEPLOYMENT_INFO_FILE"
fi

print_success "Destruction completed successfully!"
print_status "All resources for environment '$ENVIRONMENT_NAME' have been deleted"
echo ""
print_warning "Note: Some AWS services may have eventual consistency delays"
print_warning "It may take a few minutes for all resources to be completely removed"