
import uuid

import boto3
from botocore.config import Config

from app.config import settings

s3 = boto3.client(
    "s3",
    endpoint_url=settings.AWS_ENDPOINT_URL_S3,
    region_name=settings.AWS_REGION,
    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    config=Config(signature_version="s3v4")
)

def upload_pdf_and_get_url(pdf_bytes: bytes, path="tests") -> str:
    
    key = f"{path}/{uuid.uuid4().hex}.pdf"
    
    s3.put_object(
        Bucket=settings.BUCKET_NAME,
        Key=key,
        Body=pdf_bytes,
        ContentType="application/pdf"
    )
    
    return s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.BUCKET_NAME, "Key": key},
        ExpiresIn= 3600,
    )