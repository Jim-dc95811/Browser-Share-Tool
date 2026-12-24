"""Local IPv4 join URL QR encoder, version 3-L, byte mode, mask 0.
No runtime library or network request. Short URLs only, 53 ASCII bytes max.
"""
import struct
import zlib

def multiply(x,y):
    r=0
    while y:
        if y&1: r^=x
        y>>=1
        x=(x<<1) ^ (0x11d if x&128 else 0)
    return r

def parity(data,n=15):
    poly=[1]
    root=1
    for _ in range(n):
        tmp=[0]*(len(poly)+1)
        for i,c in enumerate(poly):
            tmp[i]^=c
            tmp[i+1]^=multiply(c,root)
        poly=tmp
        root=multiply(root,2)
    work=list(data)+[0]*n
    for i in range(len(data)):
        k=work[i]
        for j,c in enumerate(poly):
            work[i+j]^=multiply(c,k)
    return work[-n:]

def matrix(value):
    data=value.encode("ascii")
    if len(data)>53: raise ValueError("QR URL too long")
    bits=[]
    def push(n,w): bits.extend((n>>i)&1 for i in range(w-1,-1,-1))
    push(4,4);push(len(data),8)
    for b in data:push(b,8)
    push(0,min(4,440-len(bits)))
    while len(bits)%8:bits.append(0)
    words=[sum(b<<(7-j) for j,b in enumerate(bits[i:i+8])) for i in range(0,len(bits),8)]
    while len(words)<55:words.append(0xec if (len(words)-(len(bits)//8))%2==0 else 0x11)
    bits=[]
    for b in words+parity(words):push(b,8)
    n=29;m=[[None]*n for _ in range(n)]
    def put(x,y,c):
        if 0<=x<n and 0<=y<n:m[y][x]=int(c)
    for cx,cy in ((3,3),(n-4,3),(3,n-4)):
        for dy in range(-4,5):
            for dx in range(-4,5):
                d=max(abs(dx),abs(dy));put(cx+dx,cy+dy,d not in (2,4))
    for i in range(8,n-8):put(i,6,i%2==0);put(6,i,i%2==0)
    for dy in range(-2,3):
        for dx in range(-2,3):put(22+dx,22+dy,max(abs(dx),abs(dy))!=1)
    # L (01), mask pattern 000: BCH encoded format information 0x77c4.
    f=0x77c4
    def bit(i):return (f>>i)&1
    for i in range(6):put(8,i,bit(i))
    put(8,7,bit(6));put(8,8,bit(7));put(7,8,bit(8))
    for i in range(9,15):put(14-i,8,bit(i))
    for i in range(8):put(n-1-i,8,bit(i))
    for i in range(8,15):put(8,n-15+i,bit(i))
    put(8,n-8,1)
    k=0;right=n-1
    while right>=1:
        if right==6:right-=1
        up=((right+1)&2)==0
        for i in range(n):
            y=n-1-i if up else i
            for x in (right,right-1):
                if m[y][x] is None:
                    b=bits[k] if k<len(bits) else 0
                    put(x,y,b^int((x+y)%2==0));k+=1
        right-=2
    assert k==567
    return m

def qr_png(url,scale=7):
    m=matrix(url); n=len(m)+8;w=n*scale
    white=bytes([255])*w
    rows=[b"\0"+white]*(4*scale)
    for row in m:
        line=bytes([255])*(4*scale)+b"".join(bytes([0 if b else 255])*scale for b in row)+bytes([255])*(4*scale)
        rows.extend([b"\0"+line]*scale)
    rows.extend([b"\0"+white]*(4*scale))
    def chunk(t,b):return struct.pack(">I",len(b))+t+b+struct.pack(">I",zlib.crc32(t+b)&0xffffffff)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,w,8,0,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b"")
