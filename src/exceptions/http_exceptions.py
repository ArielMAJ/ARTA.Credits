from datetime import datetime

from fastapi import HTTPException, status


class CredentialsException(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized: Invalid or missing API-KEY",
        )


class AdminOnlyException(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN, detail="Only admins can do this"
        )


class Refused(HTTPException):
    """The project decides what to say to people, from the code."""

    def __init__(self, status_code: int, code: str, message: str, **more: object):
        super().__init__(status_code, {"code": code, "message": message, **more})


class NotEnoughCreditsException(Refused):
    def __init__(self, price: int, limit: str, resets_at: datetime | None = None):
        super().__init__(
            status.HTTP_402_PAYMENT_REQUIRED,
            "NO_CREDITS",
            "There aren't enough credits for this",
            price=price,
            # What ended: the `session` of the person, or the `allowance` of all
            limit=limit,
            # When waiting is enough
            resets_at=resets_at.isoformat() if resets_at else None,
        )


class DailyLimitException(Refused):
    def __init__(self, code: str, resets_at: datetime):
        super().__init__(
            status.HTTP_429_TOO_MANY_REQUESTS,
            code,
            "The limit of the day was reached",
            resets_at=resets_at.isoformat(),
        )


class AlreadyChargedException(Refused):
    def __init__(self):
        super().__init__(
            status.HTTP_409_CONFLICT, "ALREADY_CHARGED", "This was already charged"
        )


class CreditsBelowZeroException(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="You can't take more credits than the person has.",
        )


class NotFoundException(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


class TakenException(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="There is already a project with this id",
        )


class TooBusyException(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests at the same time. Try again in a moment.",
        )
