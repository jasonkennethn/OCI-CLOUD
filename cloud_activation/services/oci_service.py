"""
OCI Service – Handles Resource Manager direct APPLY operations.
"""

import os
import logging
import time

import oci
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger('cloud_activation')

# ── Job polling & retry config ──
POLL_INTERVAL_SECONDS = 15
MAX_POLL_ATTEMPTS = 120  # 30 minutes max wait
MAX_API_RETRIES = 3
RETRY_BACKOFF_SECONDS = 15


def _get_oci_config():
    """Build OCI config dict from environment variables."""
    private_key = os.getenv('OCI_API_PRIVATE_KEY', '')
    private_key = private_key.replace('\\n', '\n')

    return {
        'user': os.getenv('OCI_USER_OCID'),
        'fingerprint': os.getenv('OCI_FINGERPRINT'),
        'tenancy': os.getenv('OCI_TENANCY_OCID'),
        'region': os.getenv('OCI_REGION'),
        'key_content': private_key,
    }


def _get_resource_manager_client():
    """Create an OCI Resource Manager client with explicit retry control."""
    config = _get_oci_config()
    return oci.resource_manager.ResourceManagerClient(
        config,
        retry_strategy=oci.retry.NoneRetryStrategy(),
    )


def _is_retryable_error(exc: Exception) -> bool:
    """Return True if an OCI/network error is transient and safe to retry."""
    if isinstance(exc, oci.exceptions.ServiceError):
        return exc.status in (409, 429, 500, 502, 503, 504)
    return isinstance(exc, (oci.exceptions.RequestException, ConnectionError, TimeoutError))


def _wait_for_job(client, job_id):
    """
    Poll job status until it reaches a terminal state.
    Tolerates transient polling errors. Returns the final job object.
    """
    consecutive_errors = 0

    for attempt in range(MAX_POLL_ATTEMPTS):
        try:
            job = client.get_job(job_id).data
            consecutive_errors = 0
        except Exception as e:
            consecutive_errors += 1
            if _is_retryable_error(e) and consecutive_errors <= MAX_API_RETRIES:
                logger.warning(f"  Transient error polling job {job_id} ({consecutive_errors}/{MAX_API_RETRIES}): {e}")
                time.sleep(POLL_INTERVAL_SECONDS)
                continue
            raise

        status = job.lifecycle_state
        logger.info(f"  Polling job {job_id}: {status} (attempt {attempt + 1})")

        if status in ('SUCCEEDED', 'FAILED', 'CANCELED'):
            return job

        time.sleep(POLL_INTERVAL_SECONDS)

    raise TimeoutError(f"Job {job_id} did not complete within timeout")


def create_apply_job(stack_ocid: str) -> dict:
    """
    Create a direct AUTO_APPROVED APPLY job on the given stack without planning first.
    Retries transient OCI/network errors (e.g. 409 lock, 429, 5xx).
    Returns dict with 'job_id', 'status', 'display_name'.
    """
    apply_operation = oci.resource_manager.models.CreateApplyJobOperationDetails(
        execution_plan_strategy='AUTO_APPROVED',
    )

    apply_details = oci.resource_manager.models.CreateJobDetails(
        stack_id=stack_ocid,
        operation='APPLY',
        display_name='apply-job-auto',
        job_operation_details=apply_operation,
    )

    job = None
    client = None
    for attempt in range(1, MAX_API_RETRIES + 1):
        try:
            client = _get_resource_manager_client()
            logger.info(f"Creating direct AUTO_APPROVED APPLY job for stack {stack_ocid} (attempt {attempt}/{MAX_API_RETRIES})...")
            response = client.create_job(apply_details)
            job = response.data
            break
        except Exception as e:
            if _is_retryable_error(e) and attempt < MAX_API_RETRIES:
                delay = RETRY_BACKOFF_SECONDS * attempt
                logger.warning(f"Transient error creating APPLY job: {e}. Retrying in {delay}s...")
                time.sleep(delay)
            else:
                raise

    logger.info(f"Apply job created: {job.id} – waiting for completion...")
    final_job = _wait_for_job(client, job.id)

    result = {
        'job_id': final_job.id,
        'status': final_job.lifecycle_state,
        'display_name': final_job.display_name,
    }
    logger.info(f"Apply job result: {result}")
    return result
