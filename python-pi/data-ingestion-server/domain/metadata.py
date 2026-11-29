from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass
class Metadata:
    created_date: datetime
    last_updated_date: datetime

    @classmethod
    def now(cls) -> "Metadata":
        now = datetime.now(UTC)
        return cls(now, now)
