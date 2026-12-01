from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"


def ensure_env_file() -> None:
    if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
        shutil.copyfile(ENV_EXAMPLE, ENV_FILE)


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "tak", "yes", "on"}


def _int(value: str | None, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value or default)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _profile_folder_name(label: str, account_id: int) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", label).strip(" .")
    return cleaned or f"konto{account_id}"


@dataclass(frozen=True)
class Account:
    id: int
    label: str
    email: str
    app_password: str
    chrome_profile: Path

    @property
    def configured(self) -> bool:
        return bool(self.email and self.app_password)

    def public(self) -> dict[str, object]:
        return {
            "id": self.id,
            "label": self.label,
            "email": self.email,
            "configured": self.configured,
            "profile": str(self.chrome_profile),
        }


@dataclass(frozen=True)
class Settings:
    root: Path
    data_dir: Path
    database_path: Path
    workbook_path: Path
    host: str
    port: int
    send_mode: str
    dry_run: bool
    delay_seconds: int
    chrome_path: str
    accounts: tuple[Account, Account, Account]
    auto_min_delay: int = 45
    auto_max_delay: int = 120
    daily_limit: int = 30


def load_settings() -> Settings:
    ensure_env_file()
    file_values = _load_env_file(ENV_FILE)

    def get(name: str, default: str = "") -> str:
        return os.environ.get(name, file_values.get(name, default)).strip()

    profile_root = Path(
        os.environ.get("LOCALAPPDATA", str(ROOT / "chromium_profiles"))
    ) / "LokalnyMailer" / "profile"
    accounts: list[Account] = []
    for account_id in range(1, 4):
        label = get(f"ACCOUNT_{account_id}_LABEL", f"Konto {account_id}")
        profile_value = get(f"CHROME_PROFILE_{account_id}")
        if profile_value:
            profile = Path(profile_value).expanduser()
            if not profile.is_absolute():
                profile = ROOT / profile
        else:
            profile = profile_root / _profile_folder_name(label, account_id)
        accounts.append(
            Account(
                id=account_id,
                label=label,
                email=get(f"ACCOUNT_{account_id}_EMAIL"),
                app_password=get(f"ACCOUNT_{account_id}_APP_PASSWORD").replace(" ", ""),
                chrome_profile=profile,
            )
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    send_mode = get("MAILER_SEND_MODE", "auto").lower()
    if send_mode not in {"auto", "browser", "smtp"}:
        send_mode = "auto"
    auto_min = _int(get("MAILER_AUTO_MIN_DELAY"), 45, 5, 3600)
    auto_max = max(auto_min, _int(get("MAILER_AUTO_MAX_DELAY"), 120, 5, 3600))
    return Settings(
        root=ROOT,
        data_dir=DATA_DIR,
        database_path=DATA_DIR / "mailer.sqlite3",
        workbook_path=DATA_DIR / "wiadomosci.xlsx",
        host="127.0.0.1",
        port=_int(get("MAILER_PORT"), 8765, 1024, 65535),
        send_mode=send_mode,
        dry_run=_bool(get("MAILER_DRY_RUN"), True),
        delay_seconds=_int(get("MAILER_DELAY_SECONDS"), 5, 0, 60),
        chrome_path=get("CHROME_PATH"),
        accounts=tuple(accounts),
        auto_min_delay=auto_min,
        auto_max_delay=auto_max,
        daily_limit=_int(get("MAILER_DAILY_LIMIT"), 30, 0, 2000),
    )
