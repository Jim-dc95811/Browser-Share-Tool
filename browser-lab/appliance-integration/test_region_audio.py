import array
import math
import unittest
from region_audio import Timeline, mixed, RATE, BLOCK, selected_inputs
from region_source import parse_source_spec,serialize_source_spec
from engine import source_request

def pack(value,n=BLOCK):
    return array.array("f",[value]*(n*2)).tobytes()
def unpack(data):
    a=array.array("f");a.frombytes(data);return a

class AudioTests(unittest.TestCase):
    def test_opt_in(self):
        r=(100,100,400,300,1024,768)
        self.assertEqual(parse_source_spec(r),(r,"silent"))
        self.assertEqual(selected_inputs("silent"),())
        for m, expected in (("system",("system",)),("mic",("mic",)),("both",("system","mic"))):
            spec=(*r,m)
            self.assertEqual(parse_source_spec(serialize_source_spec(spec)),(r,m))
            self.assertEqual(source_request("region",spec),("region",serialize_source_spec(spec)))
            self.assertEqual(selected_inputs(m),expected)
        with self.assertRaises(RuntimeError):parse_source_spec((*r,"auto"))
    def test_gap_overlap(self):
        tl=Timeline()
        epoch=1_000_000
        tl.push(epoch-10_000,BLOCK,pack(.25),epoch)
        first=unpack(tl.read(0,BLOCK))
        self.assertTrue(all(x==.25 for x in first[:BLOCK]))
        self.assertTrue(all(x==0 for x in first[BLOCK:]))
        tl.push(epoch+30_000,BLOCK,pack(.5),epoch)
        second=unpack(tl.read(BLOCK,BLOCK))
        self.assertTrue(all(x==0 for x in second[:BLOCK]))
        self.assertTrue(all(x==.5 for x in second[BLOCK:]))
        third=unpack(tl.read(BLOCK*2,BLOCK))
        self.assertTrue(all(x==.5 for x in third[:BLOCK]))
        self.assertTrue(all(x==0 for x in third[BLOCK:]))
    def test_mix(self):
        self.assertTrue(all(x==.5 for x in unpack(mixed([pack(.5)]))))
        self.assertTrue(all(x==.375 for x in unpack(mixed([pack(.25),pack(.5)]))))
        self.assertTrue(all(x==1 for x in unpack(mixed([pack(8)]))))
        self.assertTrue(all(x==0 for x in unpack(mixed([pack(float("nan"))]))))
    def test_timestamp_jitter(self):
        tl=Timeline();epoch=1_000_000
        tl.push(epoch,BLOCK,pack(.25),epoch)
        tl.push(epoch+20_500,BLOCK,pack(.5),epoch)
        self.assertTrue(all(x==.25 for x in unpack(tl.read(0,BLOCK))))
        self.assertTrue(all(x==.5 for x in unpack(tl.read(BLOCK,BLOCK))))
    def test_overlap_and_bound(self):
        tl=Timeline();epoch=1_000_000
        tl.push(epoch,BLOCK,pack(.25),epoch)
        tl.push(epoch+15_000,BLOCK,pack(.5),epoch)
        self.assertTrue(all(x==.25 for x in unpack(tl.read(0,BLOCK))))
        a=unpack(tl.read(BLOCK,BLOCK))
        self.assertTrue(all(x==.5 for x in a[:1324]))
        self.assertTrue(all(x==0 for x in a[1324:]))

if __name__=="__main__":unittest.main(verbosity=2)
