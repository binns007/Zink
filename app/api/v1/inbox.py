"""
Inbox management API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime

from app.core.database import get_db
from app.core.security import get_current_user, encrypt_token
from app.models import User, EmailAccount, EmailProvider
from app.services.gmail_service import GmailService
from app.services.outlook_service import OutlookService

router = APIRouter()


# Request/Response Models

class ConnectEmailRequest(BaseModel):
    provider: str  # gmail, outlook
    access_token: str
    refresh_token: Optional[str] = None
    email_address: EmailStr


class EmailAccountResponse(BaseModel):
    id: int
    provider: str
    email_address: str
    is_primary: bool
    is_active: bool
    last_sync: Optional[datetime]
    
    class Config:
        from_attributes = True


# Endpoints

@router.get("/accounts", response_model=List[EmailAccountResponse])
async def get_email_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all connected email accounts"""
    
    accounts = db.query(EmailAccount).filter(
        EmailAccount.user_id == current_user.id
    ).all()
    
    return accounts


@router.post("/accounts/connect", response_model=EmailAccountResponse, status_code=status.HTTP_201_CREATED)
async def connect_email_account(
    account_data: ConnectEmailRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Connect a new email account"""
    
    # Validate provider
    if account_data.provider not in ["gmail", "outlook"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid provider. Must be 'gmail' or 'outlook'"
        )
    
    # Check if account already exists
    existing = db.query(EmailAccount).filter(
        EmailAccount.user_id == current_user.id,
        EmailAccount.email_address == account_data.email_address
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email account already connected"
        )
    
    # Check plan limits
    account_count = db.query(EmailAccount).filter(
        EmailAccount.user_id == current_user.id
    ).count()
    
    from app.models import PlanType
    max_accounts = settings.FREE_PLAN_ACCOUNTS_LIMIT if current_user.plan_type == PlanType.FREE else settings.PREMIUM_PLAN_ACCOUNTS_LIMIT
    
    if account_count >= max_accounts:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account limit reached. Upgrade to premium for more accounts."
        )
    
    # Encrypt tokens
    encrypted_access = encrypt_token(account_data.access_token)
    encrypted_refresh = encrypt_token(account_data.refresh_token) if account_data.refresh_token else None
    
    # Create account
    new_account = EmailAccount(
        user_id=current_user.id,
        provider=EmailProvider[account_data.provider.upper()],
        email_address=account_data.email_address,
        access_token=encrypted_access,
        refresh_token=encrypted_refresh,
        is_primary=account_count == 0,  # First account is primary
        is_active=True,
        sync_status="pending"
    )
    
    db.add(new_account)
    db.commit()
    db.refresh(new_account)
    
    # Start initial sync in background
    background_tasks.add_task(sync_email_account, new_account.id, db)
    
    return new_account


@router.delete("/accounts/{account_id}")
async def disconnect_email_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Disconnect an email account"""
    
    account = db.query(EmailAccount).filter(
        EmailAccount.id == account_id,
        EmailAccount.user_id == current_user.id
    ).first()
    
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found"
        )
    
    # Delete account and associated emails
    db.delete(account)
    db.commit()
    
    return {"message": "Email account disconnected successfully"}


@router.post("/accounts/{account_id}/set-primary")
async def set_primary_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Set an account as primary"""
    
    account = db.query(EmailAccount).filter(
        EmailAccount.id == account_id,
        EmailAccount.user_id == current_user.id
    ).first()
    
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found"
        )
    
    # Unset all other accounts as primary
    db.query(EmailAccount).filter(
        EmailAccount.user_id == current_user.id
    ).update({"is_primary": False})
    
    # Set this account as primary
    account.is_primary = True
    db.commit()
    
    return {"message": "Primary account updated"}


@router.get("/settings")
async def get_inbox_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get inbox settings"""
    
    return {
        "daily_digest_enabled": current_user.daily_digest_enabled,
        "daily_digest_hour": current_user.daily_digest_hour,
        "ai_agent_enabled": current_user.ai_agent_enabled,
        "auto_cleanup_enabled": current_user.auto_cleanup_enabled
    }


@router.put("/settings")
async def update_inbox_settings(
    daily_digest_enabled: Optional[bool] = None,
    daily_digest_hour: Optional[int] = None,
    auto_cleanup_enabled: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update inbox settings"""
    
    if daily_digest_enabled is not None:
        current_user.daily_digest_enabled = daily_digest_enabled
    
    if daily_digest_hour is not None:
        if daily_digest_hour < 0 or daily_digest_hour > 23:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Hour must be between 0 and 23"
            )
        current_user.daily_digest_hour = daily_digest_hour
    
    if auto_cleanup_enabled is not None:
        current_user.auto_cleanup_enabled = auto_cleanup_enabled
    
    db.commit()
    
    return {"message": "Settings updated successfully"}


# Helper function (to be implemented)
async def sync_email_account(account_id: int, db: Session):
    """Background task to sync email account"""
    pass