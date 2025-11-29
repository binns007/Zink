"""
Analytics and insights API
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from datetime import datetime, timedelta
from typing import Dict, List

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User, Email, EmailPriority, Analytics

router = APIRouter()


@router.get("/dashboard")
async def get_dashboard_analytics(
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get dashboard analytics for the specified time period"""
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Total emails received
    total_emails = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.received_at >= start_date
    ).count()
    
    # Unread emails
    unread_count = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_read == False,
        Email.is_deleted == False
    ).count()
    
    # Emails by priority
    priority_breakdown = {}
    for priority in EmailPriority:
        count = db.query(Email).filter(
            Email.user_id == current_user.id,
            Email.priority == priority,
            Email.received_at >= start_date
        ).count()
        priority_breakdown[priority.value] = count
    
    # Spam/Phishing blocked
    threats_blocked = db.query(Email).filter(
        Email.user_id == current_user.id,
        and_(
            Email.received_at >= start_date,
            or_(Email.is_spam == True, Email.is_phishing == True)
        )
    ).count()
    
    # Newsletters filtered
    newsletters = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_newsletter == True,
        Email.received_at >= start_date
    ).count()
    
    # Response time (average time to read high priority emails)
    high_priority_read = db.query(
        func.avg(
            func.extract('epoch', Email.processed_at - Email.received_at)
        ).label('avg_response_time')
    ).filter(
        Email.user_id == current_user.id,
        Email.priority == EmailPriority.HIGH,
        Email.is_read == True,
        Email.received_at >= start_date
    ).scalar()
    
    avg_response_minutes = int(high_priority_read / 60) if high_priority_read else 0
    
    # Time saved estimate (30 seconds per filtered email)
    time_saved_minutes = int((threats_blocked + newsletters) * 0.5)
    
    return {
        "period_days": days,
        "total_emails": total_emails,
        "unread_count": unread_count,
        "priority_breakdown": priority_breakdown,
        "threats_blocked": threats_blocked,
        "newsletters_filtered": newsletters,
        "avg_response_time_minutes": avg_response_minutes,
        "time_saved": {
            "minutes": time_saved_minutes,
            "hours": round(time_saved_minutes / 60, 1),
            "days": round(time_saved_minutes / (60 * 24), 2)
        }
    }


@router.get("/trends")
async def get_email_trends(
    days: int = Query(30, ge=7, le=90),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get email volume trends over time"""
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    # Daily email counts
    daily_counts = db.query(
        func.date(Email.received_at).label('date'),
        func.count(Email.id).label('count')
    ).filter(
        Email.user_id == current_user.id,
        Email.received_at >= start_date
    ).group_by(
        func.date(Email.received_at)
    ).order_by('date').all()
    
    # Format for response
    trend_data = [
        {
            "date": str(row.date),
            "count": row.count
        }
        for row in daily_counts
    ]
    
    # Calculate average
    avg_per_day = sum(d['count'] for d in trend_data) / len(trend_data) if trend_data else 0
    
    return {
        "period_days": days,
        "daily_trends": trend_data,
        "average_per_day": round(avg_per_day, 1),
        "total": sum(d['count'] for d in trend_data)
    }


@router.get("/top-senders")
async def get_top_senders(
    limit: int = Query(10, ge=1, le=50),
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get top email senders"""
    
    start_date = datetime.utcnow() - timedelta(days=days)
    
    top_senders = db.query(
        Email.sender,
        Email.sender_name,
        func.count(Email.id).label('email_count')
    ).filter(
        Email.user_id == current_user.id,
        Email.received_at >= start_date,
        Email.is_deleted == False
    ).group_by(
        Email.sender,
        Email.sender_name
    ).order_by(
        func.count(Email.id).desc()
    ).limit(limit).all()
    
    return {
        "period_days": days,
        "top_senders": [
            {
                "email": sender.sender,
                "name": sender.sender_name or sender.sender,
                "count": sender.email_count
            }
            for sender in top_senders
        ]
    }


@router.get("/productivity")
async def get_productivity_metrics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get productivity metrics"""
    
    today = datetime.utcnow().date()
    week_ago = datetime.utcnow() - timedelta(days=7)
    month_ago = datetime.utcnow() - timedelta(days=30)
    
    # Emails processed today
    today_processed = db.query(Email).filter(
        Email.user_id == current_user.id,
        func.date(Email.processed_at) == today
    ).count()
    
    # Weekly inbox zero achievements
    weekly_inbox_zero = db.query(func.date(Email.processed_at)).filter(
        Email.user_id == current_user.id,
        Email.processed_at >= week_ago
    ).group_by(
        func.date(Email.processed_at)
    ).having(
        func.count(Email.id.filter(Email.is_read == False)) == 0
    ).count()
    
    # Average response time
    avg_response = db.query(
        func.avg(
            func.extract('epoch', Email.processed_at - Email.received_at)
        )
    ).filter(
        Email.user_id == current_user.id,
        Email.priority == EmailPriority.HIGH,
        Email.received_at >= month_ago
    ).scalar()
    
    return {
        "today_processed": today_processed,
        "weekly_inbox_zero_days": weekly_inbox_zero,
        "avg_response_time_hours": round(avg_response / 3600, 1) if avg_response else 0,
        "productivity_score": min(100, (today_processed * 2) + (weekly_inbox_zero * 10))
    }


@router.get("/export")
async def export_analytics(
    format: str = Query("json", regex="^(json|csv)$"),
    days: int = Query(30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Export analytics data"""
    
    # Fetch analytics records
    start_date = datetime.utcnow() - timedelta(days=days)
    
    analytics = db.query(Analytics).filter(
        Analytics.user_id == current_user.id,
        Analytics.date >= start_date
    ).order_by(Analytics.date).all()
    
    data = [
        {
            "date": str(a.date),
            "emails_received": a.emails_received,
            "emails_sent": a.emails_sent,
            "high_priority": a.high_priority_count,
            "spam_blocked": a.spam_blocked,
            "time_saved_minutes": a.time_saved_minutes
        }
        for a in analytics
    ]
    
    if format == "csv":
        # Convert to CSV format
        import csv
        import io
        
        output = io.StringIO()
        if data:
            writer = csv.DictWriter(output, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        
        return {
            "format": "csv",
            "data": output.getvalue()
        }
    
    return {
        "format": "json",
        "data": data
    }