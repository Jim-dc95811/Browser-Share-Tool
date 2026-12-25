"""Pure geometry/filter/letterboxing regression; no desktop required."""
import unittest
from PIL import Image
from region_source import normalize_region, fitted_frame
from region_ui import selection_from_points
from engine import source_request, SUPPORTED

class RegionTests(unittest.TestCase):
    def test_reverse_drag(self):
        expected=(100,100,400,300,1024,768)
        self.assertEqual(selection_from_points((500,400),(100,100),(1024,768)),expected)
        self.assertEqual(source_request("region",expected),("region","100,100,400,300,1024,768"))

    def test_reject_outside_and_no_control_space(self):
        for region in ((0,0,1024,768,1024,768),(-1,100,400,300,1024,768),
                       (5,40,1000,700,1024,768),(100,100,0,30,1024,768),
                       (100,100,1000,300,1024,768),(100,100,400,300,100,50),
                       "invalid"):
            with self.subTest(region=region):
                with self.assertRaises(RuntimeError):normalize_region(region)

    def test_aspect_ratio_and_no_pixels_outside(self):
        img=Image.new("RGB",(400,300),(0,255,0))
        f=fitted_frame(img)
        self.assertEqual(f.size,(1280,720))
        self.assertEqual(f.getpixel((0,360)),(0,0,0))
        self.assertEqual(f.getpixel((159,360)),(0,0,0))
        self.assertEqual(f.getpixel((160,360)),(0,255,0))
        self.assertEqual(f.getpixel((1119,360)),(0,255,0))
        self.assertEqual(f.getpixel((1120,360)),(0,0,0))

    def test_validated_filters(self):
        self.assertEqual(len(SUPPORTED),14)
        for ext in (".mp4",".ogv",".pdf",".txt"):self.assertNotIn(ext,SUPPORTED)

if __name__=="__main__":unittest.main(verbosity=2)
