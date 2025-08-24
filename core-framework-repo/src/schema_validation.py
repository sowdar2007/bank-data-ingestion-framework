"""
Bank Data Ingestion Framework - Schema Validation
Validates file schema against provided JSON or Avro schema definitions.
"""

import json
import os
import logging
from typing import Dict, Any, List
import boto3
import pandas as pd
from jsonschema import validate, ValidationError as JsonSchemaValidationError
from botocore.exceptions import ClientError

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# AWS clients
s3 = boto3.client('s3')

# Environment variables
ENVIRONMENT_NAME = os.environ.get('ENVIRONMENT_NAME')


class SchemaValidationError(Exception):
    """Custom exception for schema validation errors."""
    pass


def load_schema_from_s3(schema_path: str) -> Dict[str, Any]:
    """
    Load schema definition from S3.
    
    Args:
        schema_path: S3 path to schema file (JSON or Avro)
        
    Returns:
        Dictionary containing schema definition
        
    Raises:
        SchemaValidationError: If schema cannot be loaded
    """
    try:
        # Parse S3 path
        if not schema_path.startswith('s3://'):
            raise SchemaValidationError(f"Invalid S3 path format: {schema_path}")
        
        path_parts = schema_path.replace('s3://', '').split('/', 1)
        bucket = path_parts[0]
        key = path_parts[1] if len(path_parts) > 1 else ''
        
        response = s3.get_object(Bucket=bucket, Key=key)
        schema_content = response['Body'].read().decode('utf-8')
        
        # Parse schema based on file extension
        if schema_path.endswith('.json'):
            schema = json.loads(schema_content)
        elif schema_path.endswith('.avsc'):
            # Avro schema (JSON format)
            schema = json.loads(schema_content)
        else:
            # Default to JSON
            schema = json.loads(schema_content)
        
        logger.info(f"Schema loaded successfully from: {schema_path}")
        return schema
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise SchemaValidationError(f"Failed to load schema from {schema_path}: {error_code}")
    except json.JSONDecodeError as e:
        raise SchemaValidationError(f"Failed to parse schema JSON: {str(e)}")
    except Exception as e:
        raise SchemaValidationError(f"Unexpected error loading schema: {str(e)}")


def load_data_from_validated_bucket(bucket: str, key: str, file_format: str) -> pd.DataFrame:
    """
    Load data from validated S3 bucket.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        file_format: File format (csv, json, tsv)
        
    Returns:
        pandas DataFrame containing file data
        
    Raises:
        SchemaValidationError: If file cannot be read
    """
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        
        if file_format.lower() == 'csv':
            df = pd.read_csv(response['Body'])
        elif file_format.lower() == 'tsv':
            df = pd.read_csv(response['Body'], sep='\t')
        elif file_format.lower() == 'json':
            df = pd.read_json(response['Body'], lines=True)
        else:
            raise SchemaValidationError(f"Unsupported file format: {file_format}")
        
        logger.info(f"Data loaded: {len(df)} records, {len(df.columns)} columns")
        return df
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise SchemaValidationError(f"Failed to read data from S3: {error_code}")
    except Exception as e:
        raise SchemaValidationError(f"Error loading data: {str(e)}")


def convert_pandas_to_json_schema_format(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Convert pandas DataFrame to format suitable for JSON schema validation.
    
    Args:
        df: pandas DataFrame
        
    Returns:
        List of dictionaries representing records
    """
    # Convert DataFrame to list of dictionaries
    # Handle NaN values by converting to None
    records = df.where(pd.notnull(df), None).to_dict('records')
    return records


def validate_json_schema(data: List[Dict[str, Any]], schema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate data against JSON schema.
    
    Args:
        data: List of data records
        schema: JSON schema definition
        
    Returns:
        Dictionary containing validation results
    """
    validation_results = {
        'schema_type': 'json',
        'total_records': len(data),
        'valid_records': 0,
        'invalid_records': 0,
        'errors': [],
        'status': 'unknown'
    }
    
    try:
        # Validate each record against the schema
        for i, record in enumerate(data):
            try:
                validate(instance=record, schema=schema)
                validation_results['valid_records'] += 1
            except JsonSchemaValidationError as e:
                validation_results['invalid_records'] += 1
                error_info = {
                    'record_index': i,
                    'field_path': e.absolute_path,
                    'error_message': e.message,
                    'invalid_value': e.instance
                }
                validation_results['errors'].append(error_info)
                
                # Limit error reporting to avoid overwhelming logs
                if len(validation_results['errors']) >= 100:
                    validation_results['errors'].append({
                        'message': f"... and {validation_results['invalid_records'] - 100} more errors"
                    })
                    break
        
        # Determine overall status
        if validation_results['invalid_records'] == 0:
            validation_results['status'] = 'passed'
        elif validation_results['valid_records'] > 0:
            validation_results['status'] = 'partial'
        else:
            validation_results['status'] = 'failed'
            
    except Exception as e:
        validation_results['status'] = 'error'
        validation_results['errors'].append({
            'error_type': 'schema_validation_error',
            'message': str(e)
        })
    
    return validation_results


def validate_avro_schema(data: List[Dict[str, Any]], schema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate data against Avro schema.
    
    Args:
        data: List of data records
        schema: Avro schema definition
        
    Returns:
        Dictionary containing validation results
    """
    validation_results = {
        'schema_type': 'avro',
        'total_records': len(data),
        'valid_records': 0,
        'invalid_records': 0,
        'errors': [],
        'status': 'unknown'
    }
    
    try:
        import avro.schema
        import avro.io
        import io
        
        # Parse Avro schema
        parsed_schema = avro.schema.parse(json.dumps(schema))
        
        # Validate each record
        for i, record in enumerate(data):
            try:
                # Try to serialize the record using Avro
                writer = avro.io.DatumWriter(parsed_schema)
                bytes_writer = io.BytesIO()
                encoder = avro.io.BinaryEncoder(bytes_writer)
                writer.write(record, encoder)
                
                validation_results['valid_records'] += 1
                
            except Exception as e:
                validation_results['invalid_records'] += 1
                error_info = {
                    'record_index': i,
                    'error_message': str(e),
                    'record_sample': str(record)[:200] + '...' if len(str(record)) > 200 else str(record)
                }
                validation_results['errors'].append(error_info)
                
                # Limit error reporting
                if len(validation_results['errors']) >= 100:
                    validation_results['errors'].append({
                        'message': f"... and {validation_results['invalid_records'] - 100} more errors"
                    })
                    break
        
        # Determine overall status
        if validation_results['invalid_records'] == 0:
            validation_results['status'] = 'passed'
        elif validation_results['valid_records'] > 0:
            validation_results['status'] = 'partial'
        else:
            validation_results['status'] = 'failed'
            
    except Exception as e:
        validation_results['status'] = 'error'
        validation_results['errors'].append({
            'error_type': 'avro_schema_error',
            'message': str(e)
        })
    
    return validation_results


def perform_basic_data_quality_checks(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Perform basic data quality checks on the DataFrame.
    
    Args:
        df: pandas DataFrame
        
    Returns:
        Dictionary containing data quality metrics
    """
    quality_metrics = {
        'total_records': len(df),
        'total_columns': len(df.columns),
        'empty_records': 0,
        'duplicate_records': 0,
        'null_statistics': {},
        'data_types': {},
        'issues': []
    }
    
    try:
        # Check for empty records (all null values)
        quality_metrics['empty_records'] = df.isnull().all(axis=1).sum()
        
        # Check for duplicate records
        quality_metrics['duplicate_records'] = df.duplicated().sum()
        
        # Null value statistics
        for column in df.columns:
            null_count = df[column].isnull().sum()
            null_percentage = (null_count / len(df)) * 100
            quality_metrics['null_statistics'][column] = {
                'null_count': null_count,
                'null_percentage': round(null_percentage, 2)
            }
        
        # Data type information
        for column in df.columns:
            quality_metrics['data_types'][column] = str(df[column].dtype)
        
        # Identify potential issues
        if quality_metrics['empty_records'] > 0:
            quality_metrics['issues'].append(f"Found {quality_metrics['empty_records']} empty records")
        
        if quality_metrics['duplicate_records'] > 0:
            quality_metrics['issues'].append(f"Found {quality_metrics['duplicate_records']} duplicate records")
        
        # Check for columns with high null percentage
        high_null_columns = [
            col for col, stats in quality_metrics['null_statistics'].items()
            if stats['null_percentage'] > 50
        ]
        if high_null_columns:
            quality_metrics['issues'].append(f"Columns with >50% null values: {high_null_columns}")
        
    except Exception as e:
        quality_metrics['issues'].append(f"Error calculating quality metrics: {str(e)}")
    
    return quality_metrics


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for schema validation.
    
    Args:
        event: Step Functions event containing validation information
        context: Lambda context object
        
    Returns:
        Response dictionary with schema validation results
    """
    try:
        logger.info(f"Starting schema validation: {json.dumps(event)}")
        
        # Extract event information
        execution_id = event.get('execution_id')
        pipeline_info = event.get('pipeline', {})
        validation_info = event.get('validation', {})
        validated_file = validation_info.get('validated_file', {})
        
        schema_path = pipeline_info.get('schema_file_path')
        file_format = pipeline_info.get('source_file_format')
        validated_bucket = validated_file.get('bucket')
        validated_key = validated_file.get('key')
        
        if not all([execution_id, schema_path, file_format, validated_bucket, validated_key]):
            raise SchemaValidationError("Missing required parameters in event")
        
        logger.info(f"Validating schema for: s3://{validated_bucket}/{validated_key}")
        
        # Load schema definition
        schema = load_schema_from_s3(schema_path)
        
        # Load data from validated bucket
        df = load_data_from_validated_bucket(validated_bucket, validated_key, file_format)
        
        # Convert data to format suitable for schema validation
        data_records = convert_pandas_to_json_schema_format(df)
        
        # Determine schema type and validate
        if schema_path.endswith('.avsc') or schema.get('type') == 'record':
            # Avro schema
            schema_validation_results = validate_avro_schema(data_records, schema)
        else:
            # JSON schema
            schema_validation_results = validate_json_schema(data_records, schema)
        
        # Perform basic data quality checks
        quality_metrics = perform_basic_data_quality_checks(df)
        
        logger.info(f"Schema validation results: {schema_validation_results['status']}")
        logger.info(f"Quality metrics: {quality_metrics['total_records']} records, {len(quality_metrics['issues'])} issues")
        
        # Prepare response
        response = {
            **event,  # Pass through original event
            'schema_validation': {
                'status': schema_validation_results['status'],
                'schema_path': schema_path,
                'validation_details': schema_validation_results,
                'data_quality': quality_metrics,
                'validation_timestamp': pd.Timestamp.now().isoformat()
            }
        }
        
        # Fail if schema validation failed completely
        if schema_validation_results['status'] in ['failed', 'error']:
            raise SchemaValidationError(
                f"Schema validation failed: {schema_validation_results.get('status')} "
                f"with {schema_validation_results.get('invalid_records', 0)} invalid records"
            )
        
        # Warn for partial validation
        if schema_validation_results['status'] == 'partial':
            logger.warning(
                f"Partial schema validation: {schema_validation_results['valid_records']} valid, "
                f"{schema_validation_results['invalid_records']} invalid records"
            )
        
        logger.info(f"Schema validation completed successfully: {execution_id}")
        return response
        
    except SchemaValidationError as e:
        logger.error(f"Schema validation error: {str(e)}")
        raise e  # Re-raise to fail the Step Functions execution
    except Exception as e:
        logger.error(f"Unexpected error in schema validation: {str(e)}")
        raise SchemaValidationError(f"Unexpected error: {str(e)}")