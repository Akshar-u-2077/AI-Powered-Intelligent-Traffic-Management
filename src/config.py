"""Application configuration, environment loading, and SUMO detection."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SUMO_FILES_DIR = PROJECT_ROOT / "sumo_files"
ROUTES_DIR = SUMO_FILES_DIR / "routes"
NETWORK_NODES_FILE = SUMO_FILES_DIR / "network.nod.xml"
NETWORK_EDGES_FILE = SUMO_FILES_DIR / "network.edg.xml"
NETWORK_CONNECTIONS_FILE = SUMO_FILES_DIR / "network.con.xml"
NETWORK_NET_FILE = SUMO_FILES_DIR / "network.net.xml"
SIMULATION_CONFIG_FILE = SUMO_FILES_DIR / "simulation.sumocfg"
DATA_DIR = PROJECT_ROOT / "data"
GENERATED_DATA_DIR = DATA_DIR / "generated"
RESULTS_DATA_DIR = DATA_DIR / "results"

# Canonical network identifiers for Junction A and Junction B
TRAFFIC_LIGHT_IDS: tuple[str, ...] = ("J_A", "J_B")
CONNECTING_EDGES: tuple[str, ...] = ("J_A_to_J_B", "J_B_to_J_A")

APPROACH_TO_ENTRY_EDGE: dict[str, str] = {
    "J_A_north": "N_A_to_J_A",
    "J_A_south": "S_A_to_J_A",
    "J_A_west": "W_A_to_J_A",
    "J_B_north": "N_B_to_J_B",
    "J_B_south": "S_B_to_J_B",
    "J_B_east": "E_B_to_J_B",
}

# Configurable scenario presets (arrival rates in vehicles/hour per entry approach)
SCENARIO_PRESET_RATES: dict[str, dict[str, float]] = {
    "balanced": {
        "J_A_north": 350.0,
        "J_A_south": 350.0,
        "J_A_west": 350.0,
        "J_B_north": 350.0,
        "J_B_south": 350.0,
        "J_B_east": 350.0,
    },
    "asymmetric": {
        "J_A_north": 650.0,
        "J_A_south": 650.0,
        "J_A_west": 200.0,
        "J_B_north": 550.0,
        "J_B_south": 550.0,
        "J_B_east": 200.0,
    },
    "corridor_surge": {
        "J_A_north": 250.0,
        "J_A_south": 250.0,
        "J_A_west": 900.0,
        "J_B_north": 300.0,
        "J_B_south": 300.0,
        "J_B_east": 250.0,
    },
    "peak_rush_hour": {
        "J_A_north": 750.0,
        "J_A_south": 750.0,
        "J_A_west": 650.0,
        "J_B_north": 700.0,
        "J_B_south": 700.0,
        "J_B_east": 600.0,
    },
}

SCENARIO_PRESET_DESCRIPTIONS: dict[str, str] = {
    "balanced": "Moderate, uniform arrival rates across all approaches at Junction A and Junction B.",
    "asymmetric": "Heavy North-South cross-traffic compared to lighter East-West arterial traffic.",
    "corridor_surge": "Heavy Eastbound corridor demand entering Junction A West toward Junction B.",
    "peak_rush_hour": "High saturation demand across all external approaches at both intersections.",
}

# Load .env from project root if present without overriding explicit env vars
load_dotenv(PROJECT_ROOT / ".env", override=False)


@dataclass(frozen=True)
class SignalTimingDefaults:
    """Default signal phase durations in seconds."""

    fixed_ns_green_sec: int = 30
    fixed_ew_green_sec: int = 30
    yellow_sec: int = 3
    adaptive_min_green_sec: int = 10
    adaptive_max_green_sec: int = 60
    starvation_limit_sec: int = 50


@dataclass(frozen=True)
class AppSettings:
    """Centralized application settings loaded from environment variables."""

    openai_api_key: str | None
    openai_model: str
    sumo_home: Path | None
    sumo_binary: str | None
    sumo_gui_binary: str | None
    netconvert_binary: str | None
    default_duration_sec: int
    default_random_seed: int
    default_congestion_threshold: float
    timing: SignalTimingDefaults = SignalTimingDefaults()

    @property
    def is_sumo_available(self) -> bool:
        """Return True if headless SUMO binary is discoverable."""
        return self.sumo_binary is not None

    @property
    def is_openai_configured(self) -> bool:
        """Return True if a non-placeholder OpenAI API key is configured."""
        return bool(
            self.openai_api_key
            and self.openai_api_key.strip()
            and self.openai_api_key.strip() != "your_openai_api_key_here"
        )


def _find_sumo_tool(tool_name: str, sumo_home: Path | None) -> str | None:
    """Locate a SUMO executable from PATH or SUMO_HOME/bin."""
    in_path = shutil.which(tool_name)
    if in_path:
        return in_path

    if sumo_home is not None:
        bin_dir = sumo_home / "bin"
        for suffix in (".exe", ""):
            candidate = bin_dir / f"{tool_name}{suffix}"
            if candidate.is_file():
                return str(candidate)
    return None


def _read_windows_registry_sumo_home() -> str | None:
    """Read SUMO_HOME from Windows User or Machine environment registry keys."""
    if os.name != "nt":
        return None
    try:
        import winreg

        locations = [
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        ]
        for root, subkey in locations:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "SUMO_HOME")
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            except OSError:
                continue
    except Exception:
        return None
    return None


def detect_sumo_home() -> Path | None:
    """Detect SUMO_HOME from environment, Windows registry, or standard install paths."""
    candidates: list[Path] = []

    env_home = os.getenv("SUMO_HOME")
    if env_home:
        candidates.append(Path(env_home))

    reg_home = _read_windows_registry_sumo_home()
    if reg_home:
        candidates.append(Path(reg_home))

    sumo_in_path = shutil.which("sumo")
    if sumo_in_path:
        candidates.append(Path(sumo_in_path).resolve().parent.parent)

    candidates.extend(
        [
            Path(r"C:\Program Files\SUMO"),
            Path(r"C:\Program Files (x86)\SUMO"),
            Path(r"C:\Program Files (x86)\Eclipse\Sumo"),
            Path(r"C:\Program Files\Eclipse\Sumo"),
        ]
    )

    for candidate in candidates:
        if (candidate / "bin").is_dir():
            return candidate

    return None


def get_settings() -> AppSettings:
    """Build and return validated runtime settings."""
    sumo_home = detect_sumo_home()
    if sumo_home is not None and not os.getenv("SUMO_HOME"):
        os.environ["SUMO_HOME"] = str(sumo_home)
    return AppSettings(
        openai_api_key=os.getenv("OPENAI_API_KEY"),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        sumo_home=sumo_home,
        sumo_binary=_find_sumo_tool("sumo", sumo_home),
        sumo_gui_binary=_find_sumo_tool("sumo-gui", sumo_home),
        netconvert_binary=_find_sumo_tool("netconvert", sumo_home),
        default_duration_sec=int(os.getenv("DEFAULT_SIMULATION_DURATION", "600")),
        default_random_seed=int(os.getenv("DEFAULT_RANDOM_SEED", "42")),
        default_congestion_threshold=float(
            os.getenv("DEFAULT_CONGESTION_THRESHOLD", "0.75")
        ),
    )
