"""Bounded WebM MSE block-order adapter for the appliance's own FFmpeg live output.

FFmpeg may interleave two tracks with a small timestamp inversion inside a
Cluster. Chromium MSE rejects decreasing block timecodes within a Cluster.
Preserve all block bytes, timestamps, cluster sizes, and per-track order; sort
only the complete blocks inside a finite Cluster. Never transcode content.
"""
EBML=0x1A45DFA3
SEGMENT=0x18538067
CLUSTER=0x1F43B675
TIMECODE=0xE7
SIMPLE=0xA3
GROUP=0xA0
BLOCK=0xA1
CRC32=0xBF
MAX_ELEMENT=32*1024*1024


def vint(data,pos,identifier=False):
    if pos>=len(data):return None
    first=data[pos]
    if not first:raise ValueError("Invalid EBML integer")
    length=9-first.bit_length()
    if identifier and length>4:raise ValueError("Invalid EBML element ID")
    if pos+length>len(data):return None
    value=int.from_bytes(data[pos:pos+length],"big")
    if not identifier:
        value &= (1<<(7*length))-1
        if value==(1<<(7*length))-1:value=None
    return value,length


def header(data,pos=0):
    ident=vint(data,pos,True)
    if ident is None:return None
    size=vint(data,pos+ident[1])
    if size is None:return None
    return ident[0],size[0],ident[1]+size[1]


def elements(data,start,end):
    pos=start
    while pos<end:
        h=header(data,pos)
        if not h or h[1] is None:raise ValueError("Incomplete or unbounded cluster child")
        ident,size,n=h
        stop=pos+n+size
        if stop>end:raise ValueError("Cluster child exceeds declared size")
        yield ident,pos,pos+n,stop
        pos=stop


def block_stamp(data,start,end):
    track=vint(data,start)
    if not track or not track[0] or start+track[1]+3>end:
        raise ValueError("Malformed WebM block")
    p=start+track[1]
    return track[0],int.from_bytes(data[p:p+2],"big",signed=True)


class WebMOrder:
    def __init__(self):
        self.pending=bytearray()
        self.state="ebml"
        self.clusters=self.reordered_clusters=self.reversals=self.max_reversal_ticks=0
        self.previous_track={}
        self.input_bytes=self.output_bytes=0
        self.peak_pending_bytes=0

    def _cluster(self,raw,head):
        children=list(elements(raw,head,len(raw)))
        clocks=[int.from_bytes(raw[a:b],"big") for i,_,a,b in children if i==TIMECODE]
        if len(clocks)!=1:raise ValueError("Expected one cluster timestamp")
        clock=clocks[0]
        records=[];slots=[];prev=None
        for slot,(ident,start,body,end) in enumerate(children):
            if ident==SIMPLE:
                track,stamp=block_stamp(raw,body,end)
            elif ident==GROUP:
                blocks=[(a,b) for i,_,a,b in elements(raw,body,end) if i==BLOCK]
                if len(blocks)!=1:raise ValueError("Expected one Block per BlockGroup")
                track,stamp=block_stamp(raw,*blocks[0])
            else:continue
            absolute=clock+stamp
            if track in self.previous_track and absolute<self.previous_track[track]:
                raise ValueError("Unexpected per-track timecode regression")
            self.previous_track[track]=absolute
            if prev is not None and stamp<prev:
                self.reversals+=1
                self.max_reversal_ticks=max(self.max_reversal_ticks,prev-stamp)
            prev=stamp
            slots.append(slot)
            records.append((stamp,raw[start:end]))
        self.clusters+=1
        if all(a[0]<=b[0] for a,b in zip(records,records[1:])):return raw
        if any(i==CRC32 for i,_,_,_ in children):
            raise ValueError("Cannot reorder a CRC-protected cluster without recalculating CRC")
        self.reordered_clusters+=1
        order=sorted(records,key=lambda r:r[0])   # stable when timecodes tie
        replacement={slot:block for slot,(_,block) in zip(slots,order)}
        result=raw[:head]+b"".join(replacement.get(slot,raw[start:end])
            for slot,(_,start,_,end) in enumerate(children))
        if len(result)!=len(raw):raise ValueError("Cluster adapter changed byte length")
        return result

    def feed(self,data):
        self.input_bytes+=len(data)
        self.pending.extend(data)
        self.peak_pending_bytes=max(self.peak_pending_bytes,len(self.pending))
        output=[]
        while self.pending:
            h=header(self.pending)
            if h is None:break
            ident,size,head=h
            if self.state=="segment":
                if ident!=SEGMENT:raise ValueError("Missing WebM Segment")
                # The appliance emits an unknown-size live Segment.
                if size is not None:raise ValueError("Expected unknown-size live Segment")
                total=head
            else:
                if size is None:raise ValueError("Unexpected unknown-size element")
                if size>MAX_ELEMENT:raise ValueError("Oversized WebM element")
                total=head+size
            if len(self.pending)<total:break
            raw=bytes(self.pending[:total]);del self.pending[:total]
            if self.state=="ebml":
                if ident!=EBML:raise ValueError("Missing EBML header")
                self.state="segment"
            elif self.state=="segment":self.state="top"
            elif ident in (EBML,SEGMENT):raise ValueError("Unexpected new WebM stream")
            elif ident==CLUSTER:raw=self._cluster(raw,head)
            output.append(raw);self.output_bytes+=len(raw)
        if len(self.pending)>MAX_ELEMENT+12:raise ValueError("WebM adapter input buffer overflow")
        return output

    def finish(self):
        if self.pending or self.state!="top" or self.input_bytes!=self.output_bytes:
            raise ValueError("Truncated WebM or incomplete byte preservation")

    def report(self):
        return {"clusters":self.clusters,"reordered_clusters":self.reordered_clusters,
                "cross_track_reversals":self.reversals,"max_reversal_ticks":self.max_reversal_ticks,
                "peak_pending_bytes":self.peak_pending_bytes,
                "input_bytes":self.input_bytes,"output_bytes":self.output_bytes}

