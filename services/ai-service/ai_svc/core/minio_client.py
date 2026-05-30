import os
import boto3
import logging
from botocore.exceptions import ClientError
from typing import Optional

logger = logging.getLogger(__name__)

S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "http://localhost:9000")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "vibe_admin")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY", "vibe_password")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME", "vibe-wardrobe")

def get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT_URL,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
        region_name="us-east-1",
    )

def download_from_s3(object_key: str) -> Optional[bytes]:
    """Downloads a file from S3/MinIO and returns the bytes."""
    s3_client = get_s3_client()
    try:
        response = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=object_key)
        return response['Body'].read()
    except ClientError as e:
        logger.error(f"Failed to download from S3: {e}")
        return None

def upload_to_s3(file_bytes: bytes, object_name: str, content_type: str = "image/jpeg") -> Optional[str]:
    """Uploads a file to S3/MinIO and returns the public URL."""
    s3_client = get_s3_client()
    try:
        s3_client.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=object_name,
            Body=file_bytes,
            ContentType=content_type,
        )
        return f"{S3_ENDPOINT_URL}/{S3_BUCKET_NAME}/{object_name}"
    except ClientError as e:
        logger.error(f"Failed to upload to S3: {e}")
        return None
