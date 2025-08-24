#!/bin/bash

# Bank Data Ingestion Framework - Deployment Script
# Usage: ./deploy.sh <environment-name>
# Example: ./deploy.sh dev-myname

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
TEMPLATE_FILE="cloudformation/main-stack.yaml"
REGION=${AWS_DEFAULT_REGION:-us-east-1}

# Validate environment name format
if [[ ! $ENVIRONMENT_NAME =~ ^[a-z0-9-]+$ ]]; then
    print_error "Environment name must contain only lowercase letters, numbers, and hyphens"
    exit 1
fi

print_status "Starting deployment of Bank Data Ingestion Framework"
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
    print_error "Please run 'aws configure' or set up your credentials."
    exit 1
fi

# Check if CloudFormation template exists
if [ ! -f "$TEMPLATE_FILE" ]; then
    print_error "CloudFormation template not found: $TEMPLATE_FILE"
    exit 1
fi

# Validate CloudFormation template
print_status "Validating CloudFormation template..."
if aws cloudformation validate-template --template-body file://$TEMPLATE_FILE > /dev/null; then
    print_success "CloudFormation template validation passed"
else
    print_error "CloudFormation template validation failed"
    exit 1
fi

# Check if stack already exists
if aws cloudformation describe-stacks --stack-name $STACK_NAME &> /dev/null; then
    print_warning "Stack $STACK_NAME already exists. Updating..."
    
    # Update existing stack
    print_status "Updating CloudFormation stack..."
    UPDATE_OUTPUT=$(aws cloudformation update-stack \
        --stack-name $STACK_NAME \
        --template-body file://$TEMPLATE_FILE \
        --parameters ParameterKey=EnvironmentName,ParameterValue=$ENVIRONMENT_NAME \
        --capabilities CAPABILITY_NAMED_IAM \
        --output text 2>&1) || true
    
    if echo "$UPDATE_OUTPUT" | grep -q "No updates are to be performed"; then
        print_success "No updates required - stack is already up to date"
    elif echo "$UPDATE_OUTPUT" | grep -q "StackId"; then
        print_status "Update initiated. Waiting for completion..."
        
        # Wait for update to complete
        if aws cloudformation wait stack-update-complete --stack-name $STACK_NAME; then
            print_success "Stack update completed successfully"
        else
            print_error "Stack update failed"
            exit 1
        fi
    else
        print_error "Stack update failed: $UPDATE_OUTPUT"
        exit 1
    fi
else
    # Create new stack
    print_status "Creating CloudFormation stack..."
    aws cloudformation create-stack \
        --stack-name $STACK_NAME \
        --template-body file://$TEMPLATE_FILE \
        --parameters ParameterKey=EnvironmentName,ParameterValue=$ENVIRONMENT_NAME \
        --capabilities CAPABILITY_NAMED_IAM \
        --on-failure ROLLBACK
    
    print_status "Waiting for stack creation to complete..."
    
    # Wait for stack creation to complete
    if aws cloudformation wait stack-create-complete --stack-name $STACK_NAME; then
        print_success "Stack creation completed successfully"
    else
        print_error "Stack creation failed"
        
        # Get stack events for debugging
        print_status "Stack events (last 10):"
        aws cloudformation describe-stack-events --stack-name $STACK_NAME \
            --query 'StackEvents[0:9].[Timestamp,LogicalResourceId,ResourceStatus,ResourceStatusReason]' \
            --output table
        exit 1
    fi
fi

# Get stack outputs
print_status "Retrieving stack outputs..."
OUTPUTS=$(aws cloudformation describe-stacks --stack-name $STACK_NAME \
    --query 'Stacks[0].Outputs' --output table)

if [ $? -eq 0 ]; then
    print_success "Deployment completed successfully!"
    echo ""
    echo "Stack Outputs:"
    echo "$OUTPUTS"
    echo ""
    print_status "Next Steps:"
    echo "1. Deploy the Core Framework Lambda functions"
    echo "2. Configure your first data ingestion pipeline"
    echo "3. Upload sample data to test the framework"
    echo ""
    print_success "Framework is ready for use!"
else
    print_warning "Deployment completed but couldn't retrieve outputs"
fi

# Save deployment info
DEPLOYMENT_INFO_FILE="deployment-info-${ENVIRONMENT_NAME}.txt"
cat > $DEPLOYMENT_INFO_FILE << EOF
Bank Data Ingestion Framework Deployment Information
====================================================

Environment: $ENVIRONMENT_NAME
Stack Name: $STACK_NAME
Region: $REGION
Deployed At: $(date)
Deployed By: $(aws sts get-caller-identity --query 'Arn' --output text)

Resources Created:
- S3 Buckets for data lifecycle management
- Lambda functions for processing
- Step Functions for orchestration
- IAM roles with least privilege access
- Glue database for data catalog
- CloudWatch log groups for monitoring

To tear down this deployment:
./destroy.sh $ENVIRONMENT_NAME

EOF

print_success "Deployment information saved to: $DEPLOYMENT_INFO_FILE"