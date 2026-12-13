import uuid

from fastapi import Header, HTTPException


def get_user_id(x_user_id: str | None = Header(default=None)) -> str:
    """Идентификатор пользователя из заголовка X-User-Id (UUID из localStorage)."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Не передан заголовок X-User-Id")
    try:
        return str(uuid.UUID(x_user_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="X-User-Id должен быть UUID")
