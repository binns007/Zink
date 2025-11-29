"""
AI Service for email processing, analysis, and generation
"""
import openai
from typing import List, Dict, Optional
import json
import re
from datetime import datetime
import logging

from app.core.config import settings
from app.models import Email, EmailPriority, EmailMood

logger = logging.getLogger(__name__)

# Configure OpenAI
openai.api_key = settings.OPENAI_API_KEY


class AIService:
    """AI service for email intelligence"""
    
    def __init__(self):
        self.model = settings.OPENAI_MODEL
        self.max_tokens = settings.OPENAI_MAX_TOKENS
        self.temperature = settings.AI_TEMPERATURE
    
    async def analyze_email(self, email: Email) -> Dict:
        """
        Comprehensive AI analysis of email
        Returns: priority, mood, summary, tags, tasks
        """
        try:
            prompt = self._build_analysis_prompt(email)
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are an expert email analyst. Analyze emails for priority, mood, and extract key information."
            )
            
            # Parse response
            analysis = self._parse_analysis_response(response)
            
            return analysis
            
        except Exception as e:
            logger.error(f"Email analysis failed: {e}")
            return self._default_analysis()
    
    def _build_analysis_prompt(self, email: Email) -> str:
        """Build prompt for email analysis"""
        return f"""
Analyze this email and provide structured output in JSON format:

Subject: {email.subject}
From: {email.sender} ({email.sender_name})
Received: {email.received_at}
Body: {email.body_text[:1000]}

Provide the following analysis:
1. Priority (high/medium/low/noise) - high = urgent/important, noise = newsletters/promotions
2. Priority score (0-100)
3. Mood (angry/neutral/polite/happy/urgent/negotiation)
4. Summary (max 150 words)
5. Tags (array of relevant tags)
6. Extracted tasks (array of actionable items)
7. Is it a newsletter? (true/false)
8. Is it promotional? (true/false)
9. Is it spam/phishing? (true/false)
10. Is it a potential lead? (true/false)

Return only valid JSON with these keys:
{{
  "priority": "string",
  "priority_score": number,
  "mood": "string",
  "summary": "string",
  "tags": ["string"],
  "tasks": ["string"],
  "is_newsletter": boolean,
  "is_promotional": boolean,
  "is_spam": boolean,
  "is_lead": boolean
}}
"""
    
    async def _call_openai(
        self, 
        prompt: str, 
        system_message: str
    ) -> str:
        """Call OpenAI API"""
        try:
            response = openai.ChatCompletion.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=self.max_tokens,
                temperature=self.temperature
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            logger.error(f"OpenAI API call failed: {e}")
            raise
    
    def _parse_analysis_response(self, response: str) -> Dict:
        """Parse AI response to structured data"""
        try:
            # Try to extract JSON from response
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                return data
            else:
                return self._default_analysis()
        except Exception as e:
            logger.error(f"Failed to parse AI response: {e}")
            return self._default_analysis()
    
    def _default_analysis(self) -> Dict:
        """Default analysis when AI fails"""
        return {
            "priority": "medium",
            "priority_score": 50,
            "mood": "neutral",
            "summary": "Email received",
            "tags": [],
            "tasks": [],
            "is_newsletter": False,
            "is_promotional": False,
            "is_spam": False,
            "is_lead": False
        }
    
    async def summarize_thread(self, emails: List[Email]) -> str:
        """Summarize an email thread"""
        try:
            # Build thread context
            thread_text = "\n\n---\n\n".join([
                f"From: {e.sender}\nDate: {e.received_at}\nSubject: {e.subject}\n\n{e.body_text[:500]}"
                for e in emails[:10]  # Limit to 10 most recent
            ])
            
            prompt = f"""
Summarize this email thread concisely:

{thread_text}

Provide:
1. Main topic/discussion
2. Key points
3. Current status
4. Action items (if any)

Keep it under 200 words.
"""
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are an expert at summarizing email conversations."
            )
            
            return response.strip()
            
        except Exception as e:
            logger.error(f"Thread summarization failed: {e}")
            return "Unable to generate summary"
    
    async def generate_reply(
        self, 
        email: Email, 
        reply_type: str = "quick"
    ) -> str:
        """Generate AI reply suggestions"""
        try:
            prompt = self._build_reply_prompt(email, reply_type)
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are a professional email assistant. Generate appropriate replies."
            )
            
            return response.strip()
            
        except Exception as e:
            logger.error(f"Reply generation failed: {e}")
            return "Thank you for your email. I'll get back to you soon."
    
    def _build_reply_prompt(self, email: Email, reply_type: str) -> str:
        """Build prompt for reply generation"""
        type_instructions = {
            "quick": "Generate a brief, professional reply (2-3 sentences)",
            "detailed": "Generate a comprehensive, detailed reply",
            "decline": "Generate a polite decline/rejection",
            "meeting": "Generate a reply suggesting a meeting with time options"
        }
        
        instruction = type_instructions.get(reply_type, type_instructions["quick"])
        
        return f"""
{instruction}

Original email:
From: {email.sender}
Subject: {email.subject}
Body: {email.body_text[:500]}

Generate an appropriate reply:
"""
    
    async def detect_phishing(self, email: Email) -> Dict:
        """Advanced phishing detection"""
        try:
            prompt = f"""
Analyze this email for phishing indicators:

From: {email.sender}
Subject: {email.subject}
Body: {email.body_text[:1000]}

Check for:
1. Suspicious sender domain
2. Urgent language/threats
3. Requests for personal information
4. Suspicious links
5. Grammar/spelling errors
6. Impersonation attempts

Return JSON:
{{
  "is_phishing": boolean,
  "confidence": number (0-100),
  "reasons": ["string"],
  "risk_level": "low/medium/high/critical"
}}
"""
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are a cybersecurity expert specializing in phishing detection."
            )
            
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            
            return {
                "is_phishing": False,
                "confidence": 0,
                "reasons": [],
                "risk_level": "low"
            }
            
        except Exception as e:
            logger.error(f"Phishing detection failed: {e}")
            return {
                "is_phishing": False,
                "confidence": 0,
                "reasons": [],
                "risk_level": "low"
            }
    
    async def detect_lead(self, email: Email) -> Dict:
        """Detect potential business leads"""
        try:
            prompt = f"""
Analyze if this email contains a potential business lead/opportunity:

From: {email.sender}
Subject: {email.subject}
Body: {email.body_text[:1000]}

Look for:
1. Interest in products/services
2. Quote requests
3. Order inquiries
4. Partnership proposals
5. Consultation requests

Return JSON:
{{
  "is_lead": boolean,
  "lead_type": "client/quote/order/partnership/consultation",
  "confidence": number (0-100),
  "extracted_info": {{
    "company": "string or null",
    "interest": "string",
    "urgency": "low/medium/high"
  }}
}}
"""
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are a sales expert at identifying business opportunities."
            )
            
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            
            return {"is_lead": False, "confidence": 0}
            
        except Exception as e:
            logger.error(f"Lead detection failed: {e}")
            return {"is_lead": False, "confidence": 0}
    
    async def extract_meeting_info(self, email: Email) -> Optional[Dict]:
        """Extract meeting information from email"""
        try:
            prompt = f"""
Extract meeting/calendar information from this email:

Subject: {email.subject}
Body: {email.body_text[:1000]}

Extract:
1. Proposed date/time
2. Duration
3. Location/platform (Zoom, Meet, etc.)
4. Attendees
5. Agenda/topic

Return JSON or null if no meeting info:
{{
  "date_time": "ISO format or descriptive",
  "duration": "string",
  "location": "string",
  "attendees": ["string"],
  "topic": "string"
}}
"""
            
            response = await self._call_openai(
                prompt=prompt,
                system_message="You are an expert at extracting structured information from text."
            )
            
            if "null" in response.lower():
                return None
            
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            
            return None
            
        except Exception as e:
            logger.error(f"Meeting extraction failed: {e}")
            return None