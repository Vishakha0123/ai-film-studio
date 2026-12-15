"""Provider interfaces (report section 16). Route code depends only on these."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ProviderError(Exception):
    """A provider call failed. `transient` errors are retried once (report section 30)."""

    def __init__(self, message: str, transient: bool = False):
        super().__init__(message)
        self.transient = transient


@dataclass
class ProviderResult:
    data: object
    provider: str
    model: str = ""
    usage: dict = field(default_factory=dict)
    cost: float = 0.0


class StoryProvider(ABC):
    name = "story"

    @abstractmethod
    async def plan_film(self, brief: dict) -> ProviderResult:
        """Return a FilmProject dict (camelCase) for the brief."""

    @abstractmethod
    async def edit(self, memory: dict, target: str, instruction: str, *, language: str = "en") -> ProviderResult:
        """Return the new value for memory[target] after applying the instruction."""

    @abstractmethod
    async def translate_film(self, memory: dict, language: str) -> ProviderResult:
        """Return the same FilmProject dict with every text value in `language` (a code like "ta")."""

    async def write_part(self, brief: dict, part: str) -> ProviderResult:
        """Only one part of the creator's film: "story", "screenplay" (with dialogue) or "lyrics" (the songs).
        Returns the FilmProject fields of that part (services.one_part.PART_FIELDS)."""
        raise NotImplementedError

    async def break_down_script(self, text: str, *, first_scene: int, numbered: bool) -> ProviderResult:
        """Production breakdown of some screenplay pages: {"scenes": [...], "cast": [...]} (services.breakdown)."""
        raise ProviderError(f"{self.__class__.__name__} can't break down scripts")

    # Long film (10 minutes – 2 hours): planned in steps because no model writes a feature film in one reply
    async def write_treatment(self, bible: dict, *, minutes: int, language: str) -> ProviderResult:
        """Return {"story", "acts", "subplots", "characters"}: the premise grown into a feature-length story and cast."""
        raise ProviderError(f"{self.__class__.__name__} can't plan long films")

    async def outline_scenes(self, bible: dict, *, first: int, last: int, total: int, target_seconds: int,
                             story_so_far: list[dict], language: str) -> ProviderResult:
        """Return {"scenes": [...]} for scenes first..last of the film."""
        raise ProviderError(f"{self.__class__.__name__} can't plan long films")

    async def break_down_scene(self, bible: dict, scene: dict, *, total: int, shot_count: int, shot_seconds: int,
                               previous: str, next_scene: str, language: str,
                               direction: str = "") -> ProviderResult:
        """Return {"script", "continuity", "shots": [...]} for one scene."""
        raise ProviderError(f"{self.__class__.__name__} can't plan long films")

    # --- AI-enhanced production features (optional, used by production modules) ---

    async def analyze_songs(self, screenplay: str, *, title: str, genre: str, tone: str, language: str) -> ProviderResult:
        """Analyze screenplay and recommend songs: count, titles, purposes, moods, scenes."""
        raise ProviderError(f"{self.__class__.__name__} can't analyze songs")

    async def suggest_locations(self, locations: list[dict], *, country: str, state: str, city: str,
                                genre: str, tone: str) -> ProviderResult:
        """Suggest real filming locations for breakdown locations based on production region."""
        raise ProviderError(f"{self.__class__.__name__} can't suggest locations")

    async def generate_budget(self, *, title: str, genre: str, language: str, total_scenes: int,
                              total_pages: float, shooting_days: int, cast_count: int,
                              location_count: int, locations: str, cast: str,
                              production_base: str, currency: str) -> ProviderResult:
        """Generate Low/Standard/High budget scenarios for the film."""
        raise ProviderError(f"{self.__class__.__name__} can't generate budgets")

    async def generate_production_plan(self, *, title: str, genre: str, total_scenes: int,
                                       shooting_days: int, cast_count: int, location_count: int,
                                       locations: str, cast: str, budget_status: str,
                                       current_date: str = "") -> ProviderResult:
        """Generate production plan with milestones, tasks, schedule, risks."""
        raise ProviderError(f"{self.__class__.__name__} can't generate production plans")


class ImageProvider(ABC):
    @abstractmethod
    async def generate_image(self, prompt: str, *, size: str = "1536x1024", references: list[bytes] | None = None,
                             negative_prompt: str = "") -> ProviderResult:
        """Return image bytes (PNG/SVG) in `data`. `negative_prompt` lists what the image must not look like."""


class VideoProvider(ABC):
    @abstractmethod
    async def generate_video(self, prompt: str, *, image_url: str, duration: int, quality: str, aspect_ratio: str) -> ProviderResult:
        """Return a video URL (str) in `data`, or None if the provider produces no video."""


class STTProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio: bytes, *, filename: str, language: str = "en-IN") -> ProviderResult:
        """Return the transcript (str) in `data`."""


class TTSProvider(ABC):
    @abstractmethod
    async def generate_voice(self, text: str, *, language: str = "en-IN", speaker: str | None = None,
                             pace: float = 1.0) -> ProviderResult:
        """Return audio bytes (WAV) in `data`."""
