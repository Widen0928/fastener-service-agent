import unittest
from routing import route,guide
from service import TOOLS
class RoutingTests(unittest.TestCase):
    def test_intents(self):
        self.assertEqual(route('帮我申请报修')['category'],'ticket')
        self.assertEqual(route('滑块行程什么意思')['category'],'term')
        self.assertEqual(route('冷镦头部开裂怎么办')['category'],'fault')
    def test_guide_cannot_cross_device(self):
        self.assertIn('error',guide('PRESS','cold-heading-1'))
        self.assertIn('questions',guide('COLD-HEADING','cold-heading-1'))
        self.assertIn('get_ticket_status',[t['function']['name'] for t in TOOLS])
