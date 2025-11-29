"""
Premium Features API
"""
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional, Dict
from datetime import datetime

from app.core.database import get_db
from app.core.security import get_current_user, get_current_premium_user
from app.models import User, Email, AutoReply, Lead
from app.services.ai_service import AIService
from app.services.crm_service import CRMService
from app.services.calendar_service import CalendarService

router = APIRouter()
ai_service = AIService()
crm_service = CRMService()
calendar_service = CalendarService()


# Request/Response Models

class AIAgentConfig(BaseModel):
    enabled: bool
    auto_reply_basic: bool = True
    auto_follow_up: bool = True
    ask_clarifications: bool = True


class AutoReplyRequest(BaseModel):
    email_id: int
    approve: bool
    custom_message: Optional[str] = None


class LeadSyncRequest(BaseModel):
    lead_ids: List[int]
    crm_provider: str  # hubspot, salesforce, notion, sheets


class MeetingProposal(BaseModel):
    email_id: int
    proposed_times: List[str]
    duration_minutes: int = 30
    platform: str = "zoom"  # zoom, meet, teams


# AI Agent Endpoints

@router.post("/ai-agent/configure")
async def configure_ai_agent(
    config: AIAgentConfig,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Configure autonomous AI agent settings"""
    
    current_user.ai_agent_enabled = config.enabled
    db.commit()
    
    return {
        "success": True,
        "ai_agent_enabled": current_user.ai_agent_enabled,
        "message": "AI Agent " + ("enabled" if config.enabled else "disabled")
    }


@router.get("/ai-agent/pending-replies")
async def get_pending_auto_replies(
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Get pending auto-replies awaiting approval"""
    
    pending_replies = db.query(AutoReply).filter(
        AutoReply.user_id == current_user.id,
        AutoReply.status == "pending"
    ).order_by(AutoReply.created_at.desc()).all()
    
    result = []
    for reply in pending_replies:
        email = db.query(Email).filter(Email.id == reply.email_id).first()
        result.append({
            "id": reply.id,
            "email": {
                "id": email.id,
                "subject": email.subject,
                "sender": email.sender,
                "received_at": email.received_at
            },
            "suggested_reply": reply.reply_text,
            "reply_type": reply.reply_type,
            "created_at": reply.created_at
        })
    
    return {
        "pending_replies": result,
        "count": len(result)
    }


@router.post("/ai-agent/approve-reply")
async def approve_auto_reply(
    request: AutoReplyRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Approve or reject an auto-reply"""
    
    reply = db.query(AutoReply).filter(
        AutoReply.email_id == request.email_id,
        AutoReply.user_id == current_user.id,
        AutoReply.status == "pending"
    ).first()
    
    if not reply:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reply not found"
        )
    
    if request.approve:
        reply.status = "approved"
        
        # Use custom message if provided
        if request.custom_message:
            reply.reply_text = request.custom_message
        
        # Send email in background
        background_tasks.add_task(send_email_reply, reply.email_id, reply.reply_text, db)
        reply.sent_at = datetime.utcnow()
        
        message = "Reply approved and sent"
    else:
        reply.status = "rejected"
        message = "Reply rejected"
    
    db.commit()
    
    return {
        "success": True,
        "message": message
    }


# Lead Detection & CRM Sync

@router.get("/leads")
async def get_detected_leads(
    status_filter: Optional[str] = None,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Get AI-detected leads"""
    
    query = db.query(Lead).filter(Lead.user_id == current_user.id)
    
    if status_filter:
        query = query.filter(Lead.status == status_filter)
    
    leads = query.order_by(Lead.created_at.desc()).all()
    
    result = []
    for lead in leads:
        email = db.query(Email).filter(Email.id == lead.email_id).first()
        result.append({
            "id": lead.id,
            "email": {
                "id": email.id,
                "subject": email.subject,
                "sender": email.sender
            },
            "lead_email": lead.lead_email,
            "lead_name": lead.lead_name,
            "company": lead.company,
            "lead_type": lead.lead_type,
            "confidence_score": lead.confidence_score,
            "status": lead.status,
            "synced_to_crm": lead.synced_to_crm,
            "created_at": lead.created_at
        })
    
    return {
        "leads": result,
        "total": len(result)
    }


@router.post("/leads/sync-to-crm")
async def sync_leads_to_crm(
    request: LeadSyncRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Sync leads to CRM platform"""
    
    leads = db.query(Lead).filter(
        Lead.id.in_(request.lead_ids),
        Lead.user_id == current_user.id
    ).all()
    
    if not leads:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No leads found"
        )
    
    # Sync in background
    background_tasks.add_task(
        crm_service.sync_leads,
        leads,
        request.crm_provider,
        current_user.id
    )
    
    return {
        "success": True,
        "message": f"Syncing {len(leads)} leads to {request.crm_provider}",
        "lead_count": len(leads)
    }


# Smart Calendar Scheduling

@router.get("/calendar/meeting-suggestions/{email_id}")
async def get_meeting_suggestions(
    email_id: int,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Get AI-generated meeting suggestions from email"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Extract meeting info using AI
    meeting_info = await ai_service.extract_meeting_info(email)
    
    if not meeting_info:
        return {
            "has_meeting": False,
            "message": "No meeting information detected in email"
        }
    
    # Get available time slots
    available_slots = await calendar_service.get_available_slots(
        current_user.id,
        days_ahead=7
    )
    
    return {
        "has_meeting": True,
        "extracted_info": meeting_info,
        "suggested_times": available_slots[:5]
    }


@router.post("/calendar/propose-meeting")
async def propose_meeting_times(
    proposal: MeetingProposal,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Send meeting proposal with time options"""
    
    email = db.query(Email).filter(
        Email.id == proposal.email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Generate meeting proposal email
    proposal_text = await ai_service.generate_meeting_proposal(
        email=email,
        times=proposal.proposed_times,
        duration=proposal.duration_minutes,
        platform=proposal.platform
    )
    
    # Send proposal in background
    background_tasks.add_task(
        send_email_reply,
        email.id,
        proposal_text,
        db
    )
    
    return {
        "success": True,
        "message": "Meeting proposal sent",
        "proposed_times": proposal.proposed_times
    }


# Advanced Spam Scanner

@router.post("/anti-spam/scan/{email_id}")
async def scan_email_for_threats(
    email_id: int,
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Advanced AI-powered spam and phishing detection"""
    
    email = db.query(Email).filter(
        Email.id == email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Perform advanced scan
    scan_result = await ai_service.detect_phishing(email)
    
    # Update email if phishing detected
    if scan_result["is_phishing"] and scan_result["confidence"] > 70:
        email.is_phishing = True
        email.is_spam = True
        db.commit()
    
    return {
        "email_id": email.id,
        "scan_result": scan_result
    }


@router.get("/anti-spam/threats")
async def get_detected_threats(
    current_user: User = Depends(get_current_premium_user),
    db: Session = Depends(get_db)
):
    """Get all detected spam/phishing emails"""
    
    threats = db.query(Email).filter(
        Email.user_id == current_user.id,
        or_(Email.is_spam == True, Email.is_phishing == True)
    ).order_by(Email.received_at.desc()).all()
    
    return {
        "threats": [
            {
                "id": t.id,
                "subject": t.subject,
                "sender": t.sender,
                "received_at": t.received_at,
                "is_spam": t.is_spam,
                "is_phishing": t.is_phishing
            }
            for t in threats
        ],
        "total": len(threats)
    }


# Helper function (to be implemented)
async def send_email_reply(email_id: int, reply_text: str, db: Session):
    """Send email reply via appropriate provider"""
    # Implementation depends on email provider integration
    pass