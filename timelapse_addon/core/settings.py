"""Settings dataclasses (pure Python)."""
from dataclasses import dataclass, asdict, field

TIERS = {"720p": 1280, "900p": 1600, "1080p": 1920, "1440p": 2560, "4k": 3840}
QUALITIES = ("small", "good", "high", "max")
CODECS = ("h264", "hevc")


@dataclass
class SessionSettings:
    """Fixed when the session is created."""
    resolution: str = "1080p"          # D35: 900p looked too soft
    quality: str = "good"
    codec: str = "h264"
    full_window: bool = False      # fixed per session: output aspect follows the capture source

    def validate(self):
        if self.resolution not in TIERS:
            raise ValueError(f"unknown resolution {self.resolution!r}")
        if self.quality not in QUALITIES:
            raise ValueError(f"unknown quality {self.quality!r}")
        if self.codec not in CODECS:
            raise ValueError(f"unknown codec {self.codec!r}")
        return self

    @property
    def long_edge(self):
        return TIERS[self.resolution]

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        known = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__}
        return cls(**known).validate()


@dataclass
class RuntimeSettings:
    recording: bool = False
    record_undo: bool = True
    record_full_window: bool = False
    skip_identical_frames: bool = True
    settle_ms: int = 300
    view_poll_hz: int = 4
    view_sample_hz: int = 10            # D34 (was 15)


@dataclass
class ExportSettings:
    playback_fps: int = 30
    hold_last_frame_s: float = 2.0
    use_gpu_encoder: bool = False
    ffmpeg_path: str = ""


@dataclass
class Status:
    """What the panel's single status line shows. Written by the engine/worker, read by UI."""
    text: str = "Paused"
    live_frames: int = 0
    dropped: int = 0
    errors: int = 0
    extra: dict = field(default_factory=dict)
