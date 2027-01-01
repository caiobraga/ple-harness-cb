import unittest
from ptools import review as r

class V13(unittest.TestCase):
    def test_platform(self):
        n,m=r.platform(60,9,5,18,600,1200,40,4)
        self.assertEqual((n,m['coverage']),(6,-1))
        self.assertLess(r.platform(24,8,0,16,1000,100,10,3)[1]['capacity'],0)
    def test_ties(self):
        self.assertEqual(r.tie_levels(12,4,3,3,9),[])
        self.assertEqual(r.tie_levels(31,4,3,3,9),[12,21])
        with self.assertRaises(ValueError):r.tie_levels(22,5,3,4,2)
    def test_spans(self):
        self.assertEqual(r.pulls(90,[30,45,60],40,lambda x:abs(x-45)-10),[30,60])
        self.assertIsNone(r.pulls(90,[45],40,lambda x:1))
        self.assertEqual(r.pulls(30,[],40,lambda x:1),[])
    def test_price(self):
        self.assertEqual(r.bore_price(10,10,2,2,.2,5,0),105)
        self.assertEqual(r.bore_price(10,10,3,2,.2,5,0),125)
    def test_scope(self):
        self.assertEqual(r.coverage([('a','s')],[{}])['missing'],[('a','s')])
    def test_links(self):
        self.assertEqual(r.sensitivity(lambda d:dict(net=d['x'],fixed=1),{'x':3},{'x':(2,['net','fixed'])}),[('x','fixed')])
    def test_phase(self):
        from unittest.mock import Mock
        line=Mock(is_empty=False,is_valid=True)
        line.intersects.return_value=True
        self.assertEqual(r.phase_conflicts([('x',2,line)],[('a',1,line),('b',2,line)]),[('x','a')])
