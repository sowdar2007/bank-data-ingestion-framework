#!/usr/bin/env python3
"""
Bank Data Ingestion Framework - Pipeline Deployment Script
Deploys pipeline configurations to instantiate new data ingestion pipelines.
"""

import argparse
import json
import logging
import os
import sys
from typing import Dict, Any
import boto3
import yaml
from botocore.exceptions import ClientError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# AWS clients
s3 = boto3.client('s3')
cloudformation = boto3.client('cloudformation')


class PipelineDeploymentError(Exception):
    """Custom exception for pipeline deployment errors."""
    pass


def load_pipeline_config(config_file: str) -> Dict[str, Any]:
    """
    Load and validate pipeline configuration from YAML file.
    
    Args:
        config_file: Path to YAML configuration file
        
    Returns:
        Dictionary containing pipeline configuration
        
    Raises:
        PipelineDeploymentError: If configuration is invalid
    """
    try:
        with open(config_file, 'r') as f:
            config = yaml.safe_load(f)
        
        # Validate required fields
        required_fields = [
            'line_of_business',
            'service_domain',
            'crew',
            'squad',
            'configuration_item',
            'source_file_format',
            'schema_file_path',
            'source_s3_path'
        ]
        
        missing_fields = []
        for field in required_fields:
            if field not in config or not config[field]:
                missing_fields.append(field)
        
        if missing_fields:
            raise PipelineDeploymentError(
                f"Missing required fields in configuration: {', '.join(missing_fields)}"
            )
        
        # Validate field values
        valid_formats = ['csv', 'json', 'tsv']
        if config['source_file_format'].lower() not in valid_formats:
            raise PipelineDeploymentError(
                f"Invalid source_file_format: {config['source_file_format']}. "
                f"Must be one of: {', '.join(valid_formats)}"
            )
        
        # Validate S3 paths
        s3_fields = ['schema_file_path', 'source_s3_path']
        for field in s3_fields:
            if not config[field].startswith('s3://'):
                raise PipelineDeploymentError(
                    f"Invalid S3 path for {field}: {config[field]}. Must start with 's3://'"
                )
        
        logger.info(f"Configuration loaded and validated: {config_file}")
        return config
        
    except FileNotFoundError:
        raise PipelineDeploymentError(f"Configuration file not found: {config_file}")
    except yaml.YAMLError as e:
        raise PipelineDeploymentError(f"Invalid YAML in configuration file: {str(e)}")
    except Exception as e:
        raise PipelineDeploymentError(f"Error loading configuration: {str(e)}")


def get_infrastructure_outputs(environment_name: str) -> Dict[str, str]:
    """
    Get outputs from the infrastructure CloudFormation stack.
    
    Args:
        environment_name: Environment name used for infrastructure
        
    Returns:
        Dictionary containing stack outputs
        
    Raises:
        PipelineDeploymentError: If stack outputs cannot be retrieved
    """
    try:
        stack_name = f"{environment_name}-data-ingestion-stack"
        
        response = cloudformation.describe_stacks(StackName=stack_name)
        stacks = response.get('Stacks', [])
        
        if not stacks:
            raise PipelineDeploymentError(f"Infrastructure stack not found: {stack_name}")
        
        stack = stacks[0]
        if stack['StackStatus'] not in ['CREATE_COMPLETE', 'UPDATE_COMPLETE']:
            raise PipelineDeploymentError(
                f"Infrastructure stack is not ready: {stack['StackStatus']}"
            )
        
        outputs = {}
        for output in stack.get('Outputs', []):
            outputs[output['OutputKey']] = output['OutputValue']
        
        required_outputs = [
            f'{environment_name}-config-bucket',
            f'{environment_name}-raw-data-bucket',
            f'{environment_name}-state-machine-arn'
        ]
        
        missing_outputs = []
        for output_key in required_outputs:
            if output_key not in outputs:
                missing_outputs.append(output_key)
        
        if missing_outputs:
            raise PipelineDeploymentError(
                f"Missing required infrastructure outputs: {', '.join(missing_outputs)}"
            )
        
        logger.info(f"Retrieved infrastructure outputs from stack: {stack_name}")
        return outputs
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'ValidationError':
            raise PipelineDeploymentError(
                f"Infrastructure stack does not exist: {stack_name}. "
                "Please deploy the infrastructure first."
            )
        else:
            raise PipelineDeploymentError(f"Error retrieving infrastructure outputs: {error_code}")
    except Exception as e:
        raise PipelineDeploymentError(f"Unexpected error retrieving outputs: {str(e)}")


def upload_configuration_to_s3(config: Dict[str, Any], config_bucket: str, config_key: str):
    """
    Upload pipeline configuration to S3.
    
    Args:
        config: Pipeline configuration dictionary
        config_bucket: S3 bucket for configurations
        config_key: S3 key for the configuration file
        
    Raises:
        PipelineDeploymentError: If upload fails
    """
    try:
        # Convert config to YAML for storage
        config_yaml = yaml.dump(config, default_flow_style=False, sort_keys=True)
        
        s3.put_object(
            Bucket=config_bucket,
            Key=config_key,
            Body=config_yaml.encode('utf-8'),
            ContentType='application/x-yaml',
            Metadata={
                'pipeline-id': f"{config['line_of_business']}_{config['service_domain']}_{config['configuration_item']}",
                'line-of-business': config['line_of_business'],
                'service-domain': config['service_domain'],
                'crew': config['crew'],
                'squad': config['squad'],
                'deployment-timestamp': boto3.session.Session().region_name or 'unknown'
            }
        )
        
        logger.info(f"Configuration uploaded to: s3://{config_bucket}/{config_key}")
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise PipelineDeploymentError(f"Failed to upload configuration to S3: {error_code}")
    except Exception as e:
        raise PipelineDeploymentError(f"Error uploading configuration: {str(e)}")


def validate_schema_file(schema_path: str):
    """
    Validate that the schema file exists and is accessible.
    
    Args:
        schema_path: S3 path to schema file
        
    Raises:
        PipelineDeploymentError: If schema file is not accessible
    """
    try:
        # Parse S3 path
        path_parts = schema_path.replace('s3://', '').split('/', 1)
        bucket = path_parts[0]
        key = path_parts[1] if len(path_parts) > 1 else ''
        
        # Check if file exists
        s3.head_object(Bucket=bucket, Key=key)
        
        # Try to load and validate schema
        response = s3.get_object(Bucket=bucket, Key=key)
        schema_content = response['Body'].read().decode('utf-8')
        
        try:
            schema = json.loads(schema_content)
            logger.info(f"Schema file validated: {schema_path}")
        except json.JSONDecodeError as e:
            raise PipelineDeploymentError(f"Invalid JSON in schema file: {str(e)}")
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'NoSuchKey':
            raise PipelineDeploymentError(f"Schema file not found: {schema_path}")
        elif error_code == 'NoSuchBucket':
            raise PipelineDeploymentError(f"Schema bucket not found: {schema_path}")
        else:
            raise PipelineDeploymentError(f"Error accessing schema file: {error_code}")
    except Exception as e:
        raise PipelineDeploymentError(f"Error validating schema file: {str(e)}")


def create_pipeline_resources(config: Dict[str, Any], infrastructure_outputs: Dict[str, str]):
    """
    Create pipeline-specific resources and configurations.
    
    Args:
        config: Pipeline configuration
        infrastructure_outputs: Infrastructure stack outputs
        
    Raises:
        PipelineDeploymentError: If resources cannot be created
    """
    try:
        # Extract pipeline identifier
        pipeline_id = f"{config['line_of_business']}_{config['service_domain']}_{config['configuration_item']}"
        
        # Create configuration file name
        config_filename = f"{pipeline_id}_config.yaml"
        config_key = f"config/{config_filename}"
        
        # Get configuration bucket from outputs
        config_bucket_output = None
        for key, value in infrastructure_outputs.items():
            if 'config-bucket' in key:
                config_bucket_output = value
                break
        
        if not config_bucket_output:
            raise PipelineDeploymentError("Configuration bucket not found in infrastructure outputs")
        
        # Validate schema file exists
        validate_schema_file(config['schema_file_path'])
        
        # Upload pipeline configuration
        upload_configuration_to_s3(config, config_bucket_output, config_key)
        
        # Create pipeline-specific tags for cost allocation
        pipeline_tags = {
            'Pipeline': pipeline_id,
            'LineOfBusiness': config['line_of_business'],
            'ServiceDomain': config['service_domain'],
            'Crew': config['crew'],
            'Squad': config['squad'],
            'ConfigurationItem': config['configuration_item'],
            'Framework': 'data-ingestion-v1',
            'CostCenter': config.get('cost_allocation', {}).get('cost_center', 'unknown'),
            'ChargeBackCode': config.get('cost_allocation', {}).get('charge_back_code', 'unknown')
        }
        
        logger.info(f"Pipeline resources created for: {pipeline_id}")
        return {
            'pipeline_id': pipeline_id,
            'config_location': f"s3://{config_bucket_output}/{config_key}",
            'tags': pipeline_tags
        }
        
    except Exception as e:
        raise PipelineDeploymentError(f"Error creating pipeline resources: {str(e)}")


def print_deployment_summary(config: Dict[str, Any], pipeline_info: Dict[str, Any], infrastructure_outputs: Dict[str, str]):
    """
    Print deployment summary information.
    
    Args:
        config: Pipeline configuration
        pipeline_info: Pipeline deployment information
        infrastructure_outputs: Infrastructure outputs
    """
    print("\n" + "="*80)
    print("PIPELINE DEPLOYMENT SUMMARY")
    print("="*80)
    
    print(f"\nPipeline ID: {pipeline_info['pipeline_id']}")
    print(f"Configuration: {pipeline_info['config_location']}")
    
    print(f"\nBusiness Information:")
    print(f"  Line of Business: {config['line_of_business']}")
    print(f"  Service Domain: {config['service_domain']}")
    print(f"  Crew: {config['crew']}")
    print(f"  Squad: {config['squad']}")
    print(f"  Configuration Item: {config['configuration_item']}")
    
    print(f"\nData Specification:")
    print(f"  Source Format: {config['source_file_format']}")
    print(f"  Source Path: {config['source_s3_path']}")
    print(f"  Schema Path: {config['schema_file_path']}")
    
    print(f"\nInfrastructure:")
    raw_bucket = None
    state_machine = None
    for key, value in infrastructure_outputs.items():
        if 'raw-data-bucket' in key:
            raw_bucket = value
        elif 'state-machine-arn' in key:
            state_machine = value
    
    if raw_bucket:
        print(f"  Raw Data Bucket: {raw_bucket}")
    if state_machine:
        print(f"  State Machine: {state_machine}")
    
    print(f"\nNext Steps:")
    print(f"  1. Upload data files to: {config['source_s3_path']}")
    print(f"  2. Monitor processing in AWS Step Functions console")
    print(f"  3. Query processed data using Amazon Athena")
    print(f"  4. Set up monitoring and alerting as needed")
    
    print("\n" + "="*80)


def main():
    """Main deployment function."""
    parser = argparse.ArgumentParser(
        description='Deploy a new data ingestion pipeline',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python deploy_pipeline.py sample_pipeline.yaml --environment dev-myname
  python deploy_pipeline.py config/my_pipeline.yaml --environment prod
        """
    )
    
    parser.add_argument(
        'config_file',
        help='Path to pipeline configuration YAML file'
    )
    
    parser.add_argument(
        '--environment',
        required=True,
        help='Environment name (must match infrastructure deployment)'
    )
    
    parser.add_argument(
        '--validate-only',
        action='store_true',
        help='Only validate configuration without deploying'
    )
    
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    try:
        # Load and validate configuration
        logger.info("Loading pipeline configuration...")
        config = load_pipeline_config(args.config_file)
        
        if args.validate_only:
            print("✅ Configuration validation passed")
            return 0
        
        # Get infrastructure information
        logger.info("Retrieving infrastructure information...")
        infrastructure_outputs = get_infrastructure_outputs(args.environment)
        
        # Create pipeline resources
        logger.info("Creating pipeline resources...")
        pipeline_info = create_pipeline_resources(config, infrastructure_outputs)
        
        # Print deployment summary
        print_deployment_summary(config, pipeline_info, infrastructure_outputs)
        
        logger.info("Pipeline deployment completed successfully")
        return 0
        
    except PipelineDeploymentError as e:
        logger.error(f"Deployment failed: {str(e)}")
        return 1
    except KeyboardInterrupt:
        logger.info("Deployment cancelled by user")
        return 1
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        return 1


if __name__ == '__main__':
    sys.exit(main())