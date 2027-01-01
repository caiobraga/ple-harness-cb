import unittest
from ptools.engineering import route, calendar, interpolate, choose

class Checks(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(calendar([(1,3,{'a':1}),(2,4,{'a':1})],{'a':1}),({'a':2},[(2,'a',2,1)]))
    def test_radius(self):
        self.assertEqual(interpolate([(2,10),(4,6)],3),8)
        with self.assertRaises(ValueError):
            interpolate([(2,10),(4,6)],5)
    def test_layout(self):
        self.assertEqual(choose([1,3,2],lambda n:{'space':n-2},float)[1],2)
        with self.assertRaises(ValueError):
            choose([1],lambda n:{'space':-1},float)
    def test_route(self):
        p=route((4,2),(0,2),(0,0,4,4),[(2,2,2,2)],1)
        self.assertEqual(len(p),9)
        self.assertTrue(all(max(abs(x-2),abs(y-2))>1 for x,y in p))
        with self.assertRaises(ValueError):
            route((0,0),(1,0),(0,0,1,0),[(.4,0,.6,0)])


class TransferChecks(unittest.TestCase):
    def test_phases(self):
        from ptools.engineering import phase_margins
        links=[(1,'road','a','b',6),(2,'road','b','c',7)]
        checks=phase_margins(dict(a=1,b=1,c=1),links,{1:4,2:6},{'road':.5},
                            [(1,'road','a','c'),(2,'road','a','c')])
        self.assertEqual(checks,{'budget/1':1,'budget/2':-.5,'connected/0/1/road':-1,'connected/1/2/road':0})
        with self.assertRaises(ValueError):
            phase_margins(dict(a=1,b=2),links[:1],{1:4,2:6},{'road':.5},[])
    def test_barrier(self):
        from ptools.engineering import sight_clearance
        self.assertEqual(sight_clearance(2,10,[(.25,.5,5)]),-1)
        self.assertEqual(sight_clearance(10,2,[(.25,.5,5)]),1)
    def test_post(self):
        from ptools.engineering import shoring_options, shore_blocks
        rows=shoring_options(81,8,10,[2,3,4],[('A',7,900,1),('B',8,90,2)])
        self.assertEqual((rows[0]['post'],rows[0]['count'],rows[0]['reserve']),('B',9,0))
        blocks=shore_blocks(0,2,5,40,.5)+[(2,4,{'area':25})]
        self.assertEqual(calendar(blocks,{'area':45}),({'area':45},[]))
        with self.assertRaises(ValueError):
            shore_blocks(0,2,5,40,0)
    def test_duct(self):
        from ptools.engineering import conduit_margins
        checks=conduit_margins([(50,4),(10,3),(50,2)],1,3,40,(2.8,3.2))
        self.assertGreater(checks['fill_pp/0'],0)
        self.assertLess(checks['jam/1'],0)
        self.assertLess(checks['fill_pp/2'],0)
    def test_tiers(self):
        from ptools.engineering import progressive_charge
        self.assertEqual(progressive_charge(150,[(100,.1),(200,.04)]),12)
        with self.assertRaises(ValueError):
            progressive_charge(201,[(100,.1),(200,.04)])
