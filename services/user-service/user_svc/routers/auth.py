from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from user_svc.database import get_db
from user_svc.models.user import User
from user_svc.schemas.user import UserRegister, UserLogin, UserOut, UserUpdate, TokenOut
from user_svc.core.security import hash_password, verify_password
from user_svc.core.auth import create_access_token, get_current_user
from user_svc.core.ratelimit import (
    client_ip,
    login_fail_limiter,
    make_ip_limiter,
    register_limiter,
)
from user_svc.core.streak import update_streak
from user_svc.core.achievements import evaluate_achievements

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(make_ip_limiter(register_limiter))],
)
def register(body: UserRegister, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="Username already taken")

    user = User(
        username=body.username,
        email=body.email,
        password_hash=hash_password(body.password),
        gender=body.gender,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenOut)
def login(body: UserLogin, request: Request, db: Session = Depends(get_db)):
    # Brute-force protection: only FAILED attempts are counted, keyed by IP+email.
    fail_key = f"{client_ip(request)}:{body.email.lower()}"
    login_fail_limiter.check(fail_key)

    user = db.query(User).filter(User.email == body.email, User.is_active.is_(True)).first()
    if not user or not verify_password(body.password, user.password_hash):
        login_fail_limiter.record(fail_key)
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # Successful login clears the failure counter for this identity.
    login_fail_limiter.clear(fail_key)

    # Advance the daily engagement streak on login.
    update_streak(db, user)
    evaluate_achievements(db, user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserOut)
def update_me(body: UserUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.bio is not None:
        current_user.bio = body.bio
    if body.avatar_url is not None:
        current_user.avatar_url = body.avatar_url
    if body.gender is not None:
        current_user.gender = body.gender
    db.commit()
    db.refresh(current_user)
    return current_user


class PushTokenBody(BaseModel):
    push_token: str


@router.post("/push-token", status_code=200)
def register_push_token(
    body: PushTokenBody,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Store the Expo push token for the authenticated user."""
    current_user.push_token = body.push_token
    db.commit()
    return {"ok": True}


@router.post("/check-in", status_code=200)
def daily_check_in(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Advance the user's daily streak. Idempotent within the same UTC day —
    the app can safely call this on every cold start / foreground.
    """
    result = update_streak(db, current_user)
    # A longer streak may unlock dedication badges (streak XP may also level up).
    result["achievements_unlocked"] = evaluate_achievements(db, current_user)
    db.commit()
    return result
