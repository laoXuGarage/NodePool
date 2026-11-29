"""Authentication endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Response

from backend import config
from backend.api import auth
from backend.api.deps import protected
from backend.database import db
from backend.models.schemas import LoginIn, PasswordIn

router = APIRouter(prefix="/auth")


@router.post("/login")
async def login(payload: LoginIn, response: Response):
    if not auth.verify_password(payload.password):
        db.append_log("WARN", "认证", "登录失败：密码错误")
        raise HTTPException(status_code=401, detail="密码错误")
    token = auth.make_token()
    auth.set_session(response, token)
    return {"ok": True}


@router.post("/logout")
async def logout(response: Response):
    auth.clear_session(response)
    return {"ok": True}


@router.get("/me", dependencies=protected)
async def me():
    return {"user": "admin", "version": config.VERSION}


@router.post("/password", dependencies=protected)
async def change_password(payload: PasswordIn):
    if not auth.verify_password(payload.old_password):
        raise HTTPException(status_code=400, detail="当前密码错误")
    db.set_setting("admin_password_hash", auth.hash_password(payload.new_password))
    db.append_log("INFO", "认证", "管理员密码已修改")
    return {"ok": True}
