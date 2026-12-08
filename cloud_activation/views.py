"""
Views for Cloud Activation app.
"""

import json
from datetime import datetime, timedelta

import pytz
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .models import JobRun, AllocationStatus
from .services.log_service import get_recent_logs


def _get_schedule_info():
    """Calculate next 10-minute run times and time remaining."""
    ist = pytz.timezone('Asia/Kolkata')
    now = datetime.now(ist)
    base = now.replace(second=0, microsecond=0)
    next_min = ((base.minute // 10) + 1) * 10
    if next_min >= 60:
        next_slot = base.replace(minute=0) + timedelta(hours=1)
    else:
        next_slot = base.replace(minute=next_min)

    upcoming = []
    for i in range(4):
        run_time = next_slot + timedelta(minutes=10 * i)
        upcoming.append({
            'time': run_time,
            'label': run_time.strftime('%I:%M %p').lstrip('0'),
            'date': run_time.strftime('%d %b %Y'),
            'iso': run_time.isoformat(),
        })

    next_run = upcoming[0] if upcoming else None
    time_remaining = None
    if next_run:
        delta = next_run['time'] - now
        hours, remainder = divmod(int(delta.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        time_remaining = {
            'hours': hours,
            'minutes': minutes,
            'seconds': seconds,
            'total_seconds': int(delta.total_seconds()),
        }

    return {
        'upcoming': upcoming,
        'next_run': next_run,
        'time_remaining': time_remaining,
    }


def dashboard(request):
    """Main dashboard page."""
    status = AllocationStatus.load()
    recent_jobs = JobRun.objects.all()[:10]
    schedule = _get_schedule_info()

    context = {
        'status': status,
        'recent_jobs': recent_jobs,
        'schedule': schedule,
        'next_run_iso': schedule['next_run']['iso'] if schedule['next_run'] else None,
        'logs': get_recent_logs(),
    }
    return render(request, 'dashboard.html', context)


def api_status(request):
    """API endpoint returning current status as JSON."""
    status = AllocationStatus.load()
    schedule = _get_schedule_info()
    recent_jobs = JobRun.objects.all()[:5]

    jobs_data = [
        {
            'id': job.id,
            'status': job.status,
            'started_at': job.started_at.isoformat() if job.started_at else None,
            'completed_at': job.completed_at.isoformat() if job.completed_at else None,
            'plan_job_ocid': job.plan_job_ocid,
            'apply_job_ocid': job.apply_job_ocid,
            'error_message': job.error_message,
            'email_sent': job.email_sent,
        }
        for job in recent_jobs
    ]

    return JsonResponse({
        'is_allocated': status.is_allocated,
        'allocated_at': status.allocated_at.isoformat() if status.allocated_at else None,
        'last_attempt_at': status.last_attempt_at.isoformat() if status.last_attempt_at else None,
        'last_attempt_status': status.last_attempt_status,
        'total_attempts': status.total_attempts,
        'scheduler_active': status.scheduler_active,
        'schedule': {
            'next_run': schedule['next_run']['iso'] if schedule['next_run'] else None,
            'next_run_label': schedule['next_run']['label'] if schedule['next_run'] else None,
            'time_remaining': schedule['time_remaining'],
            'upcoming': [
                {'time': u['iso'], 'label': u['label'], 'date': u['date']}
                for u in schedule['upcoming']
            ],
        },
        'recent_jobs': jobs_data,
        'logs': get_recent_logs(),
    })
