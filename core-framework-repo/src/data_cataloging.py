"""
Bank Data Ingestion Framework - Data Cataloging
Registers processed data in AWS Glue Data Catalog for Athena querying.
"""

import json
import os
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
import boto3
import pandas as pd
import pyarrow.parquet as pq
from botocore.exceptions import ClientError

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# AWS clients
glue = boto3.client('glue')
s3 = boto3.client('s3')

# Environment variables
GLUE_DATABASE = os.environ.get('GLUE_DATABASE')
ENVIRONMENT_NAME = os.environ.get('ENVIRONMENT_NAME')


class CatalogingError(Exception):
    """Custom exception for data cataloging errors."""
    pass


def infer_schema_from_parquet(bucket: str, key: str) -> List[Dict[str, str]]:
    """
    Infer schema from Parquet file stored in S3.
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        
    Returns:
        List of column definitions for Glue table
        
    Raises:
        CatalogingError: If schema cannot be inferred
    """
    try:
        # Read Parquet metadata from S3
        s3_path = f"s3://{bucket}/{key}"
        
        # Use pyarrow to read just the schema (no data)
        parquet_file = pq.ParquetDataset(s3_path)
        schema = parquet_file.schema_arrow
        
        # Convert PyArrow schema to Glue column definitions
        columns = []
        
        for i, field in enumerate(schema):
            column_name = field.name
            arrow_type = field.type
            
            # Map PyArrow types to Hive/Glue types
            glue_type = map_arrow_type_to_glue(arrow_type)
            
            column_def = {
                'Name': column_name,
                'Type': glue_type,
                'Comment': f'Column {i+1} from source data'
            }
            
            columns.append(column_def)
        
        logger.info(f"Inferred schema: {len(columns)} columns")
        return columns
        
    except Exception as e:
        raise CatalogingError(f"Failed to infer schema from Parquet file: {str(e)}")


def map_arrow_type_to_glue(arrow_type) -> str:
    """
    Map PyArrow data types to Glue/Hive data types.
    
    Args:
        arrow_type: PyArrow data type
        
    Returns:
        Glue-compatible data type string
    """
    import pyarrow as pa
    
    # String representations for common types
    type_str = str(arrow_type)
    
    # Handle specific PyArrow types
    if pa.types.is_boolean(arrow_type):
        return 'boolean'
    elif pa.types.is_integer(arrow_type):
        if type_str in ['int8', 'int16', 'int32']:
            return 'int'
        else:
            return 'bigint'
    elif pa.types.is_floating(arrow_type):
        if type_str == 'float':
            return 'float'
        else:
            return 'double'
    elif pa.types.is_string(arrow_type) or pa.types.is_large_string(arrow_type):
        return 'string'
    elif pa.types.is_date(arrow_type):
        return 'date'
    elif pa.types.is_timestamp(arrow_type):
        return 'timestamp'
    elif pa.types.is_decimal(arrow_type):
        # Extract precision and scale if available
        if hasattr(arrow_type, 'precision') and hasattr(arrow_type, 'scale'):
            return f'decimal({arrow_type.precision},{arrow_type.scale})'
        else:
            return 'decimal(18,2)'  # Default precision and scale
    elif pa.types.is_list(arrow_type):
        # Handle arrays
        inner_type = map_arrow_type_to_glue(arrow_type.value_type)
        return f'array<{inner_type}>'
    elif pa.types.is_struct(arrow_type):
        # Handle nested structures
        return 'struct<' + ','.join([
            f'{field.name}:{map_arrow_type_to_glue(field.type)}'
            for field in arrow_type
        ]) + '>'
    else:
        # Default to string for unknown types
        logger.warning(f"Unknown PyArrow type {arrow_type}, defaulting to string")
        return 'string'


def create_table_name(pipeline_config: Dict[str, Any]) -> str:
    """
    Create standardized table name based on pipeline configuration.
    
    Args:
        pipeline_config: Pipeline configuration
        
    Returns:
        Standardized table name
    """
    # Create table name: {lob}_{service_domain}_{ci}
    lob = pipeline_config.get('line_of_business', '').lower().replace('-', '_')
    domain = pipeline_config.get('service_domain', '').lower().replace('-', '_')
    ci = pipeline_config.get('configuration_item', '').lower().replace('-', '_')
    
    # Sanitize table name for Glue
    table_name = f"{lob}_{domain}_{ci}"
    
    # Remove invalid characters and ensure it starts with a letter
    table_name = ''.join(c if c.isalnum() or c == '_' else '_' for c in table_name)
    
    # Ensure it starts with a letter
    if table_name and not table_name[0].isalpha():
        table_name = f"table_{table_name}"
    
    # Ensure it's not empty
    if not table_name:
        table_name = "ingested_data"
    
    return table_name


def get_partition_keys() -> List[Dict[str, str]]:
    """
    Get standard partition keys for the table.
    
    Returns:
        List of partition key definitions
    """
    return [
        {
            'Name': 'line_of_business',
            'Type': 'string',
            'Comment': 'Business line partition'
        },
        {
            'Name': 'service_domain',
            'Type': 'string',
            'Comment': 'Service domain partition'
        },
        {
            'Name': 'year',
            'Type': 'string',
            'Comment': 'Year partition'
        },
        {
            'Name': 'month',
            'Type': 'string',
            'Comment': 'Month partition'
        },
        {
            'Name': 'day',
            'Type': 'string',
            'Comment': 'Day partition'
        }
    ]


def create_or_update_glue_table(
    table_name: str,
    columns: List[Dict[str, str]],
    s3_location: str,
    pipeline_config: Dict[str, Any],
    execution_id: str
) -> Dict[str, Any]:
    """
    Create or update Glue table definition.
    
    Args:
        table_name: Name of the table
        columns: Column definitions
        s3_location: S3 location of the data
        pipeline_config: Pipeline configuration
        execution_id: Execution identifier
        
    Returns:
        Dictionary with table creation results
        
    Raises:
        CatalogingError: If table cannot be created or updated
    """
    try:
        # Check if table already exists
        table_exists = False
        try:
            glue.get_table(DatabaseName=GLUE_DATABASE, Name=table_name)
            table_exists = True
            logger.info(f"Table {table_name} already exists, will update")
        except ClientError as e:
            if e.response['Error']['Code'] == 'EntityNotFoundException':
                logger.info(f"Table {table_name} does not exist, will create")
            else:
                raise
        
        # Prepare table input
        table_input = {
            'Name': table_name,
            'Description': f'Data ingested from {pipeline_config.get("line_of_business")} {pipeline_config.get("service_domain")}',
            'StorageDescriptor': {
                'Columns': columns,
                'Location': s3_location,
                'InputFormat': 'org.apache.hadoop.mapred.TextInputFormat',
                'OutputFormat': 'org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat',
                'SerdeInfo': {
                    'SerializationLibrary': 'org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe',
                    'Parameters': {
                        'serialization.format': '1'
                    }
                },
                'StoredAsSubDirectories': False,
                'Parameters': {
                    'classification': 'parquet',
                    'compressionType': 'snappy',
                    'typeOfData': 'file'
                }
            },
            'PartitionKeys': get_partition_keys(),
            'TableType': 'EXTERNAL_TABLE',
            'Parameters': {
                'classification': 'parquet',
                'created_by': 'data-ingestion-framework',
                'framework_version': '1.0.0',
                'last_execution_id': execution_id,
                'last_updated': datetime.utcnow().isoformat(),
                'line_of_business': pipeline_config.get('line_of_business', ''),
                'service_domain': pipeline_config.get('service_domain', ''),
                'configuration_item': pipeline_config.get('configuration_item', ''),
                'crew': pipeline_config.get('crew', ''),
                'squad': pipeline_config.get('squad', '')
            }
        }
        
        # Create or update table
        if table_exists:
            glue.update_table(
                DatabaseName=GLUE_DATABASE,
                TableInput=table_input
            )
            action = 'updated'
        else:
            glue.create_table(
                DatabaseName=GLUE_DATABASE,
                TableInput=table_input
            )
            action = 'created'
        
        logger.info(f"Glue table {action}: {GLUE_DATABASE}.{table_name}")
        
        return {
            'database': GLUE_DATABASE,
            'table': table_name,
            'action': action,
            'location': s3_location,
            'column_count': len(columns),
            'partition_count': len(get_partition_keys())
        }
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise CatalogingError(f"Failed to {action} Glue table: {error_code}")
    except Exception as e:
        raise CatalogingError(f"Error managing Glue table: {str(e)}")


def add_partition_to_table(
    table_name: str,
    partition_values: Dict[str, str],
    partition_location: str
) -> Dict[str, Any]:
    """
    Add a partition to the Glue table.
    
    Args:
        table_name: Name of the table
        partition_values: Partition key-value pairs
        partition_location: S3 location of the partition
        
    Returns:
        Dictionary with partition creation results
        
    Raises:
        CatalogingError: If partition cannot be created
    """
    try:
        # Check if partition already exists
        partition_exists = False
        try:
            glue.get_partition(
                DatabaseName=GLUE_DATABASE,
                TableName=table_name,
                PartitionValues=list(partition_values.values())
            )
            partition_exists = True
        except ClientError as e:
            if e.response['Error']['Code'] != 'EntityNotFoundException':
                raise
        
        partition_input = {
            'Values': list(partition_values.values()),
            'StorageDescriptor': {
                'Location': partition_location,
                'InputFormat': 'org.apache.hadoop.mapred.TextInputFormat',
                'OutputFormat': 'org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat',
                'SerdeInfo': {
                    'SerializationLibrary': 'org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe'
                }
            },
            'Parameters': {
                'classification': 'parquet',
                'created_at': datetime.utcnow().isoformat()
            }
        }
        
        if partition_exists:
            glue.update_partition(
                DatabaseName=GLUE_DATABASE,
                TableName=table_name,
                PartitionInput=partition_input
            )
            action = 'updated'
        else:
            glue.create_partition(
                DatabaseName=GLUE_DATABASE,
                TableName=table_name,
                PartitionInput=partition_input
            )
            action = 'created'
        
        logger.info(f"Partition {action}: {partition_values}")
        
        return {
            'action': action,
            'values': partition_values,
            'location': partition_location
        }
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        raise CatalogingError(f"Failed to manage partition: {error_code}")
    except Exception as e:
        raise CatalogingError(f"Error managing partition: {str(e)}")


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for data cataloging.
    
    Args:
        event: Step Functions event containing cataloging information
        context: Lambda context object
        
    Returns:
        Response dictionary with cataloging results
    """
    try:
        logger.info(f"Starting data cataloging: {json.dumps(event)}")
        
        # Extract event information
        execution_id = event.get('execution_id')
        pipeline_info = event.get('pipeline', {})
        transformation_info = event.get('transformation', {})
        output_file = transformation_info.get('output_file', {})
        partitions = transformation_info.get('partitions', {})
        
        if not all([execution_id, output_file.get('bucket'), output_file.get('key')]):
            raise CatalogingError("Missing required parameters in event")
        
        output_bucket = output_file['bucket']
        output_key = output_file['key']
        
        logger.info(f"Cataloging file: s3://{output_bucket}/{output_key}")
        
        # Create table name
        table_name = create_table_name(pipeline_info)
        
        # Infer schema from Parquet file
        columns = infer_schema_from_parquet(output_bucket, output_key)
        
        # Determine S3 location (parent directory of the file)
        # Remove the filename to get the partition directory
        s3_location = f"s3://{output_bucket}/{'/'.join(output_key.split('/')[:-1])}/"
        
        # Create or update Glue table
        table_result = create_or_update_glue_table(
            table_name, columns, s3_location, pipeline_info, execution_id
        )
        
        # Add partition for this specific data
        partition_values = {
            'line_of_business': str(partitions.get('line_of_business', 'unknown')),
            'service_domain': str(partitions.get('service_domain', 'unknown')),
            'year': str(partitions.get('year', 1970)),
            'month': f"{partitions.get('month', 1):02d}",
            'day': f"{partitions.get('day', 1):02d}"
        }
        
        partition_result = add_partition_to_table(
            table_name, partition_values, s3_location
        )
        
        # Generate Athena query examples
        athena_queries = {
            'select_all': f"SELECT * FROM {GLUE_DATABASE}.{table_name} LIMIT 10;",
            'count_records': f"SELECT COUNT(*) as record_count FROM {GLUE_DATABASE}.{table_name};",
            'latest_partition': f"""
                SELECT * FROM {GLUE_DATABASE}.{table_name} 
                WHERE line_of_business = '{partition_values['line_of_business']}'
                  AND service_domain = '{partition_values['service_domain']}'
                  AND year = '{partition_values['year']}'
                  AND month = '{partition_values['month']}'
                  AND day = '{partition_values['day']}'
                LIMIT 10;
            """.strip()
        }
        
        cataloging_results = {
            'status': 'completed',
            'table': table_result,
            'partition': partition_result,
            'athena_queries': athena_queries,
            'data_location': f"s3://{output_bucket}/{output_key}",
            'cataloging_timestamp': datetime.utcnow().isoformat()
        }
        
        logger.info(f"Data cataloging completed: {table_result['database']}.{table_result['table']}")
        
        # Prepare response
        response = {
            **event,  # Pass through original event
            'cataloging': cataloging_results
        }
        
        logger.info(f"Data cataloging completed successfully: {execution_id}")
        return response
        
    except CatalogingError as e:
        logger.error(f"Cataloging error: {str(e)}")
        raise e  # Re-raise to fail the Step Functions execution
    except Exception as e:
        logger.error(f"Unexpected error in data cataloging: {str(e)}")
        raise CatalogingError(f"Unexpected error: {str(e)}")