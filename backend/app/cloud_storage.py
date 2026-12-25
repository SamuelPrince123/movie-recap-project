"""Backblaze B2 cloud storage wrapper (S3-compatible API)."""
import os
from pathlib import Path

import boto3
from botocore.config import Config
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

B2_KEY_ID = os.getenv("B2_KEY_ID", "").strip()
B2_APPLICATION_KEY = os.getenv("B2_APPLICATION_KEY", "").strip()
B2_ENDPOINT = os.getenv("B2_ENDPOINT", "").strip()
B2_BUCKET_NAME = os.getenv("B2_BUCKET_NAME", "").strip()

SIGNED_URL_EXPIRES = 7 * 24 * 3600  # 7 days — maximum for SigV4 presigned URLs


def _region_from_endpoint(endpoint: str) -> str:
    parts = endpoint.split(".")
    if len(parts) >= 2 and parts[0] == "s3":
        return parts[1]
    return "us-east-1"


_client = None


def get_client():
    global _client
    if _client is None:
        if not (B2_KEY_ID and B2_APPLICATION_KEY and B2_ENDPOINT and B2_BUCKET_NAME):
            raise RuntimeError("B2 credentials not fully configured in backend/.env")
        _client = boto3.client(
            "s3",
            endpoint_url=f"https://{B2_ENDPOINT}",
            aws_access_key_id=B2_KEY_ID,
            aws_secret_access_key=B2_APPLICATION_KEY,
            region_name=_region_from_endpoint(B2_ENDPOINT),
            config=Config(signature_version="s3v4"),
        )
    return _client


def upload_file(local_path: Path, key: str) -> dict:
    """Upload local file to B2. Returns {'key', 'size_bytes'}."""
    client = get_client()
    size = local_path.stat().st_size
    client.upload_file(str(local_path), B2_BUCKET_NAME, key)
    return {"key": key, "size_bytes": size}


def generate_signed_url(key: str, expires_in: int = SIGNED_URL_EXPIRES) -> str:
    """Generate a presigned URL for a private-bucket file (max 7 days)."""
    client = get_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": B2_BUCKET_NAME, "Key": key},
        ExpiresIn=expires_in,
    )


def delete_file(key: str) -> None:
    client = get_client()
    client.delete_object(Bucket=B2_BUCKET_NAME, Key=key)


def list_objects(prefix: str = "") -> list:
    """List all objects in the bucket (paginated). Returns [{key, size, last_modified}]."""
    client = get_client()
    objects = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=B2_BUCKET_NAME, Prefix=prefix):
        for obj in page.get("Contents", []):
            objects.append({
                "key": obj["Key"],
                "size": obj["Size"],
                "last_modified": obj["LastModified"].isoformat(),
            })
    return objects

def object_exists(key: str) -> bool:
    """Return True if an object with this key exists in the bucket."""
    from botocore.exceptions import ClientError
    client = get_client()
    try:
        client.head_object(Bucket=B2_BUCKET_NAME, Key=key)
        return True
    except ClientError as e:
        code = str(e.response.get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchKey", "NotFound"):
            return False
        raise

