"""
Ask Smriti Service for conversational AI using memory anchors.

This service handles the conversational interface for Smriti, using memory anchors
to provide personalized responses based on the user's journal history.
"""

import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from uuid import UUID, uuid4

import openai
from app.config import settings
from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
from app.repositories.user_repository import get_user_profile
from app.repositories.session_repository import create_session
from app.schemas.schemas import SessionCreate

# Configure logging
logger = logging.getLogger(__name__)

# OpenAI configuration
openai.api_key = settings.OPENAI_API_KEY

class AskSmritiService:
    """Service for handling Ask Smriti conversational AI."""
    
    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id if isinstance(user_id, UUID) else UUID(user_id)
        
    async def generate_response(
        self, 
        user_message: str, 
        conversation_history: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        """
        Generate a response to user's question using memory anchors.
        
        Args:
            user_message: The user's question/message
            conversation_history: Previous conversation in the session
            
        Returns:
            Dict containing response and metadata
        """
        try:
            # Store user's question in sessions table
            user_session_data = SessionCreate(
                user_id=self.user_id,
                duration_seconds=None,
                raw_transcript=user_message
            )
            user_session = create_session(
                self.db, 
                user_session_data, 
                is_user_entry=True,
                bypass_processing=True  # Don't process Ask Smriti conversations
            )
            
            # Get user's memory anchors
            memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
            
            # Get user profile for personalization
            user_profile = get_user_profile(self.db, self.user_id)
            user_name = user_profile.display_name if user_profile else "there"
            
            # Build context from memory anchors
            memory_context = self._build_memory_context(memory_anchors)
            
            # Build conversation context
            conversation_context = self._build_conversation_context(conversation_history or [])
            
            # Create system prompt (placeholder - you'll provide the real one)
            system_prompt = f"""
            You are Smriti, a gentle and emotionally intelligent AI assistant that helps users understand their emotional and behavioral patterns.
            
            You have access to the user's memory anchors - summaries of their recurring thoughts and patterns from their journal entries.
            
            Memory Context:
            {memory_context}
            
            Instructions:
            - Use the memory anchors to provide personalized, insightful responses
            - Be warm, empathetic, and supportive
            - Reference specific patterns or themes when relevant
            - If the user asks about something not covered in their memory anchors, gently acknowledge this
            - Keep responses conversational and helpful
            """
            
            # Create user prompt with conversation history
            user_prompt = f"""
            {conversation_context}
            
            User's current question: {user_message}
            
            Please provide a thoughtful, personalized response based on their journal patterns and memory anchors.
            """
            
            # Generate response using OpenAI
            response = openai.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.7,
                max_tokens=800
            )
            
            ai_response = response.choices[0].message.content
            if ai_response:
                ai_response = ai_response.strip()
            else:
                ai_response = "I'm sorry, I couldn't generate a response right now. Please try again."
            
            # Store Smriti's response in sessions table
            smriti_session_data = SessionCreate(
                user_id=self.user_id,
                duration_seconds=None,
                raw_transcript=ai_response
            )
            smriti_session = create_session(
                self.db, 
                smriti_session_data, 
                is_user_entry=False,  # This is Smriti's response
                bypass_processing=True  # Don't process Ask Smriti conversations
            )
            
            # Extract sources used (tags from memory anchors)
            sources_used = []
            if memory_anchors:
                for anchor in memory_anchors:
                    if anchor.tags is not None and len(anchor.tags) > 0:
                        sources_used.extend(anchor.tags)
                # Remove duplicates while preserving order
                sources_used = list(dict.fromkeys(sources_used))
            
            return {
                "response": ai_response,
                "sources_used": sources_used
            }
            
        except Exception as e:
            logger.error(f"Failed to generate Ask Smriti response for user {self.user_id}: {e}")
            
            # Fallback response
            return {
                "response": "I'm sorry, I encountered an issue accessing your journal patterns right now. Could you try asking your question again?",
                "sources_used": []
            }
    
    def _build_memory_context(self, memory_anchors) -> str:
        """Build context string from user's memory anchors."""
        if not memory_anchors:
            return "No memory anchors available yet. The user is new or hasn't had their journal entries processed into memory anchors."
        
        context_parts = []
        for anchor in memory_anchors:
            tags_str = ", ".join(anchor.tags) if anchor.tags and len(anchor.tags) > 0 else "No tags"
            topics_str = ", ".join(anchor.topics) if hasattr(anchor, 'topics') and anchor.topics and len(anchor.topics) > 0 else "No topics"
            anchor_info = f"Tags: {tags_str}\n"
            anchor_info += f"Topics: {topics_str}\n"
            anchor_info += f"Pattern Summary: {anchor.summary_text}\n"
            if anchor.insight:
                anchor_info += f"Behavioral Insight: {anchor.insight}\n"
            context_parts.append(anchor_info)
        
        return "\n---\n".join(context_parts)
    
    def _build_conversation_context(self, conversation_history: List[Dict[str, str]]) -> str:
        """Build context string from conversation history."""
        if not conversation_history:
            return "This is the start of the conversation."
        
        context_parts = []
        for message in conversation_history[-6:]:  # Only use last 6 messages to avoid token limits
            role = message.get("role", "unknown")
            content = message.get("content", "")
            if role == "user":
                context_parts.append(f"User previously asked: {content}")
            elif role == "assistant":
                context_parts.append(f"You previously responded: {content}")
        
        return "\n".join(context_parts)