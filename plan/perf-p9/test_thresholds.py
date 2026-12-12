"""Tests for boundary/censoring mistakes that could overstate P9 conclusions."""
import unittest
from conclude import load_config,tail,compare,overlap
class Thresholds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.cfg=load_config()
    def test_tail_boundaries_are_strict(self):
        for value,expected in [(None,'unknown'),(2,'below_trigger'),(2.0001,'obvious'),(10,'obvious'),(10.0001,'priority')]:
            self.assertEqual(tail(value,self.cfg),expected)
    def test_censoring_does_not_create_complete_median(self):
        for a,b in [([],[]),([.8,.9,1],[]),([10,11],[15,16,17])]:
            self.assertEqual(compare(a,b,'C_vs_B',self.cfg)['decision'],'not_evaluable')
    def test_C_requires_both_absolute_and_relative(self):
        self.assertEqual(compare([100]*3,[120]*3,'C_vs_B',self.cfg)['decision'],'candidate')
        self.assertEqual(compare([100]*3,[101]*3,'C_vs_B',self.cfg)['decision'],'not_met')
        self.assertEqual(compare([1]*3,[1.5]*3,'C_vs_B',self.cfg)['decision'],'not_met')
    def test_D_requires_correctness_and_both_thresholds(self):
        self.assertEqual(compare([100]*3,[70]*3,'D_vs_C',self.cfg,True)['decision'],'candidate')
        self.assertEqual(compare([100]*3,[70]*3,'D_vs_C',self.cfg,False)['decision'],'not_met')
        self.assertEqual(compare([100]*3,[71]*3,'D_vs_C',self.cfg,True)['decision'],'not_met')
        self.assertEqual(compare([2]*3,[1.4]*3,'D_vs_C',self.cfg,True)['decision'],'not_met')
    def test_overlap_flags_need_for_more_repeats(self):
        result=compare([100,150,200],[150,210,260],'C_vs_B',self.cfg)
        self.assertEqual(result['decision'],'candidate')
        self.assertTrue(result['heavy_overlap'])
        self.assertEqual(result['followup'],'待更多复测')
        self.assertFalse(overlap([1,2,3],[4,5,6]))
        self.assertTrue(overlap([2]*3,[2]*3))
if __name__=='__main__':unittest.main()
