"""
Database models for Zink
"""
from sqlalchemy import (
    Column, String, Integer, Boolean, DateTime, Text, 
    ForeignKey, JSON, Float, Enum as SQLEnum, Index, UniqueConstraint
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime
import enum

from app.core.database import Base


class PlanType(str, enum.Enum):
    FREE = "free"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"


class EmailPriority(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NOISE = "noise"


class EmailMood(str, enum.Enum):
    ANGRY = "angry"
    NEUTRAL = "neutral"
    POLITE = "polite"
    HAPPY = "happy"
    URGENT = "urgent"
    NEGOTIATION = "negotiation"


class EmailProvider(str, enum.Enum):
    GMAIL = "gmail"
    OUTLOOK = "outlook"


class RuleAction(str, enum.Enum):
    STAR = "star"
    ARCHIVE = "archive"
    DELETE = "delete"
    MOVE_TO_FOLDER = "move_to_folder"
    MARK_AS_READ = "mark_as_read"
    FLAG_AS_URGENT = "flag_as_urgent"
    ADD_TO_CALENDAR = "add_to_calendar"
    FORWARD = "forward"


# Models

class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255))
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    
    plan_type = Column(SQLEnum(PlanType), default=PlanType.FREE)
    stripe_customer_id = Column(String(255), unique=True)
    stripe_subscription_id = Column(String(255))
    
    daily_digest_enabled = Column(Boolean, default=True)
    daily_digest_hour = Column(Integer, default=18)
    
    ai_agent_enabled = Column(Boolean, default=False)
    auto_cleanup_enabled = Column(Boolean, default=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_login = Column(DateTime(timezone=True))
    
    # Relationships
    email_accounts = relationship("EmailAccount", back_populates="user", cascade="all, delete-orphan")
    emails = relationship("Email", back_populates="user", cascade="all, delete-orphan")
    rules = relationship("Rule", back_populates="user", cascade="all, delete-orphan")
    api_keys = relationship("APIKey", back_populates="user", cascade="all, delete-orphan")


class EmailAccount(Base):
    __tablename__ = "email_accounts"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    provider = Column(SQLEnum(EmailProvider), nullable=False)
    email_address = Column(String(255), nullable=False)
    
    # OAuth tokens (encrypted)
    access_token = Column(Text, nullable=False)
    refresh_token = Column(Text)
    token_expires_at = Column(DateTime(timezone=True))
    
    is_primary = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    
    last_sync = Column(DateTime(timezone=True))
    sync_status = Column(String(50), default="pending")
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="email_accounts")
    emails = relationship("Email", back_populates="email_account", cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint('user_id', 'email_address', name='unique_user_email'),
        Index('idx_user_provider', 'user_id', 'provider'),
    )


class Email(Base):
    __tablename__ = "emails"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    email_account_id = Column(Integer, ForeignKey("email_accounts.id"), nullable=False)
    
    # Email identifiers
    message_id = Column(String(255), unique=True, index=True, nullable=False)
    thread_id = Column(String(255), index=True)
    
    # Email content
    subject = Column(Text)
    sender = Column(String(255), index=True)
    sender_name = Column(String(255))
    recipients = Column(JSON)  # List of recipients
    cc = Column(JSON)
    bcc = Column(JSON)
    body_text = Column(Text)
    body_html = Column(Text)
    
    # AI Analysis
    priority = Column(SQLEnum(EmailPriority), index=True)
    priority_score = Column(Float, default=0.0)
    mood = Column(SQLEnum(EmailMood))
    
    summary = Column(Text)
    ai_tags = Column(JSON)  # AI-generated tags
    extracted_tasks = Column(JSON)
    is_newsletter = Column(Boolean, default=False)
    is_promotional = Column(Boolean, default=False)
    is_spam = Column(Boolean, default=False)
    is_phishing = Column(Boolean, default=False)
    is_lead = Column(Boolean, default=False)
    
    # Status
    is_read = Column(Boolean, default=False)
    is_starred = Column(Boolean, default=False)
    is_archived = Column(Boolean, default=False)
    is_deleted = Column(Boolean, default=False)
    
    # Metadata
    received_at = Column(DateTime(timezone=True), index=True)
    processed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Smart reply
    suggested_replies = Column(JSON)
    
    # Attachments
    has_attachments = Column(Boolean, default=False)
    attachments = Column(JSON)
    
    # Relationships
    user = relationship("User", back_populates="emails")
    email_account = relationship("EmailAccount", back_populates="emails")
    
    __table_args__ = (
        Index('idx_user_priority', 'user_id', 'priority'),
        Index('idx_user_received', 'user_id', 'received_at'),
        Index('idx_thread', 'thread_id'),
    )


class Rule(Base):
    __tablename__ = "rules"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    name = Column(String(255), nullable=False)
    description = Column(Text)
    
    # Rule conditions (JSON with logic)
    conditions = Column(JSON, nullable=False)
    # Example: {"sender": "boss@company.com", "subject_contains": "urgent"}
    
    # Rule actions
    action = Column(SQLEnum(RuleAction), nullable=False)
    action_params = Column(JSON)
    # Example: {"folder": "Important"}
    
    is_active = Column(Boolean, default=True)
    priority_order = Column(Integer, default=0)
    
    times_triggered = Column(Integer, default=0)
    last_triggered = Column(DateTime(timezone=True))
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="rules")
    
    __table_args__ = (
        Index('idx_user_active', 'user_id', 'is_active'),
    )


class DailyDigest(Base):
    __tablename__ = "daily_digests"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    date = Column(DateTime(timezone=True), nullable=False)
    
    summary = Column(Text)
    action_items = Column(JSON)
    waiting_threads = Column(JSON)
    extracted_tasks = Column(JSON)
    
    sent_at = Column(DateTime(timezone=True))
    is_sent = Column(Boolean, default=False)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        UniqueConstraint('user_id', 'date', name='unique_user_date_digest'),
        Index('idx_user_date', 'user_id', 'date'),
    )


class Lead(Base):
    __tablename__ = "leads"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    email_id = Column(Integer, ForeignKey("emails.id"), nullable=False)
    
    lead_email = Column(String(255), index=True)
    lead_name = Column(String(255))
    company = Column(String(255))
    
    lead_type = Column(String(50))  # client, quote, order, interested
    confidence_score = Column(Float)
    
    status = Column(String(50), default="new")  # new, contacted, qualified, converted
    
    # CRM sync
    synced_to_crm = Column(Boolean, default=False)
    crm_provider = Column(String(50))
    crm_id = Column(String(255))
    
    notes = Column(Text)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    __table_args__ = (
        Index('idx_user_status', 'user_id', 'status'),
    )


class AutoReply(Base):
    __tablename__ = "auto_replies"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    email_id = Column(Integer, ForeignKey("emails.id"), nullable=False)
    
    reply_text = Column(Text, nullable=False)
    reply_type = Column(String(50))  # quick, detailed, decline, meeting
    
    status = Column(String(50), default="pending")  # pending, approved, sent, rejected
    
    sent_at = Column(DateTime(timezone=True))
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index('idx_user_status', 'user_id', 'status'),
    )


class APIKey(Base):
    __tablename__ = "api_keys"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    key = Column(String(64), unique=True, index=True, nullable=False)
    name = Column(String(255), nullable=False)
    
    is_active = Column(Boolean, default=True)
    
    # Rate limiting per API key
    rate_limit_per_minute = Column(Integer, default=60)
    rate_limit_per_hour = Column(Integer, default=1000)
    
    last_used = Column(DateTime(timezone=True))
    usage_count = Column(Integer, default=0)
    
    expires_at = Column(DateTime(timezone=True))
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User", back_populates="api_keys")
    
    __table_args__ = (
        Index('idx_key_active', 'key', 'is_active'),
    )


class Analytics(Base):
    __tablename__ = "analytics"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    date = Column(DateTime(timezone=True), nullable=False, index=True)
    
    emails_received = Column(Integer, default=0)
    emails_sent = Column(Integer, default=0)
    emails_processed = Column(Integer, default=0)
    
    high_priority_count = Column(Integer, default=0)
    spam_blocked = Column(Integer, default=0)
    newsletters_filtered = Column(Integer, default=0)
    
    time_saved_minutes = Column(Integer, default=0)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        UniqueConstraint('user_id', 'date', name='unique_user_date_analytics'),
        Index('idx_user_date_analytics', 'user_id', 'date'),
    )