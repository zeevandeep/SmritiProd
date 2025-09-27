"""
Streamlined Memory Anchor Processor

This service creates memory anchors from conversation sessions.
Focuses solely on memory anchor creation for fast conversation context.
Processes unprocessed session entries (is_processed=False) to build conversational memory anchors.
"""

import json
import time
import logging
import numpy as np
from typing import List, Dict, Any, Optional
from uuid import UUID
from datetime import datetime, timedelta
from sklearn.metrics.pairwise import cosine_similarity

from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from sqlalchemy.dialects.postgresql import ARRAY

from app.db.database import get_db
from app.models.models import User, Session as SessionModel, MemoryAnchor
from app.schemas.schemas import MemoryAnchorCreate
from app.repositories.memory_anchor_repository import create_memory_anchor, get_memory_anchor_by_conversation
from app.services.processing_status_service import ProcessingStatusService
from app.utils.openai_utils import generate_embeddings_batch, serialize_embedding, client
from app.utils.encryption import decrypt_data, derive_user_key
from app.config import settings
import openai

# Configure logging
logger = logging.getLogger(__name__)

# OpenAI configuration
openai.api_key = settings.OPENAI_API_KEY

# Low content patterns for filtering shallow messages
LOW_CONTENT_PATTERNS = [
    "hello", "hi", "hey", "ok", "okay", "hmm", "sure", "maybe",
    "i guess", "not sure", "elaborate", "go on", "continue",
    "can you explain", "tell me more", "thanks", "thank you", 
    "makes sense", "hahaha", "cool", "interesting", "yeah", "right"
]

# Conversation-based memory anchor prompts
CONVERSATION_SYSTEM_PROMPT = """
You are Smriti, a gentle and emotionally intelligent AI that helps people understand their conversational and emotional patterns.

You will be given a conversation chunk between a user and Smriti (yourself) where the user asked questions and you provided responses.
Your task is to extract the following:

A summary – what the user was emotionally exploring or trying to understand

A subtle insight – what patterns or tendencies emerge from their line of questioning and your responses

A list of concrete topics – real-world subjects the user talked about (e.g., travel, partner, job change)

Use a calm, clear and respectful tone. Focus on what the user is trying to understand about themselves, their patterns, or emotional landscape.

Do NOT include your name or role.
Just return the raw JSON object.
"""

CONVERSATION_USER_PROMPT_TEMPLATE = """
Conversation Chunk:
{conversation_text}

Instructions:
Please reflect on what the user was exploring through this conversation with Smriti.

Write:
- A summary of what the user was trying to understand or explore
- An insight about their approach to self-reflection or recurring emotional/cognitive patterns
- A list of 2 to 6 **real-world topics** mentioned in this chunk (people, places, decisions, activities, life events)

Do not include abstract emotions like "fear" or "anxiety" as topics. Focus only on **concrete subjects**.

Format your response as JSON:
{{
  "summary": "...",
  "insight": "...",
  "topics": ["...", "..."]
}}
"""


def is_low_content(msg: str) -> bool:
    """Check if a message is shallow, vague, or filler content."""
    if len(msg.split()) < 6:
        return True
    
    # Use word boundary matching to avoid false positives
    import re
    msg_lower = msg.lower()
    
    # Split message into words and check for exact word matches
    words = re.findall(r'\b\w+\b', msg_lower)
    
    # Check if the majority of words are low-content patterns
    low_content_words = sum(1 for word in words if word in LOW_CONTENT_PATTERNS)
    
    # Only consider low content if >50% of words are in the pattern list
    # This prevents false positives from substring matches
    low_content_ratio = low_content_words / len(words) if words else 0
    
    return low_content_ratio > 0.5


def is_meaningful_chunk(chunk: List[dict]) -> bool:
    """Check if a conversation chunk has enough substance for a memory anchor."""
    user_entries = [msg for msg in chunk if msg["is_user_entry"]]
    smriti_entries = [msg for msg in chunk if not msg["is_user_entry"]]

    # Must have meaningful user text - make more lenient (reduced from 10 to 5 words)
    user_text = " ".join([msg["text"] for msg in user_entries])
    user_word_count = len(user_text.split())
    if user_word_count < 5:
        logger.debug(f"Chunk rejected: insufficient user text ({user_word_count} words < 5 required)")
        return False


    # Check low content ratio - make more lenient (increased from 60% to 80%)
    shallow_ratio = 0.0
    if len(user_entries) > 0:
        shallow_count = sum(1 for msg in user_entries if is_low_content(msg["text"]))
        shallow_ratio = shallow_count / len(user_entries)
        if shallow_ratio > 0.8:
            logger.debug(f"Chunk rejected: too much shallow content ({shallow_ratio:.1%} > 80%)")
            return False

    logger.debug(f"Chunk accepted: {user_word_count} words, {shallow_ratio:.1%} shallow")
    return True


def merge_consecutive_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge consecutive messages from the same speaker within 60 seconds."""
    if not messages:
        return []
    
    merged = []
    current_msg = messages[0].copy()
    
    for next_msg in messages[1:]:
        # Check if same speaker and within 60 seconds
        same_speaker = current_msg["is_user_entry"] == next_msg["is_user_entry"]
        time_diff = (next_msg["created_at"] - current_msg["created_at"]).total_seconds()
        
        if same_speaker and time_diff < 60:
            # Merge texts
            current_msg["text"] += " " + next_msg["text"]
            current_msg["created_at"] = next_msg["created_at"]  # Use latest timestamp
        else:
            # Different speaker or too much time gap - finalize current and start new
            merged.append(current_msg)
            current_msg = next_msg.copy()
    
    # Add the last message
    merged.append(current_msg)
    return merged


def generate_embedding_for_text(text: str) -> Optional[np.ndarray]:
    """Generate embedding for a single text using OpenAI API."""
    try:
        response = client.embeddings.create(
            model="text-embedding-3-small",
            input=text
        )
        return np.array(response.data[0].embedding)
    except Exception as e:
        logger.error(f"Failed to generate embedding: {e}")
        return None


def build_conversation_chunks(merged_messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build conversation chunks using embedding similarity thresholds."""
    chunks = []
    current_chunk = []
    prev_user_embedding = None
    
    # Determine if this is a journal-only session (all user entries)
    is_journal_only = all(msg["is_user_entry"] for msg in merged_messages)
    
    # Use different similarity threshold for journal vs conversation
    similarity_threshold = 0.75 if is_journal_only else 0.85
    
    logger.debug(f"Processing {'journal-only' if is_journal_only else 'conversation'} session with similarity threshold: {similarity_threshold}")
    
    for msg in merged_messages:
        current_chunk.append(msg)
        
        if msg["is_user_entry"]:
            curr_user_embedding = generate_embedding_for_text(msg["text"])
            
            if prev_user_embedding is not None and curr_user_embedding is not None:
                # Calculate cosine similarity
                similarity = cosine_similarity(
                    prev_user_embedding.reshape(1, -1),
                    curr_user_embedding.reshape(1, -1)
                )[0][0]
                
                logger.debug(f"Similarity between messages: {similarity:.4f} (threshold: {similarity_threshold})")
                
                # If similarity is low and content is meaningful, finalize chunk
                if similarity < similarity_threshold and not is_low_content(msg["text"]):
                    # Finalize the current chunk (up to previous message)
                    chunk_to_save = current_chunk[:-1]
                    if is_meaningful_chunk(chunk_to_save):
                        chunk_text = format_chunk_text(chunk_to_save)
                        chunks.append({
                            "chunk_text": chunk_text,
                            "messages": chunk_to_save,
                            "start_time": chunk_to_save[0]["created_at"],
                            "end_time": chunk_to_save[-1]["created_at"]
                        })
                        logger.debug(f"Created chunk with {len(chunk_to_save)} messages (similarity {similarity:.4f} < {similarity_threshold})")
                    
                    # Start new chunk with current message
                    current_chunk = [msg]
                else:
                    logger.debug(f"Keeping messages in same chunk (similarity {similarity:.4f} >= {similarity_threshold})")
            
            prev_user_embedding = curr_user_embedding
    
    # Finalize last chunk
    if is_meaningful_chunk(current_chunk):
        chunk_text = format_chunk_text(current_chunk)
        chunks.append({
            "chunk_text": chunk_text,
            "messages": current_chunk,
            "start_time": current_chunk[0]["created_at"],
            "end_time": current_chunk[-1]["created_at"]
        })
        logger.debug(f"Finalized last chunk with {len(current_chunk)} messages")
    
    logger.info(f"Created {len(chunks)} chunks from {len(merged_messages)} messages ({'journal-only' if is_journal_only else 'conversation'} mode)")
    return chunks


def format_chunk_text(messages: List[Dict[str, Any]]) -> str:
    """Format conversation chunk into readable text."""
    formatted_lines = []
    for msg in messages:
        speaker = "User" if msg["is_user_entry"] else "Smriti"
        formatted_lines.append(f"{speaker}: {msg['text']}")
    return "\n".join(formatted_lines)


def infer_conversation_tags(chunk: Dict[str, Any], summary: str, insight: str) -> List[str]:
    """Infer thematic tags from conversation chunk and generated summary/insight."""
    tags = []
    
    # Combine all text for analysis
    user_messages = [msg for msg in chunk["messages"] if msg["is_user_entry"]]
    user_text = " ".join([msg["text"] for msg in user_messages])
    combined_text = f"{user_text} {summary} {insight}".lower()
    
    # Tag mapping based on keywords and patterns
    tag_patterns = {
        "control": ["control", "controlling", "manage", "managing", "grip", "handle"],
        "avoidance": ["avoid", "avoiding", "escape", "run away", "don't want to", "can't face"],
        "self_worth": ["worth", "value", "good enough", "deserve", "worthless", "inadequate"],
        "anxiety": ["anxious", "worry", "worried", "nervous", "stress", "overwhelmed"],
        "relationships": ["relationship", "friend", "family", "partner", "connect", "trust"],
        "patterns": ["pattern", "habit", "always", "tend to", "usually", "keep doing"],
        "decision_making": ["decision", "choice", "should i", "what if", "uncertain"],
        "emotional_awareness": ["feel", "feeling", "emotion", "emotional", "recognize"],
        "growth": ["grow", "change", "improve", "better", "develop", "progress"],
        "fear": ["fear", "scared", "afraid", "terrified", "panic", "frightened"],
        "identity": ["who am i", "identity", "myself", "self", "character", "personality"],
        "perfectionism": ["perfect", "flawless", "mistake", "failure", "not good enough"],
        "communication": ["express", "communicate", "tell", "share", "explain", "understand"],
        "boundaries": ["boundary", "limit", "say no", "stand up", "protect myself"],
        "validation": ["approval", "validate", "acceptance", "recognition", "praise"]
    }
    
    # Check for tag matches
    for tag, keywords in tag_patterns.items():
        if any(keyword in combined_text for keyword in keywords):
            tags.append(tag)
    
    # Ensure at least one tag
    if not tags:
        tags.append("general_reflection")
    
    return tags


def generate_conversation_memory_anchor(chunk: Dict[str, Any], user_id: UUID) -> Optional[Dict[str, Any]]:
    """Generate memory anchor from conversation chunk using OpenAI."""
    try:
        user_prompt = CONVERSATION_USER_PROMPT_TEMPLATE.format(
            conversation_text=chunk["chunk_text"]
        )
        
        # Make OpenAI call
        response = openai.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": CONVERSATION_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7,
            max_tokens=800
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            logger.error("OpenAI returned empty content")
            return None
        
        logger.debug(f"OpenAI response for conversation chunk: {content}")
        
        # Clean up JSON response
        if content.startswith('```json'):
            content = content[7:]
        if content.startswith('```'):
            content = content[3:]
        if content.endswith('```'):
            content = content[:-3]
        content = content.strip()
        
        # Parse JSON response
        try:
            result = json.loads(content)
            summary = result.get("summary", "")
            insight = result.get("insight", "")
            topics = result.get("topics", [])
            
            # Ensure topics is a list
            if not isinstance(topics, list):
                topics = []
            
            # Infer tags from conversation and generated content
            tags = infer_conversation_tags(chunk, summary, insight)
            
            return {
                "tags": tags,
                "topics": topics,
                "summary": summary,
                "insight": insight
            }
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse OpenAI JSON response: {e}, content: {content}")
            return None
            
    except Exception as e:
        logger.error(f"Failed to generate conversation memory anchor: {e}")
        return None


def process_conversation_sessions_for_user(db: Session, user_id: UUID) -> int:
    """
    Streamlined processing for memory anchors only.
    Fast processing to get conversation context ready quickly.
    """
    # Set processing status
    ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_PROCESSING)
    
    try:
        # Step 0: Get unprocessed sessions ordered by timestamp
        unprocessed_sessions = db.query(SessionModel).filter(
            and_(
                SessionModel.user_id == user_id,
                SessionModel.is_processed == False
            )
        ).order_by(SessionModel.created_at.asc()).all()
        
        if not unprocessed_sessions:
            logger.info(f"No unprocessed sessions found for user {user_id}")
            ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_COMPLETED)
            return 0
        
        logger.info(f"Processing {len(unprocessed_sessions)} sessions for user {user_id} (memory anchors only)")
        
        # Step 1: Decrypt session entries
        user_key = derive_user_key(str(user_id))
        logger.debug(f"Generated user key type: {type(user_key)}")
        decrypted_messages = []
        
        for session in unprocessed_sessions:
            try:
                raw_transcript = getattr(session, 'raw_transcript', '') or ""
                is_encrypted = getattr(session, 'is_encrypted', False)
                if is_encrypted and raw_transcript:
                    decrypted_text = decrypt_data(raw_transcript, str(user_id))
                else:
                    decrypted_text = raw_transcript
                
                decrypted_messages.append({
                    "id": session.id,
                    "text": decrypted_text,
                    "is_user_entry": session.is_user_entry,
                    "created_at": session.created_at,
                    "conversation_id": session.conversation_id
                })
            except Exception as e:
                logger.error(f"Failed to decrypt session {session.id}: {e}")
                continue
        
        if not decrypted_messages:
            logger.warning(f"No successfully decrypted messages for user {user_id}")
            ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_COMPLETED)
            return 0
        
        # Step 2: Group messages by conversation_id
        conversations = {}
        for msg in decrypted_messages:
            conv_id = msg.get("conversation_id")
            if conv_id not in conversations:
                conversations[conv_id] = []
            conversations[conv_id].append(msg)
        
        logger.info(f"Found {len(conversations)} conversations to process")
        
        # Step 3: Filter out conversations that already have memory anchors
        conversations_to_process = {}
        for conv_id, messages in conversations.items():
            if conv_id is None:
                # Journal entries without conversation_id - process as before
                conversations_to_process[conv_id] = messages
                continue
                
            # Check if memory anchor already exists for this conversation
            existing_anchor = get_memory_anchor_by_conversation(db, user_id, conv_id)
            if existing_anchor:
                logger.info(f"Memory anchor already exists for conversation {conv_id} - skipping")
                # Mark sessions as processed since they already have an anchor
                session_ids = [msg["id"] for msg in messages]
                db.query(SessionModel).filter(SessionModel.id.in_(session_ids)).update(
                    {"is_processed": True}, synchronize_session=False
                )
            else:
                logger.info(f"No memory anchor found for conversation {conv_id} - processing")
                conversations_to_process[conv_id] = messages
        
        if not conversations_to_process:
            logger.info(f"All conversations already have memory anchors - no processing needed")
            ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_COMPLETED)
            db.commit()
            return 0
        
        # Step 4: Process each conversation separately
        anchors_created = 0
        successfully_processed_session_ids = []
        
        for conv_id, messages in conversations_to_process.items():
            logger.info(f"Processing conversation {conv_id} with {len(messages)} messages")
            
            # Merge consecutive messages for this conversation
            merged_messages = merge_consecutive_messages(messages)
            logger.info(f"Merged {len(messages)} messages into {len(merged_messages)} messages for conversation {conv_id}")
            
            # Build conversation chunks for this conversation
            chunks = build_conversation_chunks(merged_messages)
            logger.info(f"Created {len(chunks)} conversation chunks for conversation {conv_id}")
            
            if not chunks:
                logger.warning(f"No meaningful conversation chunks created for conversation {conv_id}")
                continue
            
            # Generate memory anchor from chunks (DESIGN: ONE ANCHOR PER CONVERSATION)
            # Combine all chunks from this conversation into a single anchor
            all_chunk_messages = []
            for chunk in chunks:
                all_chunk_messages.extend(chunk["messages"])
            
            # Create a single combined chunk for this conversation
            combined_chunk = {
                "chunk_text": format_chunk_text(all_chunk_messages),
                "messages": all_chunk_messages,
                "start_time": all_chunk_messages[0]["created_at"] if all_chunk_messages else None,
                "end_time": all_chunk_messages[-1]["created_at"] if all_chunk_messages else None,
                "conversation_id": conv_id
            }
            
            # Generate one memory anchor for this entire conversation
            anchor_data = generate_conversation_memory_anchor(combined_chunk, user_id)
            if anchor_data:
                try:
                    # Create embedding for the anchor
                    anchor_text = f"{anchor_data['summary']} {anchor_data.get('insight', '')}"
                    embedding_result = generate_embeddings_batch([anchor_text])
                    
                    if embedding_result and len(embedding_result) > 0 and embedding_result[0] is not None:
                        embedding_bytes = serialize_embedding(embedding_result[0])
                    else:
                        embedding_bytes = None
                    
                    # Create memory anchor with conversation_id
                    memory_anchor = MemoryAnchorCreate(
                        user_id=user_id,
                        conversation_id=conv_id,  # KEY FIX: Include conversation_id
                        tags=anchor_data["tags"],
                        topics=anchor_data.get("topics", []),
                        summary_text=anchor_data["summary"],
                        insight=anchor_data.get("insight"),
                        embedding=embedding_bytes
                    )
                    
                    created_anchor = create_memory_anchor(db, memory_anchor)
                    if created_anchor:
                        anchors_created += 1
                        # Track which sessions contributed to this successful anchor
                        conversation_session_ids = [msg["id"] for msg in combined_chunk["messages"]]
                        successfully_processed_session_ids.extend(conversation_session_ids)
                        logger.info(f"Created memory anchor for conversation {conv_id} with tags: {anchor_data['tags']}")
                    
                except Exception as e:
                    logger.error(f"Failed to create memory anchor for conversation {conv_id}: {e}")
                    continue
            else:
                logger.warning(f"Failed to generate anchor data for conversation {conv_id}")
        
        # CRITICAL: Only mark sessions as processed if memory anchors were actually created
        if successfully_processed_session_ids:
            # Remove duplicates while preserving order
            unique_session_ids = list(dict.fromkeys(successfully_processed_session_ids))
            logger.info(f"Marking {len(unique_session_ids)} sessions as processed for user {user_id} (only sessions that created memory anchors)")
            
            db.query(SessionModel).filter(SessionModel.id.in_(unique_session_ids)).update(
                {"is_processed": True}, synchronize_session=False
            )
            db.commit()
        else:
            logger.warning(f"No memory anchors created for user {user_id} - sessions remain unprocessed for retry")
        
        # Set processing status to completed and invalidate cache to force refresh
        ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_COMPLETED)
        ProcessingStatusService.invalidate_user_cache(user_id)
        
        logger.info(f"SUCCESS: Created {anchors_created} memory anchors for user {user_id}, sessions marked processed")
        return anchors_created
        
    except Exception as e:
        logger.error(f"Failed to process conversation sessions for user {user_id}: {e}")
        ProcessingStatusService.set_processing_status(user_id, ProcessingStatusService.STATUS_ERROR)
        db.rollback()
        return 0


def has_unprocessed_conversation_sessions(db: Session, user_id: UUID) -> bool:
    """
    Check if a user has unprocessed conversation sessions (both user entries and AI responses).
    
    Args:
        db: Database session
        user_id: User UUID
        
    Returns:
        bool: True if user has unprocessed sessions, False otherwise
    """
    unprocessed_count = (
        db.query(SessionModel)
        .filter(
            SessionModel.user_id == user_id,
            SessionModel.conversation_id.isnot(None),
            SessionModel.is_processed == False
            # Include both user entries AND AI responses for processing
        )
        .count()
    )
    
    return unprocessed_count > 0


def process_all_conversation_sessions(db: Session) -> Dict[str, int]:
    """Process unprocessed Ask Smriti sessions for all users."""
    try:
        # Get all users who have unprocessed sessions
        users_with_unprocessed = db.query(SessionModel.user_id).filter(
            SessionModel.is_processed == False
        ).distinct().all()
        
        users_processed = 0
        total_anchors_created = 0
        
        for (user_id,) in users_with_unprocessed:
            anchors_created = process_conversation_sessions_for_user(db, user_id)
            if anchors_created > 0:
                users_processed += 1
                total_anchors_created += anchors_created
        
        return {
            "users_processed": users_processed,
            "anchors_created": total_anchors_created
        }
        
    except Exception as e:
        logger.error(f"Failed to process conversation sessions: {e}")
        return {"users_processed": 0, "anchors_created": 0}