"""
Configuration management for Zink
"""
from pydantic_settings import BaseSettings
from typing import List, Optional
from functools import lru_cache
import os


class Settings(BaseSettings):
    """Application settings"""
    
    # Application
    APP_NAME: str = "Zink"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    API_VERSION: str = "v1"
    
    # Security
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 8
    
    # CORS
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "https://zink.app",
        "https://www.zink.app"
    ]
    ALLOWED_HOSTS: List[str] = ["*"]
    
    # Database
    DATABASE_URL: str
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 40
    DB_POOL_TIMEOUT: int = 30
    DB_ECHO: bool = False
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_MAX_CONNECTIONS: int = 50
    
    # Email Providers
    GMAIL_CLIENT_ID: str
    GMAIL_CLIENT_SECRET: str
    GMAIL_REDIRECT_URI: str
    
    OUTLOOK_CLIENT_ID: str
    OUTLOOK_CLIENT_SECRET: str
    OUTLOOK_REDIRECT_URI: str
    
    # OpenAI / AI Service
    OPENAI_API_KEY: str
    OPENAI_MODEL: str = "gpt-4"
    OPENAI_MAX_TOKENS: int = 2000
    AI_TEMPERATURE: float = 0.7
    
    # Alternative: Anthropic Claude
    ANTHROPIC_API_KEY: Optional[str] = None
    ANTHROPIC_MODEL: str = "claude-sonnet-4-20250514"
    
    # Background Jobs
    ENABLE_BACKGROUND_JOBS: bool = True
    DAILY_DIGEST_HOUR: int = 18  # 6 PM
    AUTO_CLEANUP_DAYS: int = 30
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_PER_HOUR: int = 1000
    RATE_LIMIT_BURST: int = 10
    
    # Premium Features
    STRIPE_SECRET_KEY: str
    STRIPE_PUBLISHABLE_KEY: str
    STRIPE_WEBHOOK_SECRET: str
    
    PREMIUM_MONTHLY_PRICE_ID: str
    PREMIUM_YEARLY_PRICE_ID: str
    
    # CRM Integrations
    HUBSPOT_API_KEY: Optional[str] = None
    SALESFORCE_CLIENT_ID: Optional[str] = None
    SALESFORCE_CLIENT_SECRET: Optional[str] = None
    
    # Webhooks
    WEBHOOK_SECRET: str
    
    # Storage
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None
    AWS_S3_BUCKET: Optional[str] = None
    AWS_REGION: str = "us-east-1"
    
    # Monitoring
    SENTRY_DSN: Optional[str] = None
    ENABLE_SENTRY: bool = False
    
    # Feature Flags
    ENABLE_AI_AGENT: bool = True
    ENABLE_LEAD_DETECTOR: bool = True
    ENABLE_SMART_CALENDAR: bool = True
    ENABLE_API_ACCESS: bool = True
    
    # Limits
    FREE_PLAN_EMAIL_LIMIT: int = 1000
    FREE_PLAN_ACCOUNTS_LIMIT: int = 1
    PREMIUM_PLAN_EMAIL_LIMIT: int = 50000
    PREMIUM_PLAN_ACCOUNTS_LIMIT: int = 10
    
    # Email Processing
    BATCH_SIZE: int = 100
    MAX_THREAD_LENGTH: int = 50
    SUMMARY_MAX_LENGTH: int = 500
    
    # API Keys
    API_KEY_HEADER: str = "X-API-Key"
    
    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "allow"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()


settings = get_settings()