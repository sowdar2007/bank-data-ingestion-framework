"""
Bank Data Ingestion Framework - File Validation
Handles load assurance validation including control totals and record counts.
"""

import json
import os
import logging
import re
from typing import Dict, Any, Tuple, Optional
import boto3
import pandas as pd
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
VALIDATED_BUCKET = os.environ.get('VALIDATED_BUCKET')
ENVIRONMENT_NAME = os.environ.get('ENVIRONMENT_NAME')


class ValidationError(Exception):
    """Custom exception for validation errors."""
    pass


def read_file_from_s3(bucket: str, key: str, file_format: str) -> pd.DataFrame:
    """
    Read file from S3 into pandas DataFrame.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        file_format: File format (csv, json, tsv)
        
    Returns:
        pandas DataFrame containing file data
        
    Raises:
        ValidationError: If file cannot be read
    """
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        file_content = response['Body'].read()
        
        if file_format.lower() == 'csv':
            return pd.read_csv(file_content)
        elif file_format.lower() == 'tsv':
            return pd.read_csv(file_content, sep='\t')
        elif file_format.lower() == 'json':
            return pd.read_json(file_content, lines=True)
        else:
            raise ValidationError(f"Unsupported file format: {file_format}")
            
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise ValidationError(f"Failed to read file from S3: {error_code}")
    except pd.errors.EmptyDataError:
        raise ValidationError("File is empty or contains no data")
    except pd.errors.ParserError as e:
        raise ValidationError(f"Failed to parse file: {str(e)}")
    except Exception as e:
        raise ValidationError(f"Unexpected error reading file: {str(e)}")


def extract_control_totals_from_file(bucket: str, key: str, file_format: str) -> Tuple[Optional[int], Optional[float]]:
    """
    Extract control totals from file header or footer.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        file_format: File format
        
    Returns:
        Tuple of (record_count, total_sum) from file metadata
        
    Raises:
        ValidationError: If control totals cannot be extracted
    """
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        content = response['Body'].read().decode('utf-8')
        lines = content.split('\n')
        
        record_count = None
        total_sum = None
        
        # Look for control totals in first and last few lines
        search_lines = lines[:5] + lines[-5:]  # First 5 and last 5 lines
        
        for line in search_lines:
            line = line.strip()
            
            # Common patterns for control totals
            # Example: "RECORD_COUNT:1000" or "RC:1000" or "Total Records: 1000"
            count_patterns = [
                r'RECORD_COUNT[:\s]+(\d+)',
                r'RC[:\s]+(\d+)',
                r'Total\s+Records[:\s]+(\d+)',
                r'COUNT[:\s]+(\d+)',
                r'ROWS[:\s]+(\d+)'
            ]
            
            # Example: "TOTAL_SUM:50000.50" or "TS:50000.50" or "Total Amount: 50000.50"
            sum_patterns = [
                r'TOTAL_SUM[:\s]+([\d,]+\.?\d*)',
                r'TS[:\s]+([\d,]+\.?\d*)',
                r'Total\s+Amount[:\s]+([\d,]+\.?\d*)',
                r'SUM[:\s]+([\d,]+\.?\d*)',
                r'AMOUNT[:\s]+([\d,]+\.?\d*)'
            ]
            
            # Try to extract record count
            if record_count is None:
                for pattern in count_patterns:
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        record_count = int(match.group(1))
                        logger.info(f"Found record count: {record_count}")
                        break
            
            # Try to extract total sum
            if total_sum is None:
                for pattern in sum_patterns:
                    match = re.search(pattern, line, re.IGNORECASE)
                    if match:
                        # Remove commas and convert to float
                        sum_str = match.group(1).replace(',', '')
                        total_sum = float(sum_str)
                        logger.info(f"Found total sum: {total_sum}")
                        break
        
        return record_count, total_sum
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise ValidationError(f"Failed to read file for control totals: {error_code}")
    except Exception as e:
        raise ValidationError(f"Error extracting control totals: {str(e)}")


def calculate_actual_totals(df: pd.DataFrame) -> Tuple[int, float]:
    """
    Calculate actual record count and sum from DataFrame.
    
    Args:
        df: pandas DataFrame
        
    Returns:
        Tuple of (actual_record_count, actual_total_sum)
    """
    actual_record_count = len(df)
    
    # Calculate sum of numeric columns (common pattern for financial data)
    numeric_columns = df.select_dtypes(include=['number']).columns
    if len(numeric_columns) > 0:
        # Sum the first numeric column or column named 'amount', 'value', etc.
        amount_columns = [col for col in numeric_columns if any(
            keyword in col.lower() for keyword in ['amount', 'value', 'sum', 'total', 'balance']
        )]
        
        if amount_columns:
            actual_total_sum = df[amount_columns[0]].sum()
        else:
            actual_total_sum = df[numeric_columns[0]].sum()
    else:
        actual_total_sum = 0.0
    
    return actual_record_count, actual_total_sum


def validate_control_totals(
    expected_count: Optional[int],
    expected_sum: Optional[float],
    actual_count: int,
    actual_sum: float
) -> Dict[str, Any]:
    """
    Validate control totals against actual data.
    
    Args:
        expected_count: Expected record count from file metadata
        expected_sum: Expected total sum from file metadata
        actual_count: Actual record count from data
        actual_sum: Actual total sum from data
        
    Returns:
        Dictionary containing validation results
    """
    validation_results = {
        'record_count_validation': {
            'expected': expected_count,
            'actual': actual_count,
            'status': 'unknown'
        },
        'total_sum_validation': {
            'expected': expected_sum,
            'actual': actual_sum,
            'status': 'unknown'
        },
        'overall_status': 'unknown'
    }
    
    # Validate record count
    if expected_count is not None:
        if expected_count == actual_count:
            validation_results['record_count_validation']['status'] = 'passed'
        else:
            validation_results['record_count_validation']['status'] = 'failed'
            validation_results['record_count_validation']['difference'] = actual_count - expected_count
    else:
        validation_results['record_count_validation']['status'] = 'skipped'
        validation_results['record_count_validation']['reason'] = 'No expected count found in file'
    
    # Validate total sum
    if expected_sum is not None:
        # Allow for small floating point differences
        tolerance = 0.01
        if abs(expected_sum - actual_sum) <= tolerance:
            validation_results['total_sum_validation']['status'] = 'passed'
        else:
            validation_results['total_sum_validation']['status'] = 'failed'
            validation_results['total_sum_validation']['difference'] = actual_sum - expected_sum
    else:
        validation_results['total_sum_validation']['status'] = 'skipped'
        validation_results['total_sum_validation']['reason'] = 'No expected sum found in file'
    
    # Determine overall status
    count_status = validation_results['record_count_validation']['status']
    sum_status = validation_results['total_sum_validation']['status']
    
    if count_status == 'failed' or sum_status == 'failed':
        validation_results['overall_status'] = 'failed'
    elif count_status == 'passed' and sum_status == 'passed':
        validation_results['overall_status'] = 'passed'
    elif (count_status in ['passed', 'skipped']) and (sum_status in ['passed', 'skipped']):
        validation_results['overall_status'] = 'passed_with_warnings'
    else:
        validation_results['overall_status'] = 'unknown'
    
    return validation_results


def copy_file_to_validated_bucket(source_bucket: str, source_key: str, execution_id: str) -> str:
    """
    Copy validated file to the validated bucket.
    
    Args:
        source_bucket: Source S3 bucket
        source_key: Source S3 key
        execution_id: Unique execution identifier
        
    Returns:
        S3 key of the copied file
        
    Raises:
        ValidationError: If file cannot be copied
    """
    try:
        # Create new key with execution ID and timestamp
        from datetime import datetime
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        
        # Preserve original file structure but add execution metadata
        original_filename = source_key.split('/')[-1]
        name_parts = original_filename.rsplit('.', 1)
        
        if len(name_parts) == 2:
            new_filename = f"{name_parts[0]}_{execution_id}_{timestamp}.{name_parts[1]}"
        else:
            new_filename = f"{original_filename}_{execution_id}_{timestamp}"
        
        # Maintain directory structure
        if '/' in source_key:
            directory = '/'.join(source_key.split('/')[:-1])
            validated_key = f"{directory}/{new_filename}"
        else:
            validated_key = new_filename
        
        # Copy file to validated bucket
        copy_source = {'Bucket': source_bucket, 'Key': source_key}
        s3.copy_object(
            CopySource=copy_source,
            Bucket=VALIDATED_BUCKET,
            Key=validated_key,
            MetadataDirective='REPLACE',
            Metadata={
                'execution-id': execution_id,
                'validation-status': 'passed',
                'original-bucket': source_bucket,
                'original-key': source_key,
                'validated-timestamp': timestamp
            }
        )
        
        logger.info(f"File copied to validated bucket: s3://{VALIDATED_BUCKET}/{validated_key}")
        return validated_key
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise ValidationError(f"Failed to copy file to validated bucket: {error_code}")
    except Exception as e:
        raise ValidationError(f"Unexpected error copying file: {str(e)}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for file validation.
    
    Args:
        event: Step Functions event containing file information
        context: Lambda context object
        
    Returns:
        Response dictionary with validation results
    """
    try:
        logger.info(f"Starting file validation: {json.dumps(event)}")
        
        # Extract event information
        execution_id = event.get('execution_id')
        source_info = event.get('source', {})
        pipeline_info = event.get('pipeline', {})
        
        source_bucket = source_info.get('bucket')
        source_key = source_info.get('key')
        file_format = pipeline_info.get('source_file_format')
        
        if not all([execution_id, source_bucket, source_key, file_format]):
            raise ValidationError("Missing required parameters in event")
        
        logger.info(f"Validating file: s3://{source_bucket}/{source_key}")
        
        # Read file data
        df = read_file_from_s3(source_bucket, source_key, file_format)
        logger.info(f"File read successfully: {len(df)} records, {len(df.columns)} columns")
        
        # Extract control totals from file
        expected_count, expected_sum = extract_control_totals_from_file(
            source_bucket, source_key, file_format
        )
        
        # Calculate actual totals
        actual_count, actual_sum = calculate_actual_totals(df)
        
        # Validate control totals
        validation_results = validate_control_totals(
            expected_count, expected_sum, actual_count, actual_sum
        )
        
        logger.info(f"Validation results: {json.dumps(validation_results)}")
        
        # If validation passes, copy file to validated bucket
        validated_key = None
        if validation_results['overall_status'] in ['passed', 'passed_with_warnings']:
            validated_key = copy_file_to_validated_bucket(source_bucket, source_key, execution_id)
        
        # Prepare response
        response = {
            **event,  # Pass through original event
            'validation': {
                'status': validation_results['overall_status'],
                'details': validation_results,
                'validated_file': {
                    'bucket': VALIDATED_BUCKET,
                    'key': validated_key
                } if validated_key else None,
                'file_statistics': {
                    'record_count': actual_count,
                    'column_count': len(df.columns),
                    'total_sum': actual_sum,
                    'file_size_bytes': source_info.get('size', 0)
                }
            }
        }
        
        # Fail if validation failed
        if validation_results['overall_status'] == 'failed':
            raise ValidationError(f"File validation failed: {json.dumps(validation_results)}")
        
        logger.info(f"File validation completed successfully: {execution_id}")
        return response
        
    except ValidationError as e:
        logger.error(f"Validation error: {str(e)}")
        raise e  # Re-raise to fail the Step Functions execution
    except Exception as e:
        logger.error(f"Unexpected error in file validation: {str(e)}")
        raise ValidationError(f"Unexpected error: {str(e)}")