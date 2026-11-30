from typing import Any, Optional

from fastapi import HTTPException


generation_storage: Optional[Any] = None


def _get_generation_storage() -> Any:
    if generation_storage is not None:
        return generation_storage

    from .generation_storage import generation_storage as storage

    return storage


async def get_owned_generation_or_403(generation_id: str, auth_info: dict) -> dict:
    if auth_info.get("is_anonymous") or not auth_info.get("authenticated"):
        raise HTTPException(status_code=401, detail="Authentication required")

    user_id = auth_info.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Authenticated user has no user_id")

    row = await _get_generation_storage().get_generation(generation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Generation not found")

    if row.get("user_type") != "authenticated" or row.get("user_id") != user_id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to access this generation",
        )

    return row


def require_generation_access(row: dict, auth_info: dict, *, allow_community: bool = False) -> None:
    if allow_community and row.get("is_community") and row.get("status") == "completed":
        return
    if owns_generation(row, auth_info):
        return
    # Do not reveal whether another user's private generation exists.
    raise HTTPException(status_code=404, detail="Generation not found")


def owns_generation(row: dict, auth_info: dict) -> bool:
    owner_type = "authenticated" if auth_info.get("authenticated") else "anonymous"
    if (auth_info.get("user_id") and row.get("user_type") == owner_type
            and row.get("user_id") == auth_info["user_id"]):
        return True
    # Login and guest claiming can race; the original guest proof still works.
    return bool(row.get("user_type") == "anonymous" and auth_info.get("guest_user_id")
                and row.get("user_id") == auth_info["guest_user_id"])


async def get_generation_or_404(generation_id: str, auth_info: dict) -> dict:
    row = await _get_generation_storage().get_generation(generation_id)
    if not row:
        raise HTTPException(status_code=404, detail="Generation not found")
    # Editing completed geometry creates a new generation owned by the caller.
    if row.get("status") != "completed":
        require_generation_access(row, auth_info)
    return row
