"""
Viral Features API - Product Hunt friendly features
"""
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import and_, func
from pydantic import BaseModel
from typing import List, Dict, Optional
from datetime import datetime, timedelta

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User, Email, EmailPriority
from app.services.ai_service import AIService
from app.services.cleanup_service import CleanupService

router = APIRouter()
ai_service = AIService()
cleanup_service = CleanupService()


# Response Models

class InboxZeroResponse(BaseModel):
    success: bool
    stats: Dict
    summary: str


class NewsletterAnalysis(BaseModel):
    newsletters: List[Dict]
    total_count: int
    monthly_count: int
    top_time_wasters: List[Dict]
    suggested_unsubscribes: List[str]


class RetroactiveCleanupResponse(BaseModel):
    success: bool
    emails_processed: int
    emails_archived: int
    emails_deleted: int
    history_summary: str
    time_period: str


class EmailMoodResponse(BaseModel):
    email_id: int
    mood: str
    confidence: float
    explanation: str


# Endpoints

@router.post("/inbox-zero", response_model=InboxZeroResponse)
async def inbox_zero_60_seconds(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    🔥 VIRAL FEATURE: Inbox Zero in 60 Seconds
    
    One magical button that:
    - Deletes noise
    - Sorts everything
    - Summarizes unread
    - Highlights urgent
    """
    
    start_time = datetime.utcnow()
    
    # Get all unread emails
    unread_emails = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_read == False,
        Email.is_deleted == False
    ).all()
    
    stats = {
        "processed": 0,
        "deleted": 0,
        "archived": 0,
        "starred": 0,
        "high_priority": 0
    }
    
    for email in unread_emails:
        stats["processed"] += 1
        
        # Delete noise
        if email.priority == EmailPriority.NOISE or email.is_promotional or email.is_newsletter:
            email.is_deleted = True
            stats["deleted"] += 1
        
        # Archive medium/low priority
        elif email.priority in [EmailPriority.MEDIUM, EmailPriority.LOW]:
            email.is_archived = True
            email.is_read = True
            stats["archived"] += 1
        
        # Star high priority
        elif email.priority == EmailPriority.HIGH:
            email.is_starred = True
            stats["starred"] += 1
            stats["high_priority"] += 1
    
    db.commit()
    
    # Generate AI summary
    high_priority_emails = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.priority == EmailPriority.HIGH,
        Email.is_read == False
    ).limit(10).all()
    
    summary = await ai_service.generate_inbox_summary(high_priority_emails)
    
    elapsed = (datetime.utcnow() - start_time).total_seconds()
    
    return {
        "success": True,
        "stats": {
            **stats,
            "time_taken_seconds": round(elapsed, 2)
        },
        "summary": summary
    }


@router.get("/email-mood/{email_id}", response_model=EmailMoodResponse)
async def check_email_mood(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    🔥 VIRAL FEATURE: Email Mood Check
    
    AI displays emotional tone:
    - Angry, Neutral, Polite, Happy, Urgent, Negotiation
    """
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Get or analyze mood
    if not email.mood:
        analysis = await ai_service.analyze_email(email)
        email.mood = analysis.get("mood", "neutral")
        db.commit()
    
    # Get explanation
    explanation = {
        "angry": "This email contains frustrated or angry language",
        "neutral": "This email has a neutral, professional tone",
        "polite": "This email is courteous and respectful",
        "happy": "This email expresses positive emotions",
        "urgent": "This email conveys urgency and time sensitivity",
        "negotiation": "This email involves negotiation or bargaining"
    }.get(email.mood, "Neutral tone detected")
    
    return {
        "email_id": email.id,
        "mood": email.mood,
        "confidence": 0.85,
        "explanation": explanation
    }


@router.post("/retroactive-cleanup", response_model=RetroactiveCleanupResponse)
async def retroactive_cleanup(
    start_year: int = 2010,
    end_year: int = 2025,
    background_tasks: BackgroundTasks = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    🔥 VIRAL FEATURE: Retroactive Cleanup
    
    Clean your inbox from 2010-2025:
    - Archive unnecessary emails
    - Build AI-generated history summary
    - Great for before/after GIFs on Product Hunt
    """
    
    start_date = datetime(start_year, 1, 1)
    end_date = datetime(end_year, 12, 31)
    
    # Get old emails
    old_emails = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.received_at >= start_date,
        Email.received_at <= end_date,
        Email.is_deleted == False
    ).all()
    
    stats = {
        "processed": len(old_emails),
        "archived": 0,
        "deleted": 0
    }
    
    for email in old_emails:
        # Delete promotional/newsletter/spam
        if email.is_promotional or email.is_newsletter or email.is_spam:
            email.is_deleted = True
            stats["deleted"] += 1
        # Archive low priority old emails
        elif email.priority in [EmailPriority.LOW, EmailPriority.NOISE]:
            email.is_archived = True
            stats["archived"] += 1
    
    db.commit()
    
    # Generate history summary
    summary = await cleanup_service.generate_cleanup_summary(
        old_emails, 
        start_year, 
        end_year
    )
    
    return {
        "success": True,
        "emails_processed": stats["processed"],
        "emails_archived": stats["archived"],
        "emails_deleted": stats["deleted"],
        "history_summary": summary,
        "time_period": f"{start_year}-{end_year}"
    }


@router.get("/newsletter-flood", response_model=NewsletterAnalysis)
async def stop_newsletter_flood(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    🔥 VIRAL FEATURE: Stop the Newsletter Flood
    
    Shows:
    - All newsletters
    - Monthly count
    - Unsubscribe suggestions
    - Top time-wasters
    """
    
    # Get all newsletters
    newsletters = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_newsletter == True,
        Email.is_deleted == False
    ).all()
    
    # Group by sender
    sender_counts = {}
    for email in newsletters:
        sender = email.sender
        if sender not in sender_counts:
            sender_counts[sender] = {
                "sender": sender,
                "sender_name": email.sender_name or sender,
                "count": 0,
                "first_received": email.received_at,
                "last_received": email.received_at
            }
        sender_counts[sender]["count"] += 1
        if email.received_at > sender_counts[sender]["last_received"]:
            sender_counts[sender]["last_received"] = email.received_at
    
    # Sort by count
    top_newsletters = sorted(
        sender_counts.values(),
        key=lambda x: x["count"],
        reverse=True
    )
    
    # Calculate monthly rate
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_newsletters = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_newsletter == True,
        Email.received_at >= thirty_days_ago
    ).count()
    
    # Suggest unsubscribes (newsletters with >20 emails per month)
    suggested_unsubscribes = [
        item["sender"] 
        for item in top_newsletters 
        if item["count"] > 20
    ]
    
    return {
        "newsletters": top_newsletters[:20],
        "total_count": len(newsletters),
        "monthly_count": recent_newsletters,
        "top_time_wasters": top_newsletters[:5],
        "suggested_unsubscribes": suggested_unsubscribes[:10]
    }


@router.get("/inbox-stats", response_model=Dict)
async def get_inbox_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get comprehensive inbox statistics for viral sharing
    """
    
    # Total emails
    total_emails = db.query(Email).filter(
        Email.user_id == current_user.id
    ).count()
    
    # Unread count
    unread = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_read == False,
        Email.is_deleted == False
    ).count()
    
    # By priority
    priority_stats = {}
    for priority in EmailPriority:
        count = db.query(Email).filter(
            Email.user_id == current_user.id,
            Email.priority == priority,
            Email.is_deleted == False
        ).count()
        priority_stats[priority.value] = count
    
    # Spam blocked
    spam_blocked = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_spam == True
    ).count()
    
    # Time saved (estimate: 30 sec per email avoided)
    time_saved_minutes = int((spam_blocked + priority_stats.get("noise", 0)) * 0.5)
    
    return {
        "total_emails": total_emails,
        "unread_count": unread,
        "priority_breakdown": priority_stats,
        "spam_blocked": spam_blocked,
        "time_saved_minutes": time_saved_minutes,
        "time_saved_hours": round(time_saved_minutes / 60, 1)
    }


@router.post("/batch-action")
async def batch_email_action(
    action: str,
    email_ids: List[int],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Perform batch actions on multiple emails
    Actions: read, unread, star, unstar, archive, delete
    """
    
    valid_actions = ["read", "unread", "star", "unstar", "archive", "delete"]
    if action not in valid_actions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid action. Must be one of: {', '.join(valid_actions)}"
        )
    
    emails = db.query(Email).filter(
        Email.id.in_(email_ids),
        Email.user_id == current_user.id
    ).all()
    
    for email in emails:
        if action == "read":
            email.is_read = True
        elif action == "unread":
            email.is_read = False
        elif action == "star":
            email.is_starred = True
        elif action == "unstar":
            email.is_starred = False
        elif action == "archive":
            email.is_archived = True
        elif action == "delete":
            email.is_deleted = True
    
    db.commit()
    
    return {
        "success": True,
        "action": action,
        "affected_emails": len(emails)
    }