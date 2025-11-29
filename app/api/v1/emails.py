"""
Email management API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_, or_
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User, Email, EmailPriority, EmailMood, EmailAccount
from app.services.ai_service import AIService
from app.services.email_sync import sync_email_account

router = APIRouter()
ai_service = AIService()


# Request/Response Models

class EmailResponse(BaseModel):
    id: int
    message_id: str
    subject: Optional[str]
    sender: str
    sender_name: Optional[str]
    body_text: Optional[str]
    priority: str
    priority_score: float
    mood: Optional[str]
    summary: Optional[str]
    is_read: bool
    is_starred: bool
    is_archived: bool
    received_at: datetime
    ai_tags: Optional[List[str]]
    suggested_replies: Optional[List[dict]]
    has_attachments: bool
    
    class Config:
        from_attributes = True


class EmailListResponse(BaseModel):
    emails: List[EmailResponse]
    total: int
    page: int
    page_size: int


class EmailSummaryRequest(BaseModel):
    thread_id: str


class GenerateReplyRequest(BaseModel):
    email_id: int
    reply_type: str  # quick, detailed, decline, meeting


# Endpoints

@router.get("/", response_model=EmailListResponse)
async def get_emails(
    priority: Optional[str] = Query(None, description="Filter by priority"),
    is_read: Optional[bool] = None,
    is_starred: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get user's emails with filtering and pagination"""
    
    # Build query
    query = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.is_deleted == False
    )
    
    # Apply filters
    if priority:
        query = query.filter(Email.priority == priority)
    
    if is_read is not None:
        query = query.filter(Email.is_read == is_read)
    
    if is_starred is not None:
        query = query.filter(Email.is_starred == is_starred)
    
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                Email.subject.ilike(search_term),
                Email.sender.ilike(search_term),
                Email.body_text.ilike(search_term)
            )
        )
    
    # Get total count
    total = query.count()
    
    # Apply pagination and ordering
    emails = query.order_by(desc(Email.received_at)).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    
    return {
        "emails": emails,
        "total": total,
        "page": page,
        "page_size": page_size
    }


@router.get("/{email_id}", response_model=EmailResponse)
async def get_email(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific email"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Mark as read
    if not email.is_read:
        email.is_read = True
        db.commit()
        db.refresh(email)
    
    return email


@router.post("/{email_id}/star")
async def star_email(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Star an email"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    email.is_starred = not email.is_starred
    db.commit()
    
    return {"message": "Email starred" if email.is_starred else "Email unstarred"}


@router.post("/{email_id}/archive")
async def archive_email(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Archive an email"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    email.is_archived = not email.is_archived
    db.commit()
    
    return {"message": "Email archived" if email.is_archived else "Email unarchived"}


@router.delete("/{email_id}")
async def delete_email(
    email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete an email (soft delete)"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    email.is_deleted = True
    db.commit()
    
    return {"message": "Email deleted"}


@router.post("/{email_id}/mark-read")
async def mark_as_read(
    email_id: int,
    is_read: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mark email as read/unread"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    email.is_read = is_read
    db.commit()
    
    return {"message": f"Email marked as {'read' if is_read else 'unread'}"}


@router.post("/thread-summary", response_model=dict)
async def get_thread_summary(
    request: EmailSummaryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get AI summary of email thread"""
    
    # Get all emails in thread
    thread_emails = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.thread_id == request.thread_id
    ).order_by(Email.received_at).all()
    
    if not thread_emails:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found"
        )
    
    # Generate summary using AI
    summary = await ai_service.summarize_thread(thread_emails)
    
    return {
        "thread_id": request.thread_id,
        "summary": summary,
        "email_count": len(thread_emails),
        "participants": list(set([e.sender for e in thread_emails]))
    }


@router.post("/generate-reply", response_model=dict)
async def generate_reply(
    request: GenerateReplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Generate AI-powered reply suggestions"""
    
    email = db.query(Email).filter(
        Email.id == request.email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Generate reply using AI
    reply = await ai_service.generate_reply(
        email=email,
        reply_type=request.reply_type
    )
    
    return {
        "email_id": email.id,
        "reply_type": request.reply_type,
        "suggested_reply": reply
    }


@router.post("/sync")
async def sync_emails(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Trigger email sync for all connected accounts"""
    
    accounts = db.query(EmailAccount).filter(
        EmailAccount.user_id == current_user.id,
        EmailAccount.is_active == True
    ).all()
    
    if not accounts:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No email accounts connected"
        )
    
    # Start sync in background
    for account in accounts:
        background_tasks.add_task(sync_email_account, account.id, db)
    
    return {
        "message": "Email sync started",
        "accounts": len(accounts)
    }


@router.get("/priority/{priority_level}")
async def get_emails_by_priority(
    priority_level: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get emails filtered by priority level"""
    
    # Validate priority level
    valid_priorities = ["high", "medium", "low", "noise"]
    if priority_level not in valid_priorities:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid priority. Must be one of: {', '.join(valid_priorities)}"
        )
    
    query = db.query(Email).filter(
        Email.user_id == current_user.id,
        Email.priority == priority_level,
        Email.is_deleted == False
    )
    
    total = query.count()
    emails = query.order_by(desc(Email.received_at)).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    
    return {
        "emails": emails,
        "priority": priority_level,
        "total": total,
        "page": page,
        "page_size": page_size
    }