import unittest
from event_plan import State,transition,appearance,led,compile_plan
class EventPlanTests(unittest.TestCase):
 def test_lifecycle(self):
  s=State();self.assertEqual(appearance(s),'normal')
  for kind,value,want in [('capacity',.5,'limited'),('fault',True,'fault'),('connected',False,'off'),('repairing',True,'off'),('repair_complete',True,'off'),('connected',True,'limited'),('capacity',1,'normal')]:
   s=transition(s,kind,value);self.assertEqual(appearance(s),want)
 def test_no_false_fault(self):
  self.assertEqual(appearance(transition(State(),'demand',0)),'normal')
  self.assertEqual(led(State(),0,1000)[2],0)
  self.assertEqual(led(State(fault=True),300,1000,hue=64)[1],64)
 def test_latched_fault(self):
  s=transition(State(),'fault');s=transition(s,'capacity',1)
  self.assertEqual(appearance(s),'fault')
  with self.assertRaises(ValueError):transition(s,'connected',True)
 def test_direction_speed(self):
  self.assertNotEqual(led(State(),500,1000)[0],led(State(),-500,1000)[0])
  self.assertLess(led(State(),900,1000)[4],led(State(),100,1000)[4])
  self.assertEqual(led(State(),.1,1000,previous_direction=1)[0],1)
 def test_cross_day(self):
  def e(m,k,v,o=0):return dict(minute=m,order=o,target='F106',kind=k,value=v,reason='测试',mode='display')
  p=dict(schema='event_plan_v1',days=5,events=[e(1439,'fault',True),e(1441,'capacity',.5),e(1441,'connected',False,1)])
  r=compile_plan(p);self.assertEqual([x['appearance'] for x in r['trace']],['fault','fault','off'])
  p['events'][0]['mode']='physical'
  with self.assertRaises(ValueError):compile_plan(p)
 def test_conflicts_and_invalid(self):
  for value in [float('nan'),True,-.1,1.1]:
   with self.assertRaises(ValueError):transition(State(),'capacity',value)
  e=dict(minute=0,order=0,target='F101',kind='fault',value=True,reason='test',mode='display')
  with self.assertRaises(ValueError):compile_plan(dict(schema='event_plan_v1',days=1,events=[e,e]))
