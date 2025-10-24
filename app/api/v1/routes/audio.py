"""
Audio processing routes for API v1.
"""
from fastapi import APIRouter, File, Form, HTTPException, status, UploadFile, Depends
from fastapi.responses import JSONResponse, StreamingResponse, Response
from sqlalchemy.orm import Session
from uuid import UUID
from pydantic import BaseModel
import re
import json
import base64

from app.utils.audio_utils import transcribe_audio
from app.db.database import get_db
from app.repositories import user_repository
from fastapi import Request
from app.utils.jwt_utils import verify_access_token, verify_refresh_token
from app.utils.openai_utils import client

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
    if file_size < 1500:  # Less than 1.5KB likely phantom audio (stricter)
        logger.warning(f"Audio file too small ({file_size} bytes), rejecting as phantom audio")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio too short - please speak for at least 1-2 seconds"
        )
    
    if file_size > 25000000:  # 25MB limit (Whisper API limit)
        logger.warning(f"Audio file too large ({file_size} bytes), rejecting")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio file too large - please keep recordings under 3 minutes"
        )
    
    # Audio format and quality preprocessing
    if duration_int and duration_int < 1:  # Less than 1 second
        logger.warning(f"Audio duration too short ({duration_int}s), likely phantom audio")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please speak for at least 1-2 seconds for clear transcription"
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
        
        # Import the quality assessment function
        from app.utils.audio_utils import assess_transcription_quality
        
        # Check transcription quality to detect question marks and poor audio
        quality_check = assess_transcription_quality(
            transcribed_text, 
            user_language, 
            duration_int
        )
        
        # If quality is poor due to question marks or failure patterns, provide helpful feedback
        if not quality_check['is_good_quality']:
            reason = quality_check.get('reason', 'unknown')
            
            if reason in ['poor_audio_quality', 'whisper_failure_pattern']:
                logger.warning(f"Poor transcription quality detected: {reason} - '{transcribed_text}'")
                
                # Provide user-friendly error message for poor audio quality
                if '??' in transcribed_text or quality_check.get('question_mark_ratio', 0) > 0.3:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Audio quality too poor to transcribe clearly. Please try speaking more clearly, closer to the microphone, or in a quieter environment."
                    )
                
                # For other failure patterns, suggest retrying
                detected_pattern = quality_check.get('detected_pattern', '')
                if detected_pattern:
                    logger.warning(f"Whisper failure pattern '{detected_pattern}' detected")
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Unable to understand the audio clearly. Please try speaking again."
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


class TTSRequest(BaseModel):
    text: str
    voice: str = "nova"


@router.post("/text-to-speech/", status_code=status.HTTP_200_OK)
async def text_to_speech(
    request: Request,
    tts_request: TTSRequest,
    db: Session = Depends(get_db)
):
    """
    Convert text to speech using OpenAI's TTS API.
    
    Args:
        tts_request: Request containing text and optional voice selection.
        
    Returns:
        Response: Audio data in MP3 format.
        
    Raises:
        HTTPException: If TTS generation fails.
    """
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        current_user_id = get_current_user_id_from_audio_request(request)
        logger.info(f"TTS request from user {current_user_id}: '{tts_request.text[:100]}...'")
        
        # Generate speech using OpenAI TTS
        response = client.audio.speech.create(
            model="tts-1",
            voice=tts_request.voice,
            input=tts_request.text,
            response_format="mp3"
        )
        
        # Get audio content
        audio_content = response.content
        
        logger.info(f"TTS generated {len(audio_content)} bytes for user {current_user_id}")
        
        return Response(
            content=audio_content,
            media_type="audio/mpeg",
            headers={
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff"
            }
        )
        
    except Exception as e:
        logger.error(f"TTS error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Text-to-speech failed: {str(e)}"
        )


@router.post("/text-to-speech/chunked/", status_code=status.HTTP_200_OK)
async def text_to_speech_chunked(
    request: Request,
    tts_request: TTSRequest,
    db: Session = Depends(get_db)
):
    """
    Convert text to speech with sentence-by-sentence chunking for lower latency.
    
    Args:
        tts_request: Request containing text and optional voice selection.
        
    Returns:
        JSONResponse: List of audio chunk URLs or base64 encoded audio.
        
    Raises:
        HTTPException: If TTS generation fails.
    """
    import logging
    import base64
    logger = logging.getLogger(__name__)
    
    try:
        current_user_id = get_current_user_id_from_audio_request(request)
        logger.info(f"Chunked TTS request from user {current_user_id}")
        
        sentences = re.split(r'(?<=[.!?])\s+', tts_request.text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        audio_chunks = []
        
        for i, sentence in enumerate(sentences):
            logger.info(f"Processing sentence {i+1}/{len(sentences)}: '{sentence[:50]}...'")
            
            response = client.audio.speech.create(
                model="tts-1",
                voice=tts_request.voice,
                input=sentence,
                response_format="mp3"
            )
            
            audio_data = b"".join(response.iter_bytes())
            audio_base64 = base64.b64encode(audio_data).decode('utf-8')
            
            audio_chunks.append({
                "index": i,
                "sentence": sentence,
                "audio": audio_base64
            })
        
        return JSONResponse({
            "chunks": audio_chunks,
            "total_sentences": len(sentences)
        })
        
    except Exception as e:
        logger.error(f"Chunked TTS error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Text-to-speech chunking failed: {str(e)}"
        )


@router.post("/text-to-speech/stream/")
async def text_to_speech_stream(
    request: Request,
    tts_request: TTSRequest,
    db: Session = Depends(get_db)
):
    """
    Stream text-to-speech audio chunks progressively using Server-Sent Events.
    Each sentence is generated and sent immediately for instant playback.
    
    Args:
        tts_request: Request containing text and optional voice selection.
        
    Returns:
        StreamingResponse: SSE stream of audio chunks as they're generated.
        
    Raises:
        HTTPException: If TTS generation fails.
    """
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        current_user_id = get_current_user_id_from_audio_request(request)
        logger.info(f"Streaming TTS request from user {current_user_id}")
        
        def generate_audio_stream():
            """Generate SSE stream of audio chunks."""
            try:
                # Split text into sentences
                sentences = re.split(r'(?<=[.!?])\s+', tts_request.text)
                sentences = [s.strip() for s in sentences if s.strip()]
                
                logger.info(f"Streaming {len(sentences)} sentences for TTS")
                
                # Send metadata first
                yield f"data: {json.dumps({'type': 'metadata', 'total_sentences': len(sentences)})}\n\n"
                
                # Generate and stream each sentence immediately
                for i, sentence in enumerate(sentences):
                    logger.info(f"Generating TTS chunk {i+1}/{len(sentences)}: '{sentence[:50]}...'")
                    
                    # Generate TTS for this sentence
                    response = client.audio.speech.create(
                        model="tts-1",
                        voice=tts_request.voice,
                        input=sentence,
                        response_format="mp3"
                    )
                    
                    # Convert to base64 and stream immediately
                    audio_data = b"".join(response.iter_bytes())
                    audio_base64 = base64.b64encode(audio_data).decode('utf-8')
                    
                    chunk_data = {
                        "type": "chunk",
                        "index": i,
                        "sentence": sentence,
                        "audio": audio_base64
                    }
                    
                    yield f"data: {json.dumps(chunk_data)}\n\n"
                    logger.info(f"Streamed chunk {i+1}/{len(sentences)}")
                
                # Send completion signal
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
                logger.info(f"TTS streaming completed for user {current_user_id}")
                
            except Exception as e:
                logger.error(f"Streaming TTS error: {e}", exc_info=True)
                error_data = {"type": "error", "message": str(e)}
                yield f"data: {json.dumps(error_data)}\n\n"
        
        return StreamingResponse(
            generate_audio_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive"
            }
        )
        
    except Exception as e:
        logger.error(f"TTS streaming setup error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Text-to-speech streaming failed: {str(e)}"
        )