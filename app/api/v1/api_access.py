"""
Developer API Access - Allow developers to use Zink's AI APIs
"""
from fastapi import APIRouter, Depends, HTTPException, status, Header
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta

from app.core.database import get_db
from app.core.security import get_current_user, generate_api_key, verify_api_key
from app.models import User, APIKey, Email
from app.services.ai_service import AIService

router = APIRouter()
ai_service = AIService()


# Request/Response Models

class CreateAPIKeyRequest(BaseModel):
    name: str
    expires_days: Optional[int] = 365


class APIKeyResponse(BaseModel):
    id: int
    key: str
    name: str
    is_active: bool
    created_at: datetime
    expires_at: Optional[datetime]
    last_used: Optional[datetime]
    usage_count: int


class EmailAnalysisRequest(BaseModel):
    subject: str
    sender: str
    body: str


class SummarizeRequest(BaseModel):
    text: str
    max_length: Optional[int] = 150


class DetectSpamRequest(BaseModel):
    subject: str
    sender: str
    body: str


class GenerateReplyAPIRequest(BaseModel):
    email_text: str
    reply_type: str = "quick"  # quick, detailed, decline, meeting


# API Key Management Endpoints

@router.post("/api-keys", response_model=APIKeyResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    request: CreateAPIKeyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new API key for developer access"""
    
    # Check if user has premium plan
    from app.models import PlanType
    if current_user.plan_type not in [PlanType.PREMIUM, PlanType.ENTERPRISE]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API access requires a premium subscription"
        )
    
    # Generate API key
    key = generate_api_key()
    
    # Calculate expiration
    expires_at = None
    if request.expires_days:
        expires_at = datetime.utcnow() + timedelta(days=request.expires_days)
    
    # Create API key record
    api_key = APIKey(
        user_id=current_user.id,
        key=key,
        name=request.name,
        is_active=True,
        expires_at=expires_at
    )
    
    db.add(api_key)
    db.commit()
    db.refresh(api_key)
    
    return api_key


@router.get("/api-keys", response_model=List[APIKeyResponse])
async def list_api_keys(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all API keys for current user"""
    
    keys = db.query(APIKey).filter(
        APIKey.user_id == current_user.id
    ).order_by(APIKey.created_at.desc()).all()
    
    return keys


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Revoke an API key"""
    
    api_key = db.query(APIKey).filter(
        APIKey.id == key_id,
        APIKey.user_id == current_user.id
    ).first()
    
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found"
        )
    
    api_key.is_active = False
    db.commit()
    
    return {"message": "API key revoked successfully"}


# Developer API Endpoints (require API key authentication)

async def get_user_from_api_key(
    x_api_key: str = Header(...),
    db: Session = Depends(get_db)
) -> User:
    """Verify API key and return user"""
    
    user = verify_api_key(x_api_key, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired API key"
        )
    
    return user


@router.post("/emails/analyze")
async def analyze_email_api(
    request: EmailAnalysisRequest,
    user: User = Depends(get_user_from_api_key),
    db: Session = Depends(get_db)
):
    """
    AI Email Analysis API
    
    Analyze an email and get:
    - Priority score
    - Mood detection
    - Summary
    - Tags
    - Spam/phishing detection
    """
    
    # Create temporary email object for analysis
    from app.models import Email as EmailModel
    
    temp_email = EmailModel(
        subject=request.subject,
        sender=request.sender,
        body_text=request.body,
        user_id=user.id,
        received_at=datetime.utcnow()
    )
    
    # Analyze with AI
    analysis = await ai_service.analyze_email(temp_email)
    
    return {
        "success": True,
        "analysis": analysis
    }


@router.post("/text/summarize")
async def summarize_text_api(
    request: SummarizeRequest,
    user: User = Depends(get_user_from_api_key)
):
    """
    AI Text Summarization API
    
    Summarize any text content
    """
    
    # Use AI service to summarize
    prompt = f"Summarize the following text in {request.max_length} words or less:\n\n{request.text}"
    
    summary = await ai_service._call_openai(
        prompt=prompt,
        system_message="You are an expert at creating concise summaries."
    )
    
    return {
        "success": True,
        "original_length": len(request.text),
        "summary": summary.strip(),
        "summary_length": len(summary.strip())
    }


@router.post("/spam/detect")
async def detect_spam_api(
    request: DetectSpamRequest,
    user: User = Depends(get_user_from_api_key),
    db: Session = Depends(get_db)
):
    """
    AI Spam/Phishing Detection API
    
    Detect spam and phishing attempts
    """
    
    # Create temporary email object
    from app.models import Email as EmailModel
    
    temp_email = EmailModel(
        subject=request.subject,
        sender=request.sender,
        body_text=request.body,
        user_id=user.id,
        received_at=datetime.utcnow()
    )
    
    # Detect phishing
    result = await ai_service.detect_phishing(temp_email)
    
    return {
        "success": True,
        "detection": result
    }


@router.post("/reply/generate")
async def generate_reply_api(
    request: GenerateReplyAPIRequest,
    user: User = Depends(get_user_from_api_key)
):
    """
    AI Reply Generator API
    
    Generate smart email replies
    """
    
    # Create temporary email object
    from app.models import Email as EmailModel
    
    temp_email = EmailModel(
        body_text=request.email_text,
        user_id=user.id,
        received_at=datetime.utcnow()
    )
    
    # Generate reply
    reply = await ai_service.generate_reply(temp_email, request.reply_type)
    
    return {
        "success": True,
        "reply": reply,
        "reply_type": request.reply_type
    }


@router.get("/usage")
async def get_api_usage(
    user: User = Depends(get_user_from_api_key),
    db: Session = Depends(get_db)
):
    """Get API usage statistics"""
    
    # Get all API keys for user
    keys = db.query(APIKey).filter(
        APIKey.user_id == user.id
    ).all()
    
    total_usage = sum(key.usage_count for key in keys)
    active_keys = sum(1 for key in keys if key.is_active)
    
    return {
        "user_id": user.id,
        "total_api_calls": total_usage,
        "active_keys": active_keys,
        "total_keys": len(keys)
    }


@router.get("/docs")
async def get_api_documentation():
    """Get API documentation"""
    
    return {
        "version": "1.0",
        "endpoints": {
            "analyze": {
                "method": "POST",
                "path": "/api/v1/developer/emails/analyze",
                "description": "Analyze email content with AI",
                "requires_auth": True
            },
            "summarize": {
                "method": "POST",
                "path": "/api/v1/developer/text/summarize",
                "description": "Summarize any text",
                "requires_auth": True
            },
            "detect_spam": {
                "method": "POST",
                "path": "/api/v1/developer/spam/detect",
                "description": "Detect spam and phishing",
                "requires_auth": True
            },
            "generate_reply": {
                "method": "POST",
                "path": "/api/v1/developer/reply/generate",
                "description": "Generate smart email replies",
                "requires_auth": True
            }
        },
        "authentication": {
            "type": "API Key",
            "header": "X-API-Key",
            "get_key": "POST /api/v1/developer/api-keys"
        },
        "rate_limits": {
            "free": "60 requests/minute",
            "premium": "1000 requests/minute"
        }
    }