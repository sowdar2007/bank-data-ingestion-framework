"""
Bank Data Ingestion Framework - Data Transformation
Transforms validated data files into optimized Parquet format for analytics.
"""

import json
import os
import logging
from datetime import datetime
from typing import Dict, Any, Optional
import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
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
PROCESSED_BUCKET = os.environ.get('PROCESSED_BUCKET')
ENVIRONMENT_NAME = os.environ.get('ENVIRONMENT_NAME')


class TransformationError(Exception):
    """Custom exception for data transformation errors."""
    pass


def load_validated_data(bucket: str, key: str, file_format: str) -> pd.DataFrame:
    """
    Load validated data from S3.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        file_format: Source file format
        
    Returns:
        pandas DataFrame containing the data
        
    Raises:
        TransformationError: If data cannot be loaded
    """
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        
        # Load data based on format
        if file_format.lower() == 'csv':
            df = pd.read_csv(response['Body'])
        elif file_format.lower() == 'tsv':
            df = pd.read_csv(response['Body'], sep='\t')
        elif file_format.lower() == 'json':
            df = pd.read_json(response['Body'], lines=True)
        else:
            raise TransformationError(f"Unsupported file format: {file_format}")
        
        logger.info(f"Loaded data: {len(df)} records, {len(df.columns)} columns")
        return df
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise TransformationError(f"Failed to load data from S3: {error_code}")
    except Exception as e:
        raise TransformationError(f"Error loading data: {str(e)}")


def apply_data_transformations(df: pd.DataFrame, pipeline_config: Dict[str, Any]) -> pd.DataFrame:
    """
    Apply standard data transformations to the DataFrame.
    
    Args:
        df: Input DataFrame
        pipeline_config: Pipeline configuration
        
    Returns:
        Transformed DataFrame
    """
    try:
        # Create a copy to avoid modifying original data
        transformed_df = df.copy()
        
        # Add audit columns
        current_timestamp = datetime.utcnow()
        transformed_df['_ingestion_timestamp'] = current_timestamp
        transformed_df['_ingestion_date'] = current_timestamp.date()
        transformed_df['_source_line_of_business'] = pipeline_config.get('line_of_business')
        transformed_df['_source_service_domain'] = pipeline_config.get('service_domain')
        transformed_df['_source_file_format'] = pipeline_config.get('source_file_format')
        
        # Data type optimizations
        transformed_df = optimize_data_types(transformed_df)
        
        # Handle missing values
        transformed_df = handle_missing_values(transformed_df)
        
        # Standardize column names (lowercase, underscores)
        transformed_df.columns = [
            col.lower().replace(' ', '_').replace('-', '_').replace('.', '_')
            for col in transformed_df.columns
        ]
        
        logger.info(f"Applied transformations: {len(transformed_df)} records, {len(transformed_df.columns)} columns")
        return transformed_df
        
    except Exception as e:
        raise TransformationError(f"Error applying transformations: {str(e)}")


def optimize_data_types(df: pd.DataFrame) -> pd.DataFrame:
    """
    Optimize data types for better storage efficiency.
    
    Args:
        df: Input DataFrame
        
    Returns:
        DataFrame with optimized data types
    """
    try:
        optimized_df = df.copy()
        
        for column in optimized_df.columns:
            # Skip audit columns we just added
            if column.startswith('_'):
                continue
                
            col_data = optimized_df[column]
            
            # Skip if all values are null
            if col_data.isnull().all():
                continue
            
            # Try to convert to more efficient numeric types
            if col_data.dtype == 'object':
                # Try to convert to numeric
                try:
                    numeric_data = pd.to_numeric(col_data, errors='coerce')
                    if not numeric_data.isnull().all():
                        # Check if it can be integer
                        if numeric_data.dropna().apply(lambda x: x.is_integer()).all():
                            # Try different integer types
                            min_val, max_val = numeric_data.min(), numeric_data.max()
                            if min_val >= -128 and max_val <= 127:
                                optimized_df[column] = numeric_data.astype('Int8')
                            elif min_val >= -32768 and max_val <= 32767:
                                optimized_df[column] = numeric_data.astype('Int16')
                            elif min_val >= -2147483648 and max_val <= 2147483647:
                                optimized_df[column] = numeric_data.astype('Int32')
                            else:
                                optimized_df[column] = numeric_data.astype('Int64')
                        else:
                            # Use float32 if precision allows
                            if (numeric_data == numeric_data.astype('float32')).all():
                                optimized_df[column] = numeric_data.astype('float32')
                            else:
                                optimized_df[column] = numeric_data.astype('float64')
                        continue
                except:
                    pass
                
                # Try to convert to datetime
                try:
                    datetime_data = pd.to_datetime(col_data, errors='coerce')
                    if not datetime_data.isnull().all():
                        optimized_df[column] = datetime_data
                        continue
                except:
                    pass
                
                # Try to convert to category if low cardinality
                if col_data.nunique() / len(col_data) < 0.1:  # Less than 10% unique values
                    optimized_df[column] = col_data.astype('category')
            
            # Optimize existing numeric types
            elif col_data.dtype in ['float64']:
                if (col_data == col_data.astype('float32')).all():
                    optimized_df[column] = col_data.astype('float32')
            elif col_data.dtype in ['int64']:
                min_val, max_val = col_data.min(), col_data.max()
                if min_val >= -2147483648 and max_val <= 2147483647:
                    optimized_df[column] = col_data.astype('int32')
        
        return optimized_df
        
    except Exception as e:
        logger.warning(f"Error optimizing data types: {str(e)}")
        return df  # Return original if optimization fails


def handle_missing_values(df: pd.DataFrame) -> pd.DataFrame:
    """
    Handle missing values in the DataFrame.
    
    Args:
        df: Input DataFrame
        
    Returns:
        DataFrame with handled missing values
    """
    try:
        cleaned_df = df.copy()
        
        # Strategy: Keep nulls for optional fields, but standardize representations
        for column in cleaned_df.columns:
            if column.startswith('_'):  # Skip audit columns
                continue
            
            col_data = cleaned_df[column]
            
            # Replace empty strings with NaN for consistency
            if col_data.dtype == 'object':
                cleaned_df[column] = col_data.replace(['', ' ', 'NULL', 'null', 'N/A', 'n/a'], pd.NA)
        
        return cleaned_df
        
    except Exception as e:
        logger.warning(f"Error handling missing values: {str(e)}")
        return df


def create_partitioned_path(pipeline_config: Dict[str, Any], timestamp: datetime) -> str:
    """
    Create partitioned S3 path for the processed data.
    
    Args:
        pipeline_config: Pipeline configuration
        timestamp: Processing timestamp
        
    Returns:
        S3 key path with partitioning
    """
    # Create partition structure: line_of_business/service_domain/year/month/day/
    partition_path = (
        f"line_of_business={pipeline_config.get('line_of_business', 'unknown')}/"
        f"service_domain={pipeline_config.get('service_domain', 'unknown')}/"
        f"year={timestamp.year}/"
        f"month={timestamp.month:02d}/"
        f"day={timestamp.day:02d}/"
    )
    
    return partition_path


def write_parquet_to_s3(df: pd.DataFrame, s3_path: str, execution_id: str) -> Dict[str, Any]:
    """
    Write DataFrame to S3 as Parquet file with metadata.
    
    Args:
        df: DataFrame to write
        s3_path: S3 path for the output file
        execution_id: Execution identifier
        
    Returns:
        Dictionary with file information
        
    Raises:
        TransformationError: If file cannot be written
    """
    try:
        # Convert DataFrame to PyArrow Table for better control
        table = pa.Table.from_pandas(df)
        
        # Add custom metadata
        metadata = {
            'execution_id': execution_id,
            'transformation_timestamp': datetime.utcnow().isoformat(),
            'record_count': str(len(df)),
            'column_count': str(len(df.columns)),
            'framework_version': '1.0.0'
        }
        
        # Create new metadata
        existing_metadata = table.schema.metadata or {}
        new_metadata = {**existing_metadata, **metadata}
        table = table.replace_schema_metadata(new_metadata)
        
        # Parse S3 path
        if not s3_path.startswith('s3://'):
            raise TransformationError(f"Invalid S3 path: {s3_path}")
        
        path_parts = s3_path.replace('s3://', '').split('/', 1)
        bucket = path_parts[0]
        key = path_parts[1]
        
        # Write to S3 using PyArrow
        # First write to buffer, then upload
        import io
        buffer = io.BytesIO()
        
        pq.write_table(
            table,
            buffer,
            compression='snappy',  # Good compression with fast decompression
            use_dictionary=True,   # Enables dictionary encoding
            row_group_size=50000,  # Optimize for Athena queries
            data_page_size=1024*1024,  # 1MB pages
        )
        
        buffer.seek(0)
        
        # Upload to S3
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=buffer.getvalue(),
            ContentType='application/octet-stream',
            Metadata={
                'execution-id': execution_id,
                'file-format': 'parquet',
                'compression': 'snappy',
                'record-count': str(len(df)),
                'transformation-timestamp': datetime.utcnow().isoformat()
            }
        )
        
        # Get file size
        response = s3.head_object(Bucket=bucket, Key=key)
        file_size = response['ContentLength']
        
        file_info = {
            'bucket': bucket,
            'key': key,
            'size_bytes': file_size,
            'format': 'parquet',
            'compression': 'snappy',
            'record_count': len(df),
            'column_count': len(df.columns)
        }
        
        logger.info(f"Parquet file written: s3://{bucket}/{key} ({file_size} bytes)")
        return file_info
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise TransformationError(f"Failed to write Parquet to S3: {error_code}")
    except Exception as e:
        raise TransformationError(f"Error writing Parquet file: {str(e)}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for data transformation.
    
    Args:
        event: Step Functions event containing transformation information
        context: Lambda context object
        
    Returns:
        Response dictionary with transformation results
    """
    try:
        logger.info(f"Starting data transformation: {json.dumps(event)}")
        
        # Extract event information
        execution_id = event.get('execution_id')
        pipeline_info = event.get('pipeline', {})
        validation_info = event.get('validation', {})
        validated_file = validation_info.get('validated_file', {})
        
        file_format = pipeline_info.get('source_file_format')
        validated_bucket = validated_file.get('bucket')
        validated_key = validated_file.get('key')
        
        if not all([execution_id, file_format, validated_bucket, validated_key]):
            raise TransformationError("Missing required parameters in event")
        
        logger.info(f"Transforming file: s3://{validated_bucket}/{validated_key}")
        
        # Load validated data
        df = load_validated_data(validated_bucket, validated_key, file_format)
        
        # Apply transformations
        transformed_df = apply_data_transformations(df, pipeline_info)
        
        # Create output path with partitioning
        timestamp = datetime.utcnow()
        partition_path = create_partitioned_path(pipeline_info, timestamp)
        
        # Generate output filename
        original_filename = validated_key.split('/')[-1]
        base_name = original_filename.rsplit('.', 1)[0]
        output_filename = f"{base_name}_{execution_id}.parquet"
        output_key = f"{partition_path}{output_filename}"
        output_path = f"s3://{PROCESSED_BUCKET}/{output_key}"
        
        # Write transformed data to S3 as Parquet
        file_info = write_parquet_to_s3(transformed_df, output_path, execution_id)
        
        # Calculate transformation statistics
        transformation_stats = {
            'input_records': len(df),
            'output_records': len(transformed_df),
            'input_columns': len(df.columns),
            'output_columns': len(transformed_df.columns),
            'added_audit_columns': len([col for col in transformed_df.columns if col.startswith('_')]),
            'processing_timestamp': timestamp.isoformat(),
            'file_size_bytes': file_info['size_bytes']
        }
        
        logger.info(f"Transformation completed: {transformation_stats['output_records']} records")
        
        # Prepare response
        response = {
            **event,  # Pass through original event
            'transformation': {
                'status': 'completed',
                'output_file': file_info,
                'statistics': transformation_stats,
                'partitions': {
                    'line_of_business': pipeline_info.get('line_of_business'),
                    'service_domain': pipeline_info.get('service_domain'),
                    'year': timestamp.year,
                    'month': timestamp.month,
                    'day': timestamp.day
                }
            }
        }
        
        logger.info(f"Data transformation completed successfully: {execution_id}")
        return response
        
    except TransformationError as e:
        logger.error(f"Transformation error: {str(e)}")
        raise e  # Re-raise to fail the Step Functions execution
    except Exception as e:
        logger.error(f"Unexpected error in data transformation: {str(e)}")
        raise TransformationError(f"Unexpected error: {str(e)}")