"""
认证路由：登录、当前用户信息。
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from jose import jwt
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from config.app_config import get_app_settings
from pycore.api.responses import error_response, success_response

def _hash_password(password: str) -> str:
    from passlib.context import CryptContext
    return CryptContext(schemes=["bcrypt"], deprecated="auto").hash(password)


def _verify_password(plain: str, hashed: str) -> bool:
    from passlib.context import CryptContext
    return CryptContext(schemes=["bcrypt"], deprecated="auto").verify(plain, hashed)


router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1)


class LoginResponse(BaseModel):
    token: str
    user_id: int
    username: str
    expires_at: str


class MeResponse(BaseModel):
    user_id: int
    username: str


@router.post("/login")
async def login(
    body: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """登录：校验用户名密码，返回 JWT 与用户信息。"""
    settings = get_app_settings()
    r = await db.execute(select(User).where(User.username == body.username))
    user = r.scalar_one_or_none()
    if not user or not _verify_password(body.password, user.password_hash):
        resp, code = error_response(
            "用户名或密码错误",
            error_code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
        raise HTTPException(status_code=code, detail=resp.model_dump())
    # 签发 JWT
    expire = datetime.now(timezone.utc) + timedelta(seconds=settings.jwt_expire_seconds)
    payload = {"sub": str(user.id), "exp": expire}
    token = jwt.encode(
        payload,
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return success_response(
        data=LoginResponse(
            token=token,
            user_id=user.id,
            username=user.username,
            expires_at=expire.isoformat(),
        ).model_dump(),
        message="登录成功",
    )


@router.get("/me")
async def me(
    current_user: Annotated[User, Depends(get_current_user)],
):
    """当前用户信息（需携带 Authorization: Bearer <token>）。"""
    return success_response(
        data=MeResponse(user_id=current_user.id, username=current_user.username).model_dump(),
    )
