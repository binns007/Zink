"""
Webhooks API - Handle external webhooks (Stripe, email providers, etc.)
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request, Header
from sqlalchemy.orm import Session
import stripe
import hmac
import hashlib
import logging

from app.core.database import get_db
from app.core.config import settings
from app.models import User, PlanType

router = APIRouter()
logger = logging.getLogger(__name__)

# Configure Stripe
stripe.api_key = settings.STRIPE_SECRET_KEY


def verify_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Verify webhook signature"""
    try:
        expected_signature = hmac.new(
            secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature, expected_signature)
    except Exception as e:
        logger.error(f"Signature verification failed: {e}")
        return False


@router.post("/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None, alias="Stripe-Signature"),
    db: Session = Depends(get_db)
):
    """
    Handle Stripe webhooks for payment events
    
    Events handled:
    - customer.subscription.created
    - customer.subscription.updated
    - customer.subscription.deleted
    - invoice.payment_succeeded
    - invoice.payment_failed
    """
    
    payload = await request.body()
    
    try:
        # Verify webhook signature
        event = stripe.Webhook.construct_event(
            payload, 
            stripe_signature, 
            settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError as e:
        logger.error(f"Invalid payload: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payload"
        )
    except stripe.error.SignatureVerificationError as e:
        logger.error(f"Invalid signature: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid signature"
        )
    
    # Handle the event
    event_type = event['type']
    event_data = event['data']['object']
    
    logger.info(f"Processing Stripe webhook: {event_type}")
    
    if event_type == 'customer.subscription.created':
        await handle_subscription_created(event_data, db)
    
    elif event_type == 'customer.subscription.updated':
        await handle_subscription_updated(event_data, db)
    
    elif event_type == 'customer.subscription.deleted':
        await handle_subscription_deleted(event_data, db)
    
    elif event_type == 'invoice.payment_succeeded':
        await handle_payment_succeeded(event_data, db)
    
    elif event_type == 'invoice.payment_failed':
        await handle_payment_failed(event_data, db)
    
    else:
        logger.info(f"Unhandled event type: {event_type}")
    
    return {"success": True, "event": event_type}


async def handle_subscription_created(data: dict, db: Session):
    """Handle new subscription creation"""
    customer_id = data['customer']
    subscription_id = data['id']
    
    # Find user by Stripe customer ID
    user = db.query(User).filter(
        User.stripe_customer_id == customer_id
    ).first()
    
    if not user:
        logger.error(f"User not found for customer: {customer_id}")
        return
    
    # Update user to premium
    user.plan_type = PlanType.PREMIUM
    user.stripe_subscription_id = subscription_id
    
    db.commit()
    
    logger.info(f"Subscription created for user {user.id}")
    
    # Send welcome email (implement as needed)
    # await send_premium_welcome_email(user.email)


async def handle_subscription_updated(data: dict, db: Session):
    """Handle subscription updates"""
    customer_id = data['customer']
    status = data['status']
    
    user = db.query(User).filter(
        User.stripe_customer_id == customer_id
    ).first()
    
    if not user:
        logger.error(f"User not found for customer: {customer_id}")
        return
    
    # Update plan based on subscription status
    if status == 'active':
        user.plan_type = PlanType.PREMIUM
    elif status in ['canceled', 'unpaid']:
        user.plan_type = PlanType.FREE
    
    db.commit()
    
    logger.info(f"Subscription updated for user {user.id}: {status}")


async def handle_subscription_deleted(data: dict, db: Session):
    """Handle subscription cancellation"""
    customer_id = data['customer']
    
    user = db.query(User).filter(
        User.stripe_customer_id == customer_id
    ).first()
    
    if not user:
        logger.error(f"User not found for customer: {customer_id}")
        return
    
    # Downgrade to free plan
    user.plan_type = PlanType.FREE
    user.stripe_subscription_id = None
    
    db.commit()
    
    logger.info(f"Subscription deleted for user {user.id}")
    
    # Send feedback email
    # await send_cancellation_feedback_email(user.email)


async def handle_payment_succeeded(data: dict, db: Session):
    """Handle successful payment"""
    customer_id = data['customer']
    amount = data['amount_paid'] / 100  # Convert from cents
    
    logger.info(f"Payment succeeded for customer {customer_id}: ${amount}")
    
    # Record payment (implement payment history if needed)
    # await record_payment(customer_id, amount)


async def handle_payment_failed(data: dict, db: Session):
    """Handle failed payment"""
    customer_id = data['customer']
    
    user = db.query(User).filter(
        User.stripe_customer_id == customer_id
    ).first()
    
    if not user:
        logger.error(f"User not found for customer: {customer_id}")
        return
    
    logger.warning(f"Payment failed for user {user.id}")
    
    # Send payment failure notification
    # await send_payment_failure_email(user.email)


@router.post("/gmail/push")
async def gmail_push_notification(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Handle Gmail push notifications for new emails
    
    Gmail will POST to this endpoint when new emails arrive
    """
    
    data = await request.json()
    
    # Extract email account info from push notification
    email_address = data.get('emailAddress')
    history_id = data.get('historyId')
    
    logger.info(f"Gmail push notification for {email_address}: {history_id}")
    
    # Find email account
    from app.models import EmailAccount
    
    account = db.query(EmailAccount).filter(
        EmailAccount.email_address == email_address,
        EmailAccount.is_active == True
    ).first()
    
    if not account:
        logger.warning(f"Email account not found: {email_address}")
        return {"success": False}
    
    # Trigger email sync for this account
    from app.services.email_sync import sync_email_account
    await sync_email_account(account.id, db)
    
    return {"success": True}


@router.post("/outlook/notification")
async def outlook_notification(
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Handle Outlook/Microsoft Graph webhook notifications
    """
    
    # Validate notification
    validation_token = request.query_params.get('validationToken')
    if validation_token:
        # Return validation token for subscription verification
        return validation_token
    
    data = await request.json()
    
    # Extract notification data
    for notification in data.get('value', []):
        resource = notification.get('resource')
        change_type = notification.get('changeType')
        
        logger.info(f"Outlook notification: {change_type} for {resource}")
        
        # Trigger sync if it's a new message
        if change_type == 'created':
            # Extract email address from resource
            # Implement based on your Outlook integration
            pass
    
    return {"success": True}


@router.get("/test")
async def test_webhook():
    """Test webhook endpoint"""
    return {
        "message": "Webhook endpoint is operational",
        "timestamp": datetime.utcnow().isoformat()
    }