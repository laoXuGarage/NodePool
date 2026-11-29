"""Shared API dependencies."""
from fastapi import Depends

from backend.api import auth

protected = [Depends(auth.require_auth)]
