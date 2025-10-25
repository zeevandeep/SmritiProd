"""
JWT Authentication utilities for API endpoints.

This module provides authentication dependencies for FastAPI routes
that verify JWT tokens from cookies and extract user information.
"""
from typing import Optional
from uuid import UUID

from fastapi import Request, HTTPException, status, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.utils.jwt_utils import verify_access_token, verify_refresh_token
from app.repositories import user_repository


def get_current_user_from_jwt(request: Request, db: Session = Depends(get_db)) -> str:
    """
    Extract and verify user ID from JWT tokens in cookies.
    Tries access token first, falls back to refresh token if access token is expired.
    
    Args:
        request: FastAPI request object containing cookies
        db: Database session
        
    Returns:
        str: User ID from verified JWT token
        
    Raises:
        HTTPException: If authentication fails or token is invalid
    """
    # Try access token first
    access_token = request.cookies.get("smriti_access_token")
    
    if access_token:
        payload = verify_access_token(access_token)
        if payload:
            user_id = payload.get("sub")
            if user_id:
                # Verify user exists
                user = user_repository.get_user(db, user_id=UUID(user_id))
                if user:
                    return user_id
    
    # Access token invalid/expired, try refresh token
    refresh_token = request.cookies.get("smriti_refresh_token")
    if refresh_token:
        user_id = verify_refresh_token(refresh_token)
        if user_id:
            # Verify user exists
            user = user_repository.get_user(db, user_id=UUID(user_id))
            if user:
                return user_id
    
    # Both tokens failed
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required"
    )


def verify_user_access(user_id: str, current_user_id: str) -> None:
    """
    Verify that the current user has access to the requested user's data.
    
    Args:
        user_id: The user ID being accessed
        current_user_id: The authenticated user's ID
        
    Raises:
        HTTPException: If user doesn't have access to the requested data
    """
    if user_id != current_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Cannot access another user's data"
        )


def get_current_user_optional(request: Request) -> Optional[str]:
    """
    Extract user ID from JWT token without raising exceptions.
    
    Args:
        request: FastAPI request object containing cookies
        
    Returns:
        Optional[str]: User ID if token is valid, None otherwise
    """
    try:
        access_token = request.cookies.get("smriti_access_token")
        if not access_token:
            return None
            
        payload = verify_access_token(access_token)
        if not payload:
            return None
            
        return payload.get("sub")
    except Exception:
        return None