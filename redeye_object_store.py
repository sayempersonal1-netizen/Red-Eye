"""Local or S3-compatible object storage for large RED EYE raster artifacts."""
import os
from pathlib import Path
from uuid import uuid4


def _setting(name, default=None):
    value = os.getenv(name)
    if value not in (None, ""):
        return value
    try:
        import streamlit as st
        value = st.secrets.get(name)
    except Exception:
        value = None
    return value if value not in (None, "") else default


class ObjectStore:
    def __init__(self, local_root=None, bucket=None, endpoint_url=None,
                 access_key=None, secret_key=None, region=None):
        self.bucket = bucket or _setting("REDEYE_S3_BUCKET")
        self.endpoint_url = endpoint_url or _setting("REDEYE_S3_ENDPOINT")
        self.local_root = Path(local_root or _setting("REDEYE_OBJECT_DIR", "data/objects"))
        self._client = None
        if self.bucket:
            import boto3
            self._client = boto3.client("s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=access_key or _setting("REDEYE_S3_ACCESS_KEY"),
                aws_secret_access_key=secret_key or _setting("REDEYE_S3_SECRET_KEY"),
                region_name=region or _setting("AWS_REGION", "us-east-1"))

    @property
    def backend(self):
        return "s3" if self._client else "local"

    def put_bytes(self, content, key=None, content_type="application/octet-stream"):
        key = key or f"artifacts/{uuid4().hex}"
        if self._client:
            self._client.put_object(Bucket=self.bucket, Key=key, Body=content,
                                    ContentType=content_type)
            return {"backend": "s3", "bucket": self.bucket, "key": key}
        path = self.local_root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return {"backend": "local", "path": str(path)}

    def get_bytes(self, reference):
        if reference.get("backend") == "s3":
            response = self._client.get_object(Bucket=reference["bucket"], Key=reference["key"])
            return response["Body"].read()
        return Path(reference["path"]).read_bytes()
