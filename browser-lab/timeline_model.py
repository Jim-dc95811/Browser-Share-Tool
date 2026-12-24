"""Timing-only reference model for the browser lab.

No encoder, actual signal, clock correlation measurement, or real-time queue.
All time values are integer nanoseconds, except incoming CEF audio PTS
(milliseconds as documented). Never turn a diagnostic gap into invented audio.
"""
from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable, Iterator

NS_PER_SECOND = 1_000_000_000


@dataclass(frozen=True)
class Cadence:
    fps_num: int = 30
    fps_den: int = 1
    sample_rate: int = 48_000

    def __post_init__(self):
        if min(self.fps_num, self.fps_den, self.sample_rate) <= 0:
            raise ValueError("rates must be positive")

    def deadline_ns(self, frame: int) -> int:
        if frame < 0:
            raise ValueError("negative frame index")
        return frame * NS_PER_SECOND * self.fps_den // self.fps_num

    def audio_boundary(self, frame: int) -> int:
        """Number of sample frames due before the indicated video boundary."""
        if frame < 0:
            raise ValueError("negative frame index")
        return frame * self.sample_rate * self.fps_den // self.fps_num

    def audio_range(self, frame: int) -> tuple[int, int]:
        return self.audio_boundary(frame), self.audio_boundary(frame + 1)


@dataclass(frozen=True)
class PictureEvent:
    arrival_ns: int
    picture_id: str | None  # None represents explicit source loss, not a still page


@dataclass(frozen=True)
class OutputTick:
    frame_index: int
    deadline_ns: int
    picture_id: str | None
    audio_from: int
    audio_until: int


def schedule_pictures(cadence: Cadence, events: Iterable[PictureEvent],
                      frame_count: int) -> Iterator[OutputTick]:
    """Model selecting the latest known image at each output deadline.

    Deliberately models paint arrival, NOT inherent picture PTS. No future
    paint may be used, and no stale image may survive explicit source loss.
    A valid but unchanged page preserves its last image. The real
    appliance needs bounded handoff queues and a measured scheduling delay.
    """
    if frame_count < 0:
        raise ValueError("negative frame count")
    pending = iter(events)
    last_arrival = -1
    latest = None

    def next_event():
        nonlocal last_arrival
        item = next(pending, None)
        if item is not None:
            if item.arrival_ns < 0 or item.arrival_ns < last_arrival:
                raise ValueError("events must be in nondecreasing arrival order")
            last_arrival = item.arrival_ns
        return item

    event = next_event()
    for i in range(frame_count):
        deadline = cadence.deadline_ns(i)
        while event is not None and event.arrival_ns <= deadline:
            latest = event.picture_id
            event = next_event()
        start, end = cadence.audio_range(i)
        yield OutputTick(i, deadline, latest, start, end)


@dataclass(frozen=True)
class PtsObservation:
    status: str
    mapped_sample: int
    expected_sample: int | None
    delta_samples: int | None
    packet_frames: int


class PcmPtsObserver:
    """Observe CEF packet continuity relative to a supplied epoch anchor.

    The caller must measure the anchor separately: this class does not map
    real video to audio or assume epoch time equals the monotonic clock.
    Small jitter can come from millisecond timestamp quantization.
    Discontinuities are reported, never fixed by rewriting, inserting,
    synthesizing or dropping audio. Reset explicitly when streams change.
    """

    def __init__(self, sample_rate: int, anchor_epoch_ms: int,
                 quantization_tolerance_ms: int = 1):
        if sample_rate <= 0 or quantization_tolerance_ms < 0:
            raise ValueError("invalid audio settings")
        self.rate = sample_rate
        self.anchor = anchor_epoch_ms
        self.tolerance = (sample_rate * quantization_tolerance_ms + 999) // 1000
        self.next_sample: int | None = None
        self.last_pts_ms: int | None = None

    def observe(self, pts_ms: int, frames: int) -> PtsObservation:
        if frames <= 0:
            raise ValueError("packet must contain positive sample frames")
        mapped = round(Fraction((pts_ms - self.anchor) * self.rate, 1000))
        expected = self.next_sample
        delta = None if expected is None else mapped - expected
        if expected is None:
            status = "first"
        elif self.last_pts_ms is not None and pts_ms < self.last_pts_ms:
            status = "reversed"
        elif abs(delta) <= self.tolerance:
            status = "continuous"
        elif delta > 0:
            status = "gap"
        else:
            status = "overlap"
        # Only the continuity bookkeeping moves. No packet data or timestamp
        # has been modified. Never move the frontier backwards after overlap.
        if status == "continuous":
            self.next_sample = expected + frames
        elif expected is None:
            self.next_sample = mapped + frames
        else:
            self.next_sample = max(expected, mapped + frames)
        self.last_pts_ms = pts_ms
        return PtsObservation(status, mapped, expected, delta, frames)
