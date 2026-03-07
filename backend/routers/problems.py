from fastapi import APIRouter

from data.problems import PROBLEMS

router = APIRouter(tags=["problems"])


@router.get("/problems")
async def list_problems() -> dict[str, list[dict]]:
    return {"problems": PROBLEMS}
