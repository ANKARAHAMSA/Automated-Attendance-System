"""Settings that come from the environment or .env (paths and secrets).

Anything an administrator changes day to day lives in the database instead; see preferences.py.
"""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATTENDANCE_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    telegram_token: SecretStr = SecretStr("")
    telegram_chat_id: str = ""
    id_model: Path = Path("best.pt")
    session_days: int = 14

    @property
    def database(self) -> Path:
        return self.data_dir / "attendance.db"

    @property
    def faces_dir(self) -> Path:
        return self.data_dir / "faces"

    @property
    def snapshots_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def telegram_ready(self) -> bool:
        return bool(self.telegram_token.get_secret_value() and self.telegram_chat_id)

    def make_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.chmod(0o700)  # face images and password hashes live here
        for path in (self.faces_dir, self.snapshots_dir, self.models_dir):
            path.mkdir(exist_ok=True)
