"""
Audio processing routes for API v1.
"""
from fastapi import APIRouter, File, Form, HTTPException, status, UploadFile, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from uuid import UUID

from app.utils.audio_utils import transcribe_audio
from app.db.database import get_db
from app.repositories import user_repository
from fastapi import Request
from app.utils.jwt_utils import verify_access_token, verify_refresh_token

router = APIRouter()


def get_current_user_id_from_audio_request(request: Request) -> str:
    """Extract current user ID from JWT token for audio requests."""
    # Check access token in cookies
    access_token = request.cookies.get('smriti_access_token')
    if access_token:
        payload = verify_access_token(access_token)
        if payload and isinstance(payload, dict):
            user_id = payload.get('sub')
            if user_id:
                return user_id
    
    # Check refresh token if access token is invalid
    refresh_token = request.cookies.get('smriti_refresh_token')
    if refresh_token:
        user_id = verify_refresh_token(refresh_token)
        if user_id:
            return user_id
    
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required"
    )

@router.post("/transcribe/", status_code=status.HTTP_200_OK)
async def transcribe_audio_file(
    request: Request,
    file: UploadFile = File(...), 
    duration_seconds: str = Form(None),
    db: Session = Depends(get_db)
):
    """
    Transcribe an audio file using OpenAI's Whisper model.
    
    Args:
        file: The audio file to transcribe.
        duration_seconds: Optional duration of the recording in seconds.
        
    Returns:
        JSONResponse: The transcribed text and duration.
        
    Raises:
        HTTPException: If the file is not an audio file or transcription fails.
    """
    # Log received parameters
    import logging
    logger = logging.getLogger(__name__)
    
    # Convert duration to int if provided
    duration_int = None
    if duration_seconds:
        try:
            duration_int = int(float(duration_seconds))
        except (ValueError, TypeError):
            logger.warning(f"Invalid duration format received: {duration_seconds}")
            duration_int = None
    
    logger.info(f"Received transcription request with duration: {duration_seconds} -> {duration_int}")
    
    # Check if the file is an audio file
    if file.content_type and not file.content_type.startswith("audio/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be an audio file"
        )
    
    # Get current user ID from JWT token
    current_user_id = get_current_user_id_from_audio_request(request)
    
    # Get user's language preference from database
    user_id_uuid = UUID(current_user_id)
    user_language = user_repository.get_user_language(db, user_id_uuid)
    logger.info(f"User language preference: {user_language}")
    
    # Read the file content
    file_content = await file.read()
    file_size = len(file_content)
    
    # Enhanced validation to prevent phantom audio transcription
    if file_size < 20000:  # Less than 20KB likely phantom audio
        logger.warning(f"Audio file too small ({file_size} bytes), rejecting as phantom audio")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio file too small - please speak clearly into the microphone"
        )
    
    if file_size > 10000000:  # More than 10MB is suspicious
        logger.warning(f"Audio file too large ({file_size} bytes), rejecting")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio file too large"
        )
    
    # Transcribe the audio with user's language preference
    filename = file.filename if file.filename else "audio.webm"
    logger.info(f"Starting transcription with file: {filename}, size: {file_size} bytes")
    
    try:
        transcribed_text = transcribe_audio(
            file_content, 
            filename=filename, 
            user_language=user_language,
            audio_duration=duration_int
        )
        
        if transcribed_text is None:
            logger.error("Transcription returned None - OpenAI API might have failed")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to transcribe audio - please try again"
            )
        
        logger.info(f"Transcription successful: '{transcribed_text[:100]}...' (duration: {duration_int}s)")
        return {
            "transcribed_text": transcribed_text,  # Fixed: frontend expects this field name
            "duration_seconds": duration_int
        }
        
    except Exception as e:
        logger.error(f"Transcription error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Transcription failed: {str(e)}"
        )