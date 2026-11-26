import unittest
from app import Assistant

class Tests(unittest.TestCase):
    def setUp(self): self.bot = Assistant()
    def tearDown(self): self.bot.db.close()
    def test_model_isolation(self):
        for model, expected in [("P100", "滤网"), ("P200", "传感器")]:
            result = self.bot.run("E03", model)
            self.assertIn(expected, result["answer"])
            self.assertTrue(all(c["id"].startswith("pump-a" if model == "P100" else "pump-b") for c in result["citations"]))
    def test_unknown(self):
        self.assertEqual(self.bot.run("E03", "UNKNOWN")["citations"], [])
    def test_out_of_scope(self):
        self.assertEqual(self.bot.run("明天天气怎么样", "P100")["citations"], [])
    def test_confirmation(self):
        self.assertEqual(self.bot.run("E03", "P100", True)["ticket_status"], "awaiting_confirmation")
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
    def test_idempotency(self):
        self.assertEqual(self.bot.run("E03", "P100", True, True, "r1")["ticket_status"], "created")
        self.assertEqual(self.bot.run("E03", "P100", True, True, "r1")["ticket_status"], "existing")
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM tickets").fetchone()[0], 1)
    def test_id_collision(self):
        self.bot.run("E03", "P100", True, True, "r1")
        with self.assertRaises(ValueError): self.bot.run("E03", "P200", True, True, "r1")
