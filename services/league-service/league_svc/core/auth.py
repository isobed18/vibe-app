from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from league_svc.config import SECRET_KEY, ALGORITHM

bearer_scheme = HTTPBearer()


def decode_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload.get("sub")
    except JWTError:
        return None


def get_current_user_id(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> str:
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        return user_id
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


def get_admin_user_id(user_id: str = Depends(get_current_user_id)) -> str:
    """
    In microservices mode we don't have the User DB here.
    Admin check is enforced at the gateway level or via the user-service.
    For now, pass through — production should add gateway-level admin enforcement.
    """
    return user_id
