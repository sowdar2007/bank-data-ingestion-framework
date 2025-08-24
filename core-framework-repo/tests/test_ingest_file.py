"""
Unit tests for ingest_file.py
"""
import json
import os
import pytest
from unittest.mock import Mock, patch, MagicMock
from moto import mock_s3, mock_stepfunctions
import boto3

# Add src to path for imports
import sys
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'src'))

import ingest_file


class TestIngestionFunctions:
    """Test cases for file ingestion functions."""

    @mock_s3
    def test_get_pipeline_config_success(self):
        """Test successful pipeline configuration retrieval."""
        # Setup mock S3
        s3_client = boto3.client('s3', region_name='us-east-1')
        bucket_name = 'test-config-bucket'
        s3_client.create_bucket(Bucket=bucket_name)
        
        # Mock config content
        config_content = """
        line_of_business: retail_bank
        service_domain: consumer_finance
        crew: data_engineering
        squad: ingestion_team
        configuration_item: customer_transactions
        source_file_format: csv
        schema_file_path: s3://test-bucket/schema.json
        """
        
        s3_client.put_object(
            Bucket=bucket_name,
            Key='config/test_config.yaml',
            Body=config_content
        )
        
        # Test function
        config_path = f's3://{bucket_name}/config/test_config.yaml'
        result = ingest_file.get_pipeline_config(config_path)
        
        assert result['line_of_business'] == 'retail_bank'
        assert result['service_domain'] == 'consumer_finance'
        assert 'schema_file_path' in result

    @mock_s3
    def test_get_pipeline_config_missing_file(self):
        """Test pipeline config retrieval with missing file."""
        s3_client = boto3.client('s3', region_name='us-east-1')
        bucket_name = 'test-config-bucket'
        s3_client.create_bucket(Bucket=bucket_name)
        
        config_path = f's3://{bucket_name}/config/nonexistent.yaml'
        
        with pytest.raises(ingest_file.IngestionError):
            ingest_file.get_pipeline_config(config_path)

    def test_create_execution_context(self):
        """Test execution context creation."""
        # Mock S3 event
        s3_event = {
            's3': {
                'bucket': {'name': 'test-bucket'},
                'object': {
                    'key': 'test/file.csv',
                    'size': 1024,
                    'eTag': 'test-etag'
                }
            }
        }
        
        # Mock config
        config = {
            'line_of_business': 'retail_bank',
            'service_domain': 'consumer_finance',
            'crew': 'data_engineering',
            'squad': 'ingestion_team',
            'configuration_item': 'customer_transactions',
            'source_file_format': 'csv',
            'schema_file_path': 's3://test-bucket/schema.json'
        }
        
        # Set environment variables
        with patch.dict(os.environ, {'ENVIRONMENT_NAME': 'test-env'}):
            result = ingest_file.create_execution_context(s3_event, config)
        
        assert 'execution_id' in result
        assert result['environment'] == 'test-env'
        assert result['source']['bucket'] == 'test-bucket'
        assert result['source']['key'] == 'test/file.csv'
        assert result['pipeline']['line_of_business'] == 'retail_bank'

    @mock_stepfunctions
    def test_start_step_functions_execution(self):
        """Test Step Functions execution start."""
        # Setup mock Step Functions
        sf_client = boto3.client('stepfunctions', region_name='us-east-1')
        
        # Create a mock state machine
        definition = {
            "Comment": "Test state machine",
            "StartAt": "HelloWorld",
            "States": {
                "HelloWorld": {"Type": "Succeed"}
            }
        }
        
        sm_response = sf_client.create_state_machine(
            name='test-state-machine',
            definition=json.dumps(definition),
            roleArn='arn:aws:iam::123456789012:role/test-role'
        )
        
        # Mock execution context
        context = {
            'execution_id': 'test-execution-id',
            'source': {
                'bucket': 'test-bucket',
                'key': 'test/file.csv'
            },
            'pipeline': {
                'line_of_business': 'retail_bank',
                'service_domain': 'consumer_finance'
            }
        }
        
        # Set environment variable
        with patch.dict(os.environ, {'STATE_MACHINE_ARN': sm_response['stateMachineArn']}):
            result = ingest_file.start_step_functions_execution(context)
        
        assert 'arn:aws:states:' in result

    @mock_s3
    @mock_stepfunctions
    def test_lambda_handler_success(self):
        """Test successful lambda handler execution."""
        # Setup mocks
        s3_client = boto3.client('s3', region_name='us-east-1')
        sf_client = boto3.client('stepfunctions', region_name='us-east-1')
        
        # Create S3 buckets
        config_bucket = 'test-config-bucket'
        s3_client.create_bucket(Bucket=config_bucket)
        
        # Create config file
        config_content = """
        line_of_business: retail_bank
        service_domain: consumer_finance
        crew: data_engineering
        squad: ingestion_team
        configuration_item: customer_transactions
        source_file_format: csv
        schema_file_path: s3://test-bucket/schema.json
        """
        
        s3_client.put_object(
            Bucket=config_bucket,
            Key='config/file_config.yaml',
            Body=config_content
        )
        
        # Create state machine
        definition = {
            "Comment": "Test state machine",
            "StartAt": "HelloWorld",
            "States": {
                "HelloWorld": {"Type": "Succeed"}
            }
        }
        
        sm_response = sf_client.create_state_machine(
            name='test-state-machine',
            definition=json.dumps(definition),
            roleArn='arn:aws:iam::123456789012:role/test-role'
        )
        
        # Mock S3 event
        event = {
            'Records': [{
                's3': {
                    'bucket': {'name': 'test-raw-bucket'},
                    'object': {
                        'key': 'data/file.csv',
                        'size': 1024,
                        'eTag': 'test-etag'
                    }
                }
            }]
        }
        
        # Set environment variables
        env_vars = {
            'STATE_MACHINE_ARN': sm_response['stateMachineArn'],
            'CONFIG_BUCKET': config_bucket,
            'ENVIRONMENT_NAME': 'test-env'
        }
        
        with patch.dict(os.environ, env_vars):
            result = ingest_file.lambda_handler(event, {})
        
        assert result['statusCode'] == 200
        assert 'results' in result['body']
        assert len(result['body']['results']) == 1

    def test_lambda_handler_invalid_event(self):
        """Test lambda handler with invalid event."""
        event = {}  # Empty event
        
        result = ingest_file.lambda_handler(event, {})
        
        assert result['statusCode'] == 200
        assert result['body']['message'] == "Processed 0 file(s)"


if __name__ == '__main__':
    pytest.main([__file__])