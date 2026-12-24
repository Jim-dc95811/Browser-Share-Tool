"""Incremental WebM indexing. No transcoding, no searching compressed data for magic bytes.

The original byte stream is preserved. We locate the initialization bytes and
Cluster offsets whose first video block is a random access point. The decoder
can rejoin at a retained anchor rather than the beginning of a long recording.
"""
from collections import deque

EBML = 0x1A45DFA3
SEGMENT = 0x18538067
CLUSTER = 0x1F43B675
TRACKS = 0x1654AE6B
INFO = 0x1549A966
TOP = {CLUSTER, TRACKS, INFO, 0x114D9B74, 0x1C53BB6B, 0x1254C367,
       0x1941A469, 0x1043A770, SEGMENT, EBML}
MAX_HEADER = 2 * 1024 * 1024
MAX_ELEMENT = 32 * 1024 * 1024
MAX_ANCHORS = 8192


def vint(data, pos, identifier=False):
    if pos >= len(data):
        return None
    first = data[pos]
    if first == 0:
        raise ValueError("Invalid EBML variable integer")
    n = 1
    mask = 0x80
    while not (first & mask):
        n += 1
        mask >>= 1
    if identifier and n > 4:
        raise ValueError("Invalid EBML ID length")
    if pos + n > len(data):
        return None
    value = int.from_bytes(data[pos:pos+n], "big")
    if not identifier:
        value &= (1 << (7*n)) - 1
        if value == (1 << (7*n)) - 1:
            value = None
    return value, n


def header(data, pos=0):
    ident = vint(data, pos, True)
    if ident is None:
        return None
    size = vint(data, pos + ident[1])
    if size is None:
        return None
    return ident[0], size[0], ident[1] + size[1]


def children(data):
    p = 0
    while p < len(data):
        h = header(data, p)
        if not h or h[1] is None:
            raise ValueError("Invalid finite EBML element")
        ident, size, length = h
        start = p + length
        end = start + size
        if end > len(data):
            raise ValueError("Incomplete EBML element")
        yield ident, data[start:end]
        p = end


def block_info(data):
    t = vint(data, 0)
    if not t or t[0] is None or len(data) < t[1] + 3:
        raise ValueError("Invalid WebM block")
    # Track number, signed relative timestamp, flags.
    return t[0], bool(data[t[1]+2] & 0x80)


class WebMIndex:
    def __init__(self):
        self.pending = bytearray()
        self.position = 0
        self.state = "ebml"
        self.header_bytes = bytearray()
        self.init = None
        self.video_tracks = set()
        self.media_tracks = set()
        self.cluster_start = None
        self.cluster_end = None
        self.first_video = False
        self.anchors = deque(maxlen=MAX_ANCHORS)  # (absolute byte offset, monotonic arrival time)
        self.seen_info = False
        self.timestamp_scale = 1000000  # nanoseconds per WebM timestamp tick
        self.cluster_timestamp = None
        self.latest_media = None
        self.media_anchors = deque(maxlen=MAX_ANCHORS)  # (offset, video seconds)

    def _consume(self, n, preamble=False):
        if preamble:
            self.header_bytes.extend(self.pending[:n])
            if len(self.header_bytes) > MAX_HEADER:
                raise ValueError("WebM initialization exceeds size limit")
        del self.pending[:n]
        self.position += n

    def _tracks(self, body):
        for ident, entry in children(body):
            if ident != 0xAE:
                continue
            num = typ = None
            for child, val in children(entry):
                if child == 0xD7:
                    if not 1 <= len(val) <= 8:
                        raise ValueError("Invalid TrackNumber size")
                    num = int.from_bytes(val, "big")
                elif child == 0x83:
                    if not 1 <= len(val) <= 8:
                        raise ValueError("Invalid TrackType size")
                    typ = int.from_bytes(val, "big")
            if typ in (1,2) and num:
                self.media_tracks.add(num)
            if typ == 1 and num:
                self.video_tracks.add(num)

    def _video_block(self, track, is_key, stamp, body):
        if track not in self.media_tracks:
            return
        ts = None
        if self.cluster_timestamp is not None:
            t = vint(body, 0)
            relative = int.from_bytes(body[t[1]:t[1]+2], "big", signed=True)
            ts = (self.cluster_timestamp + relative) * self.timestamp_scale / 1e9
            if 0 <= ts <= 1e10:
                self.latest_media = ts if self.latest_media is None else max(ts, self.latest_media)
            else:
                ts = None
        if track not in self.video_tracks or self.first_video:
            return
        self.first_video = True
        if is_key:
            self.anchors.append((self.cluster_start, stamp))
            if ts is not None:
                self.media_anchors.append((self.cluster_start, ts))

    def feed(self, data, stamp):
        self.pending.extend(data)
        while self.pending:
            if self.state == "cluster" and self.cluster_end is not None:
                if self.position == self.cluster_end:
                    self.state = "top"
                    continue
                if self.position > self.cluster_end:
                    raise ValueError("Cluster extends past its declared size")
            h = header(self.pending)
            if not h:
                break
            ident, size, hn = h
            if self.state == "ebml":
                if ident != EBML or size is None:
                    raise ValueError("Expected WebM EBML header")
                if size + hn > MAX_HEADER:
                    raise ValueError("Oversized EBML header")
                if len(self.pending) < hn + size:
                    break
                self._consume(hn + size, True)
                self.state = "segment"
                continue
            if self.state == "segment":
                if ident != SEGMENT:
                    raise ValueError("Expected WebM Segment")
                self._consume(hn, True)
                self.state = "top"
                continue
            if self.state == "cluster" and self.cluster_end is None and ident in TOP:
                self.state = "top"
                continue
            if self.state == "top" and ident == CLUSTER:
                if self.init is None:
                    if not self.video_tracks or not self.seen_info:
                        raise ValueError("WebM initialization lacks video Tracks or Info")
                    self.init = bytes(self.header_bytes)
                    self.header_bytes.clear()
                self.cluster_start = self.position
                self.cluster_end = None if size is None else self.position + hn + size
                self.first_video = False
                self.cluster_timestamp = None
                self._consume(hn)
                self.state = "cluster"
                continue
            if size is None:
                raise ValueError("Unexpected unknown-size WebM element")
            if size > MAX_ELEMENT:
                raise ValueError("WebM element exceeds size limit")
            n = hn + size
            if self.state == "cluster" and self.cluster_end is not None and self.position+n > self.cluster_end:
                raise ValueError("Invalid Cluster child size")
            if self.init is None and len(self.header_bytes)+n > MAX_HEADER:
                raise ValueError("Oversized WebM initialization")
            if len(self.pending) < n:
                break
            if self.state == "top":
                if ident == TRACKS:
                    self._tracks(bytes(self.pending[hn:n]))
                elif ident == INFO:
                    self.seen_info = True
                    for field, value in children(bytes(self.pending[hn:n])):
                        if field == 0x2AD7B1:
                            scale = int.from_bytes(value, "big")
                            if not 1 <= len(value) <= 8 or not 1 <= scale <= 10**9:
                                raise ValueError("Invalid timestamp scale")
                            self.timestamp_scale = scale
                elif ident in (EBML, SEGMENT):
                    raise ValueError("Unexpected new WebM recording")
            elif self.state == "cluster":
                if ident == 0xE7:
                    if not 1 <= size <= 8:
                        raise ValueError("Invalid cluster timestamp")
                    self.cluster_timestamp = int.from_bytes(self.pending[hn:n], "big")
                elif ident == 0xA3:  # SimpleBlock
                    prefix = self.pending[hn:min(n,hn+11)]
                    track, key = block_info(prefix)
                    self._video_block(track, key, stamp, prefix)
                elif ident == 0xA0: # BlockGroup; keyframe iff no ReferenceBlock
                    items = list(children(bytes(self.pending[hn:n])))
                    blocks = [val for i, val in items if i == 0xA1]
                    if blocks:
                        track, _ = block_info(blocks[0])
                        self._video_block(track, not any(i == 0xFB for i, _ in items), stamp, blocks[0])
            self._consume(n, self.init is None)
        if len(self.pending) > MAX_ELEMENT:
            raise ValueError("Incomplete WebM element exceeds size limit")
