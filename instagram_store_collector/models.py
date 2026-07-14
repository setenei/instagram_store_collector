from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ProfileData:
    username: str
    display_name: str = ""
    followers_count: int | None = None
    posts_count: int | None = None
    joined_year: int | None = None
    followers_exact: bool = False
    posts_exact: bool = False
    error: str = ""

    @property
    def joined_year_value(self) -> int | str:
        return self.joined_year if self.joined_year is not None else "Girilemedi"
