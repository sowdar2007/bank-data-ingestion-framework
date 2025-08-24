"""
Bank Data Ingestion Framework - File Ingestion Trigger
Handles S3 file arrival events and initiates Step Functions workflows.
"""

import json
import os
import uuid
import logging
from datetime import datetime
from typing import Dict, Any, List
import boto3
from botocore.exceptions import ClientError

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# AWS clients
stepfunctions = boto3.client('stepfunctions')
s3 = boto3.client('s3')

# Environment variables
STATE_MACHINE_ARN = os.environ.get('STATE_MACHINE_ARN')
CONFIG_BUCKET = os.environ.get('CONFIG_BUCKET')
ENVIRONMENT_NAME = os.environ.get('ENVIRONMENT_NAME')


class IngestionError(Exception):
    """Custom exception for ingestion errors."""
    pass


def get_pipeline_config(config_path: str) -> Dict[str, Any]:
    """
    Retrieve pipeline configuration from S3.
    
    Args:
        config_path: S3 path to the configuration YAML file
        
    Returns:
        Dictionary containing pipeline configuration
        
    Raises:
        IngestionError: If configuration cannot be retrieved or parsed
    """
    try:
        # Extract bucket and key from S3 path
        if not config_path.startswith('s3://'):
            raise IngestionError(f"Invalid S3 path format: {config_path}")
        
        path_parts = config_path.replace('s3://', '').split('/', 1)
        bucket = path_parts[0]
        key = path_parts[1] if len(path_parts) > 1 else ''
        
        response = s3.get_object(Bucket=bucket, Key=key)
        config_content = response['Body'].read().decode('utf-8')
        
        # Parse YAML configuration
        import yaml
        config = yaml.safe_load(config_content)
        
        # Validate required fields
        required_fields = [
            'line_of_business', 'service_domain', 'crew', 'squad',
            'configuration_item', 'source_file_format', 'schema_file_path'
        ]
        
        for field in required_fields:
            if field not in config:
                raise IngestionError(f"Missing required field in configuration: {field}")
        
        return config
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise IngestionError(f"Failed to retrieve configuration from {config_path}: {error_code}")
    except yaml.YAMLError as e:
        raise IngestionError(f"Failed to parse YAML configuration: {str(e)}")
    except Exception as e:
        raise IngestionError(f"Unexpected error retrieving configuration: {str(e)}")


def create_execution_context(s3_event: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Create execution context for the Step Functions workflow.
    
    Args:
        s3_event: S3 event record
        config: Pipeline configuration
        
    Returns:
        Dictionary containing execution context
    """
    # Generate unique execution ID
    execution_id = str(uuid.uuid4())
    
    # Extract S3 information
    bucket = s3_event['s3']['bucket']['name']
    key = s3_event['s3']['object']['key']
    
    # Create comprehensive execution context
    context = {
        'execution_id': execution_id,
        'timestamp': datetime.utcnow().isoformat(),
        'environment': ENVIRONMENT_NAME,
        
        # Source file information
        'source': {
            'bucket': bucket,
            'key': key,
            'size': s3_event['s3']['object'].get('size', 0),
            'etag': s3_event['s3']['object'].get('eTag', ''),
        },
        
        # Pipeline configuration
        'pipeline': {
            'line_of_business': config['line_of_business'],
            'service_domain': config['service_domain'],
            'crew': config['crew'],
            'squad': config['squad'],
            'configuration_item': config['configuration_item'],
            'source_file_format': config['source_file_format'],
            'schema_file_path': config['schema_file_path'],
        },
        
        # Processing configuration
        'processing': {
            'validated_bucket': f"{ENVIRONMENT_NAME}-data-ingestion-validated",
            'processed_bucket': f"{ENVIRONMENT_NAME}-data-ingestion-processed",
            'glue_database': f"{ENVIRONMENT_NAME}_data_ingestion_db",
        },
        
        # Metadata for tracking
        'metadata': {
            'created_by': 'data-ingestion-framework',
            'version': '1.0.0',
            'correlation_id': execution_id,
        }
    }
    
    return context


def start_step_functions_execution(context: Dict[str, Any]) -> str:
    """
    Start Step Functions state machine execution.
    
    Args:
        context: Execution context
        
    Returns:
        Execution ARN
        
    Raises:
        IngestionError: If execution cannot be started
    """
    try:
        execution_name = f"ingestion-{context['execution_id']}"
        
        response = stepfunctions.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            name=execution_name,
            input=json.dumps(context)
        )
        
        execution_arn = response['executionArn']
        
        logger.info(
            "Step Functions execution started",
            extra={
                'execution_id': context['execution_id'],
                'execution_arn': execution_arn,
                'source_file': f"s3://{context['source']['bucket']}/{context['source']['key']}",
                'line_of_business': context['pipeline']['line_of_business'],
                'service_domain': context['pipeline']['service_domain']
            }
        )
        
        return execution_arn
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise IngestionError(f"Failed to start Step Functions execution: {error_code}")
    except Exception as e:
        raise IngestionError(f"Unexpected error starting execution: {str(e)}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for S3 file arrival events.
    
    Args:
        event: S3 event from Lambda trigger
        context: Lambda context object
        
    Returns:
        Response dictionary with processing results
    """
    try:
        logger.info(f"Processing S3 event: {json.dumps(event)}")
        
        # Process each S3 record
        results = []
        
        for record in event.get('Records', []):
            try:
                # Extract S3 event information
                s3_event = record['s3']
                bucket = s3_event['bucket']['name']
                key = s3_event['object']['key']
                
                logger.info(f"Processing file: s3://{bucket}/{key}")
                
                # Skip non-data files (e.g., configuration files, logs)
                if key.startswith('config/') or key.startswith('logs/') or key.endswith('.log'):
                    logger.info(f"Skipping non-data file: {key}")
                    continue
                
                # Determine configuration file path based on file location
                # Convention: config files in config/ directory with same prefix
                config_key = f"config/{key.split('/')[-1].split('.')[0]}_config.yaml"
                config_path = f"s3://{CONFIG_BUCKET}/{config_key}"
                
                # Retrieve pipeline configuration
                pipeline_config = get_pipeline_config(config_path)
                
                # Create execution context
                execution_context = create_execution_context(s3_event, pipeline_config)
                
                # Start Step Functions workflow
                execution_arn = start_step_functions_execution(execution_context)
                
                results.append({
                    'file': f"s3://{bucket}/{key}",
                    'execution_id': execution_context['execution_id'],
                    'execution_arn': execution_arn,
                    'status': 'started'
                })
                
            except IngestionError as e:
                logger.error(
                    f"Ingestion error processing {record.get('s3', {}).get('object', {}).get('key', 'unknown')}: {str(e)}"
                )
                results.append({
                    'file': f"s3://{record.get('s3', {}).get('bucket', {}).get('name', 'unknown')}/{record.get('s3', {}).get('object', {}).get('key', 'unknown')}",
                    'status': 'error',
                    'error': str(e)
                })
            except Exception as e:
                logger.error(
                    f"Unexpected error processing {record.get('s3', {}).get('object', {}).get('key', 'unknown')}: {str(e)}"
                )
                results.append({
                    'file': f"s3://{record.get('s3', {}).get('bucket', {}).get('name', 'unknown')}/{record.get('s3', {}).get('object', {}).get('key', 'unknown')}",
                    'status': 'error',
                    'error': f"Unexpected error: {str(e)}"
                })
        
        # Return processing results
        response = {
            'statusCode': 200,
            'body': {
                'message': f"Processed {len(event.get('Records', []))} file(s)",
                'results': results,
                'environment': ENVIRONMENT_NAME
            }
        }
        
        logger.info(f"File ingestion completed: {json.dumps(response)}")
        return response
        
    except Exception as e:
        logger.error(f"Critical error in lambda_handler: {str(e)}")
        return {
            'statusCode': 500,
            'body': {
                'message': 'Internal server error',
                'error': str(e)
            }
        }