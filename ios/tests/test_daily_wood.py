"""iOS Wood tap authorization unit checks, zero device I/O."""
import unittest
from types import SimpleNamespace as S
import numpy as np

from ios.daily_wood import IOSDailyWoodIcon

def item(box, score=.96, text=None):
    return S(box=box, score=score, text=text)

class WoodIconTests(unittest.TestCase):
    def setUp(self):
        self.image = np.random.default_rng(12).integers(20, 230, (720,1558,3), dtype=np.uint8)
        self.roi = S(x=660,y=345,w=650,h=265)
        self.argv = S(image=self.image,roi=self.roi)
        self.plugin = IOSDailyWoodIcon()
        self.neighbors = [item((888,555,60,35),text="公告"), item((1018,548,72,47),text="好友")]

    def run_case(self, icons, labels, neighbors):
        pending = iter((icons,labels,neighbors))
        context = S(run_recognition_direct=lambda *_: S(filtered_results=next(pending)))
        return self.plugin.analyze(context,self.argv)

    def test_dynamic_icon_and_label(self):
        for xy in ((1156,398),(1156,510),(790,399)):
            with self.subTest(position=xy):
                x,y=xy
                box=(x,y,69,49)
                r=self.run_case([item(box)],[item((x-23,y+25,119,36),text="旅行原木")],self.neighbors)
                self.assertIsNotNone(r)
                self.assertEqual(r.box,box)

    def test_duplicate_neighbor_and_unpaired_label_never_get_a_box(self):
        good=item((1156,398,69,49))
        label=item((1133,423,118,37),text="旅行原木")
        self.assertIsNone(self.run_case([good,item((1156,510,69,49))],[label],self.neighbors))
        self.assertIsNone(self.run_case([good],[label],self.neighbors[:1]))
        self.assertIsNone(self.run_case([good],[item((674,555,120,38),text="旅行原木")],self.neighbors))
        self.assertIsNone(self.run_case([item(good.box,.75)],[label],self.neighbors))
        self.assertIsNone(self.run_case([good],[item(label.box,text="植物探险")],self.neighbors))

if __name__=="__main__":
    unittest.main()
