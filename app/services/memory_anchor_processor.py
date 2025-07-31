"""
Memory Anchor Processor (Legacy - Node-based)

⚠️ DEPRECATED: This service is no longer used in production.
The new conversation-based memory anchor system is in conversation_memory_processor.py

This service creates long-term memory anchors by summarizing a user's journal entries.
These anchors are used for AMA-style questions and long-term pattern tracking.

Runs weekly to process all encrypted nodes that haven't been used in anchors yet.
"""

import json
import time
import logging
from typing import List, Dict, Any, Optional
from uuid import UUID
from collections import defaultdict

from sqlalchemy.orm import Session
from sqlalchemy import and_

from app.db.database import get_db
from app.models.models import User, Node, MemoryAnchor
from app.schemas.schemas import MemoryAnchorCreate
from app.repositories.memory_anchor_repository import create_memory_anchor
from app.utils.openai_utils import generate_embeddings_batch, serialize_embedding
from app.utils.encryption import decrypt_data, derive_user_key
from app.config import settings
import openai

# Configure logging
logger = logging.getLogger(__name__)

# OpenAI configuration
openai.api_key = settings.OPENAI_API_KEY

# OpenAI prompts
SYSTEM_PROMPT = """
You are Smriti, a gentle and emotionally intelligent AI that helps people recognize their recurring emotional and behavioral patterns over time.

You will be given a list of thoughts or journal entries the user has written related to one theme (such as control, self-worth, trust, etc.).

Your task is to extract two things:

1. A summary – what the user was emotionally processing in this theme.
2. A subtle insight – if possible, a deeper pattern or coping tendency that connects these reflections over time.
use a calm, clear and respectful tone. You may gently point to avoidance, control, fear, self-protection, or overcompensation patterns if you detect them. If no clear insight is visible, leave the insight blank.

Do NOT include your name or role. Just return the raw JSON object.
"""

USER_PROMPT_TEMPLATE = """
Theme: {theme}

User thoughts:
{joined_node_texts}

Instructions:
Please reflect on the emotional and behavioral meaning behind these thoughts.

Write:
1. a summary of what the user emotionally explored under this theme.
If possible, extract an insight about their recurring reaction pattern, emotional tendency, or coping strategy related to this theme.
Format your response as JSON:
{{
"summary": "...",
"insight": "..."
}}
"""


def normalize_theme(theme: str) -> str:
    """Normalize theme for grouping (strip + lowercase)"""
    if theme is None:
        return ""
    return theme.strip().lower()


def truncate_text(text: str, max_length: int = 1000) -> str:
    """Truncate text to prevent overly long summaries/insights"""
    if len(text) <= max_length:
        return text
    return text[:max_length-3] + "..."


def decrypt_node_text(node: Node, user_key: bytes) -> str:
    """Decrypt node text for processing"""
    try:
        if node.is_encrypted and node.text:
            # Use existing node repository for proper decryption
            from app.repositories import node_repository
            from app.db.database import get_db
            
            db = next(get_db())
            try:
                decrypted_node = node_repository.get_node(db, node.id, decrypt_for_processing=True)
                return decrypted_node.text if decrypted_node and decrypted_node.text else ""
            finally:
                db.close()
        return node.text or ""
    except Exception as e:
        logger.error(f"Failed to decrypt node {node.id}: {e}")
        return ""


def generate_embedding(text: str) -> Optional[bytes]:
    """Generate embedding for text using OpenAI API"""
    try:
        # Use the existing batch function with a single text
        embeddings = generate_embeddings_batch([text])
        if embeddings and len(embeddings) > 0:
            return serialize_embedding(embeddings[0])
        return None
    except Exception as e:
        logger.error(f"Failed to generate embedding: {e}")
        return None


def generate_summary_and_insight(theme: str, node_texts: List[str]) -> Optional[Dict[str, str]]:
    """
    Use OpenAI to generate summary and insight for a theme group
    
    Returns:
        Dict with 'summary' and 'insight' keys, or None if failed
    """
    try:
        # Join node texts with bullets
        joined_texts = "\n".join([f"• {text}" for text in node_texts if text.strip()])
        
        user_prompt = USER_PROMPT_TEMPLATE.format(
            theme=theme,
            joined_node_texts=joined_texts
        )
        
        # Make OpenAI call
        response = openai.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.7,
            max_tokens=800
        )
        
        content = response.choices[0].message.content.strip()
        logger.debug(f"OpenAI response for theme '{theme}': {content}")
        
        # Clean up JSON response (remove markdown code blocks if present)
        if content.startswith('```json'):
            content = content[7:]  # Remove ```json
        if content.startswith('```'):
            content = content[3:]   # Remove ```
        if content.endswith('```'):
            content = content[:-3]  # Remove closing ```
        content = content.strip()
        
        # Parse JSON response
        try:
            result = json.loads(content)
            
            # Validate and truncate
            summary = truncate_text(result.get('summary', ''), 1000)
            insight = truncate_text(result.get('insight', ''), 1000)
            
            return {
                'summary': summary,
                'insight': insight
            }
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response for theme '{theme}': {e}")
            logger.error(f"Raw response: {content}")
            return None
            
    except Exception as e:
        logger.error(f"OpenAI call failed for theme '{theme}': {e}")
        return None


def process_user_memory_anchors(user_id: UUID) -> List[MemoryAnchor]:
    """
    Process memory anchors for a single user
    
    Returns:
        List of created MemoryAnchor objects
    """
    logger.info(f"Processing memory anchors for user {user_id}")
    
    db = next(get_db())
    created_anchors = []
    
    try:
        # Get user's encryption key
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            logger.warning(f"User {user_id} not found")
            return []
        
        user_key = derive_user_key(str(user_id))
        
        # Fetch eligible nodes
        nodes = db.query(Node).filter(
            Node.user_id == user_id,
            Node.is_encrypted == True,
            Node.is_used_in_anchor == False,
            Node.theme != None
        ).all()
        
        if not nodes:
            logger.info(f"No eligible nodes found for user {user_id}")
            return []
        
        # Group nodes by normalized theme
        theme_groups = defaultdict(list)
        theme_originals = {}  # Store original theme casing
        
        for node in nodes:
            normalized_theme = normalize_theme(node.theme)
            theme_groups[normalized_theme].append(node)
            
            # Store original theme from first occurrence
            if normalized_theme not in theme_originals:
                theme_originals[normalized_theme] = node.theme
        
        # Filter themes with 2+ nodes
        eligible_themes = {
            theme: nodes_list for theme, nodes_list in theme_groups.items()
            if len(nodes_list) >= 2
        }
        
        logger.info(f"User {user_id}: Found {len(eligible_themes)} eligible themes with 2+ nodes")
        
        # Process each theme
        for normalized_theme, theme_nodes in eligible_themes.items():
            original_theme = theme_originals[normalized_theme]
            logger.info(f"Processing theme '{original_theme}' with {len(theme_nodes)} nodes")
            
            try:
                # Decrypt node texts
                decrypted_texts = []
                for node in theme_nodes:
                    decrypted_text = decrypt_node_text(node, user_key)
                    if decrypted_text.strip():
                        decrypted_texts.append(decrypted_text.strip())
                
                if not decrypted_texts:
                    logger.warning(f"No valid decrypted texts for theme '{original_theme}'")
                    continue
                
                # Generate summary and insight
                result = generate_summary_and_insight(original_theme, decrypted_texts)
                if not result:
                    logger.warning(f"Failed to generate summary for theme '{original_theme}', skipping")
                    continue
                
                # Create embedding
                embedding_text = f"Summary: {result['summary']}\nInsight: {result['insight']}"
                embedding = generate_embedding(embedding_text)
                
                if not embedding:
                    logger.warning(f"Failed to generate embedding for theme '{original_theme}', skipping")
                    continue
                
                # Create memory anchor
                anchor_data = MemoryAnchorCreate(
                    user_id=user_id,
                    theme=original_theme,
                    summary_text=result['summary'],
                    insight=result['insight'] if result['insight'] and result['insight'].strip() else None,
                    embedding=embedding
                )
                
                memory_anchor = create_memory_anchor(db, anchor_data)
                created_anchors.append(memory_anchor)
                
                # Mark nodes as used in anchor
                for node in theme_nodes:
                    node.is_used_in_anchor = True
                
                db.commit()
                logger.info(f"Created memory anchor for theme '{original_theme}'")
                
                # Add delay between OpenAI calls
                time.sleep(0.1)
                
            except Exception as e:
                logger.error(f"Failed to process theme '{original_theme}' for user {user_id}: {e}")
                db.rollback()
                continue
    
    except Exception as e:
        logger.error(f"Error processing user {user_id}: {e}")
        db.rollback()
    
    finally:
        db.close()
    
    logger.info(f"User {user_id}: Created {len(created_anchors)} memory anchors")
    return created_anchors


def run_weekly_anchor_job() -> Dict[str, Any]:
    """
    Run the weekly memory anchor job for all users
    
    Returns:
        Statistics about the processing run
    """
    logger.info("Starting weekly memory anchor job")
    start_time = time.time()
    
    db = next(get_db())
    stats = {
        'users_processed': 0,
        'anchors_created': 0,
        'users_with_anchors': 0,
        'processing_time': 0,
        'errors': []
    }
    
    try:
        # Get all users
        users = db.query(User).all()
        logger.info(f"Processing memory anchors for {len(users)} users")
        
        for user in users:
            try:
                user_anchors = process_user_memory_anchors(user.id)
                stats['users_processed'] += 1
                
                if user_anchors:
                    stats['anchors_created'] += len(user_anchors)
                    stats['users_with_anchors'] += 1
                
            except Exception as e:
                error_msg = f"Failed to process user {user.id}: {e}"
                logger.error(error_msg)
                stats['errors'].append(error_msg)
    
    except Exception as e:
        logger.error(f"Critical error in weekly anchor job: {e}")
        stats['errors'].append(f"Critical error: {e}")
    
    finally:
        db.close()
        stats['processing_time'] = time.time() - start_time
    
    logger.info(
        f"Weekly anchor job completed: {stats['users_processed']} users processed, "
        f"{stats['anchors_created']} anchors created, "
        f"{stats['users_with_anchors']} users received anchors, "
        f"took {stats['processing_time']:.2f} seconds"
    )
    
    return stats