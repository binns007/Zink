"""
Email Rules and Filters API
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User, Rule, RuleAction

router = APIRouter()


# Request/Response Models

class RuleConditions(BaseModel):
    sender: Optional[str] = None
    subject_contains: Optional[str] = None
    body_contains: Optional[str] = None
    has_attachment: Optional[bool] = None
    priority: Optional[str] = None


class CreateRuleRequest(BaseModel):
    name: str
    description: Optional[str] = None
    conditions: Dict[str, Any]
    action: str
    action_params: Optional[Dict[str, Any]] = None
    is_active: bool = True


class UpdateRuleRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    action: Optional[str] = None
    action_params: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class RuleResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    conditions: Dict
    action: str
    action_params: Optional[Dict]
    is_active: bool
    priority_order: int
    times_triggered: int
    last_triggered: Optional[datetime]
    created_at: datetime
    
    class Config:
        from_attributes = True


# Endpoints

@router.get("/", response_model=List[RuleResponse])
async def get_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all rules for current user"""
    
    rules = db.query(Rule).filter(
        Rule.user_id == current_user.id
    ).order_by(Rule.priority_order).all()
    
    return rules


@router.post("/", response_model=RuleResponse, status_code=status.HTTP_201_CREATED)
async def create_rule(
    rule_data: CreateRuleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new email rule"""
    
    # Validate action
    try:
        action_enum = RuleAction[rule_data.action.upper()]
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid action. Must be one of: {', '.join([a.value for a in RuleAction])}"
        )
    
    # Get next priority order
    max_priority = db.query(func.max(Rule.priority_order)).filter(
        Rule.user_id == current_user.id
    ).scalar() or 0
    
    # Create rule
    new_rule = Rule(
        user_id=current_user.id,
        name=rule_data.name,
        description=rule_data.description,
        conditions=rule_data.conditions,
        action=action_enum,
        action_params=rule_data.action_params,
        is_active=rule_data.is_active,
        priority_order=max_priority + 1
    )
    
    db.add(new_rule)
    db.commit()
    db.refresh(new_rule)
    
    return new_rule


@router.get("/{rule_id}", response_model=RuleResponse)
async def get_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get a specific rule"""
    
    rule = db.query(Rule).filter(
        Rule.id == rule_id,
        Rule.user_id == current_user.id
    ).first()
    
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rule not found"
        )
    
    return rule


@router.put("/{rule_id}", response_model=RuleResponse)
async def update_rule(
    rule_id: int,
    rule_data: UpdateRuleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Update a rule"""
    
    rule = db.query(Rule).filter(
        Rule.id == rule_id,
        Rule.user_id == current_user.id
    ).first()
    
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rule not found"
        )
    
    # Update fields
    if rule_data.name is not None:
        rule.name = rule_data.name
    
    if rule_data.description is not None:
        rule.description = rule_data.description
    
    if rule_data.conditions is not None:
        rule.conditions = rule_data.conditions
    
    if rule_data.action is not None:
        try:
            rule.action = RuleAction[rule_data.action.upper()]
        except KeyError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid action"
            )
    
    if rule_data.action_params is not None:
        rule.action_params = rule_data.action_params
    
    if rule_data.is_active is not None:
        rule.is_active = rule_data.is_active
    
    db.commit()
    db.refresh(rule)
    
    return rule


@router.delete("/{rule_id}")
async def delete_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a rule"""
    
    rule = db.query(Rule).filter(
        Rule.id == rule_id,
        Rule.user_id == current_user.id
    ).first()
    
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rule not found"
        )
    
    db.delete(rule)
    db.commit()
    
    return {"message": "Rule deleted successfully"}


@router.post("/{rule_id}/toggle")
async def toggle_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Toggle rule active status"""
    
    rule = db.query(Rule).filter(
        Rule.id == rule_id,
        Rule.user_id == current_user.id
    ).first()
    
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rule not found"
        )
    
    rule.is_active = not rule.is_active
    db.commit()
    
    return {
        "id": rule.id,
        "is_active": rule.is_active,
        "message": f"Rule {'enabled' if rule.is_active else 'disabled'}"
    }


@router.post("/reorder")
async def reorder_rules(
    rule_ids: List[int],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Reorder rules (change priority)"""
    
    # Verify all rules belong to user
    rules = db.query(Rule).filter(
        Rule.id.in_(rule_ids),
        Rule.user_id == current_user.id
    ).all()
    
    if len(rules) != len(rule_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Some rules not found"
        )
    
    # Update priority order
    for index, rule_id in enumerate(rule_ids):
        rule = next(r for r in rules if r.id == rule_id)
        rule.priority_order = index
    
    db.commit()
    
    return {"message": "Rules reordered successfully"}


@router.get("/templates/")
async def get_rule_templates():
    """Get pre-defined rule templates"""
    
    templates = [
        {
            "name": "Invoice Handler",
            "description": "Star and move invoices to Billing folder",
            "conditions": {"subject_contains": "invoice"},
            "action": "move_to_folder",
            "action_params": {"folder": "Billing"}
        },
        {
            "name": "Meeting Scheduler",
            "description": "Add meetings to calendar automatically",
            "conditions": {"subject_contains": "meeting"},
            "action": "add_to_calendar",
            "action_params": {}
        },
        {
            "name": "Newsletter Cleanup",
            "description": "Archive newsletters automatically",
            "conditions": {"is_newsletter": True},
            "action": "archive",
            "action_params": {}
        },
        {
            "name": "Urgent Payments",
            "description": "Flag urgent payment reminders",
            "conditions": {"subject_contains": "payment due"},
            "action": "flag_as_urgent",
            "action_params": {}
        },
        {
            "name": "Spam to Trash",
            "description": "Delete promotional emails",
            "conditions": {"is_promotional": True},
            "action": "delete",
            "action_params": {}
        }
    ]
    
    return {"templates": templates}


@router.post("/{rule_id}/test")
async def test_rule(
    rule_id: int,
    test_email_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Test a rule against a specific email"""
    
    rule = db.query(Rule).filter(
        Rule.id == rule_id,
        Rule.user_id == current_user.id
    ).first()
    
    if not rule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Rule not found"
        )
    
    from app.models import Email
    
    email = db.query(Email).filter(
        Email.id == test_email_id,
        Email.user_id == current_user.id
    ).first()
    
    if not email:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email not found"
        )
    
    # Check if rule conditions match email
    matches = check_rule_conditions(rule, email)
    
    return {
        "rule_id": rule.id,
        "email_id": email.id,
        "matches": matches,
        "would_apply": matches,
        "action": rule.action.value if matches else None
    }


def check_rule_conditions(rule: Rule, email) -> bool:
    """Check if email matches rule conditions"""
    conditions = rule.conditions
    
    if "sender" in conditions:
        if conditions["sender"].lower() not in email.sender.lower():
            return False
    
    if "subject_contains" in conditions:
        if not email.subject or conditions["subject_contains"].lower() not in email.subject.lower():
            return False
    
    if "body_contains" in conditions:
        if not email.body_text or conditions["body_contains"].lower() not in email.body_text.lower():
            return False
    
    if "has_attachment" in conditions:
        if conditions["has_attachment"] != email.has_attachments:
            return False
    
    if "priority" in conditions:
        if conditions["priority"] != email.priority.value:
            return False
    
    return True