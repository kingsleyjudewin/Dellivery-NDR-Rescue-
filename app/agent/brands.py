"""Per-brand tone, allowed actions and languages, from config/brands.yaml (G2)."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FILE = Path(__file__).parents[2] / "config" / "brands.yaml"
ACTIONS = ("reattempt", "address", "prepaid", "rto")
LANGUAGES = ("en", "hi", "hinglish", "ta")
TONES = {"standard": "opening", "apologetic": "opening_apologetic"}  # tone -> approved wording of the first message


@dataclass(frozen=True)
class Brand:
    tone: str = "standard"
    actions: tuple[str, ...] = ACTIONS
    languages: tuple[str, ...] = LANGUAGES

    @property
    def opening(self) -> str:
        return TONES[self.tone]

    def language(self, wanted: str, otherwise: str | None = None) -> str:
        """The wanted language if the brand offers it, else `otherwise` or the brand's first."""
        return wanted if wanted in self.languages else otherwise or self.languages[0]


@dataclass(frozen=True)
class Config:
    default: Brand = field(default_factory=Brand)
    named: dict = field(default_factory=dict)

    def of(self, name: str | None) -> Brand:
        return self.named.get(name, self.default)


def _brand(entry: dict, base: Brand, where: str) -> Brand:
    unknown = set(entry) - {"tone", "actions", "languages"}
    tone = entry.get("tone", base.tone)
    actions = tuple(entry.get("actions", base.actions))
    languages = tuple(entry.get("languages", base.languages))
    if unknown or tone not in TONES or set(actions) - set(ACTIONS) or set(languages) - set(LANGUAGES) or not languages:
        raise ValueError(f"config/brands.yaml: {where} is not valid")
    return Brand(tone, actions, languages)


def parse(data: dict) -> Config:
    default = _brand(data.get("defaults") or {}, Brand(), "defaults")
    return Config(default, {name: _brand(entry or {}, default, name) for name, entry in (data.get("brands") or {}).items()})


def load(path: Path = FILE) -> Config:
    return parse(yaml.safe_load(path.read_text()) or {}) if path.exists() else Config()


CONFIG = load()  # read once at start, so a wrong file stops the start


def of(name: str | None) -> Brand:
    return CONFIG.of(name)
