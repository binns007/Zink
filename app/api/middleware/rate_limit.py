"""
Rate limiting middleware
"""
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from typing import Callable
import time
import logging

from app.core.redis import redis_client
from app.core.config import settings

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware using Redis"""
    
    async def dispatch(self, request: Request, call_next: Callable):
        # Skip rate limiting for health checks
        if request.url.path in ["/health", "/"]:
            return await call_next(request)
        
        # Get client identifier (IP or API key)
        client_id = self._get_client_id(request)
        
        # Check rate limit
        is_allowed, remaining = await self._check_rate_limit(client_id)
        
        if not is_allowed:
            logger.warning(f"Rate limit exceeded for client: {client_id}")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
                headers={"X-Rate-Limit-Remaining": "0"}
            )
        
        # Process request
        response = await call_next(request)
        
        # Add rate limit headers
        response.headers["X-Rate-Limit-Remaining"] = str(remaining)
        response.headers["X-Rate-Limit-Limit"] = str(settings.RATE_LIMIT_PER_MINUTE)
        
        return response
    
    def _get_client_id(self, request: Request) -> str:
        """Get client identifier from request"""
        # Check for API key first
        api_key = request.headers.get(settings.API_KEY_HEADER)
        if api_key:
            return f"api_key:{api_key}"
        
        # Fall back to IP address
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            client_ip = forwarded.split(",")[0].strip()
        else:
            client_ip = request.client.host if request.client else "unknown"
        
        return f"ip:{client_ip}"
    
    async def _check_rate_limit(self, client_id: str) -> tuple[bool, int]:
        """
        Check if client has exceeded rate limit
        Returns: (is_allowed, remaining_requests)
        """
        try:
            # Key for rate limiting
            minute_key = f"rate_limit:minute:{client_id}:{int(time.time() / 60)}"
            hour_key = f"rate_limit:hour:{client_id}:{int(time.time() / 3600)}"
            
            # Get current counts
            minute_count = await redis_client.get(minute_key) or 0
            hour_count = await redis_client.get(hour_key) or 0
            
            minute_count = int(minute_count)
            hour_count = int(hour_count)
            
            # Check limits
            if minute_count >= settings.RATE_LIMIT_PER_MINUTE:
                return False, 0
            
            if hour_count >= settings.RATE_LIMIT_PER_HOUR:
                return False, 0
            
            # Increment counters
            pipe = await redis_client.client.pipeline()
            await pipe.incr(minute_key)
            await pipe.expire(minute_key, 60)
            await pipe.incr(hour_key)
            await pipe.expire(hour_key, 3600)
            await pipe.execute()
            
            remaining = min(
                settings.RATE_LIMIT_PER_MINUTE - minute_count - 1,
                settings.RATE_LIMIT_PER_HOUR - hour_count - 1
            )
            
            return True, max(0, remaining)
            
        except Exception as e:
            logger.error(f"Rate limit check failed: {e}")
            # Allow request if rate limiting fails
            return True, settings.RATE_LIMIT_PER_MINUTE