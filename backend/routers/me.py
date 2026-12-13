from fastapi import APIRouter, Depends

from deps import get_user_id
from schemas import CreditsOut
from services import credits

router = APIRouter()


@router.get("/api/me/credits", response_model=CreditsOut)
def my_credits(user_id: str = Depends(get_user_id)):
    return credits.get_credits(user_id)
