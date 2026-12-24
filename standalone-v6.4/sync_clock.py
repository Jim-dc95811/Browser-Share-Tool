"""Shared media clock. All times in seconds; server clock is monotonic.
Only media timestamps are interpreted; payloads are never decoded or modified.
"""
class GroupClock:
    def __init__(self):
        self.position = None
        self.start_at = None
        self.last = None
        self.holding = False
        self.revision = 0

    def reset(self, now, position=None, lead=0):
        self.revision += 1
        self.position = position
        self.start_at = now + lead if position is not None else None
        self.last = self.start_at
        self.holding = False

    def sample(self, now, first, latest, delay, finished=False):
        if first is None or latest is None:
            return {"revision":self.revision,"position":None,"running":False,
                    "startAt":None,"serverTime":now,"limit":None}
        if self.position is None:
            initial=max(first,latest-delay)
            self.reset(now, initial, max(.5,delay-(latest-initial)))
        limit = max(first, latest - (0 if finished else .35))
        # When history has aged out, recover on the current retained timeline.
        if self.position < first - .05:
            self.reset(now, max(first,latest-delay), 2.5)
        if self.holding and ((finished and self.position < limit-.0001) or (not finished and latest-self.position >= delay)):
            self.start_at = now + 1.0
            self.last = self.start_at
            self.holding = False
        running = False
        if now >= self.start_at and not self.holding:
            step = max(0,now-self.last)
            self.position = max(self.position, min(limit, self.position+step))
            self.last = now
            if self.position >= limit - .0001:
                self.holding = True
            else:
                running = True
        # A scheduled start may be extrapolated, but never beyond retained data.
        return {"revision":self.revision,"position":round(self.position,6),
                "running":running,"startAt":None if self.holding else self.start_at,
                "serverTime":now,"limit":max(self.position,limit)}
