from unittest import TestCase
from ios.boss_first_column import FootContact, FirstColumnGate, first_column_bounds
from ios.geometry import LayoutProvider, Size


class TestFirstColumnGate(TestCase):
    def setUp(self):
        snap=LayoutProvider().resolve(Size(1558,720),"battle")
        self.grid=snap.grid_frame
        self.gate=FirstColumnGate(self.grid)
        p=self.grid.cell_center(1,3)
        self.foot=FootContact(p.x,p.y,.98)

    def obs(self,t,*hits,attempt=1,**kw):
        base=dict(level=65,attempt=attempt,frame_time=t,now=t+.05,ranked=True,boss=True,
                  battle=True,layout_verified=True,matches=hits)
        return self.gate.observe(**(base|kw))

    def test_lane_bounds_and_single_fire(self):
        left,right,_,_=first_column_bounds(self.grid)[2]
        self.assertLess(left,self.foot.x)
        self.assertGreater(right,self.foot.x)
        self.assertIsNone(self.obs(1,self.foot))
        self.assertEqual(self.obs(2,self.foot),3)
        self.assertIsNone(self.obs(3,self.foot))

    def test_other_column_non_enemy_false_and_stale_are_ignored(self):
        other=self.grid.cell_center(2,3)
        for i,d in enumerate((FootContact(other.x,other.y,.99),FootContact(self.foot.x,self.foot.y,.99,"frog")),1):
            self.assertIsNone(self.obs(4*i,d))
            self.assertIsNone(self.obs(4*i+1,d))
        self.assertIsNone(self.obs(12,self.foot,now=14))
        self.assertIsNone(self.obs(13,self.foot))
        self.assertIsNone(self.obs(13,self.foot))
        self.assertIsNone(self.obs(14,self.foot,battle=False))
        self.assertIsNone(self.obs(15,self.foot))
        self.assertEqual(self.obs(16,self.foot),3)

    def test_per_level_cap_and_normal_stage(self):
        self.assertIsNone(self.obs(1,self.foot,boss=False))
        self.assertIsNone(self.obs(2,self.foot,boss=False))
        for attempt in (1,2):
            self.assertIsNone(self.obs(4*attempt,self.foot,attempt=attempt))
            self.assertEqual(self.obs(4*attempt+1,self.foot,attempt=attempt),3)
        self.assertIsNone(self.obs(12,self.foot,attempt=3))
        self.assertIsNone(self.obs(13,self.foot,attempt=3))
