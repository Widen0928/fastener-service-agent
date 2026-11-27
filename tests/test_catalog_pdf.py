import tempfile
import unittest
from pathlib import Path
from service import Store
from laifu import PAGES, SOURCE, SERIES

class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Store(Path(self.tmp.name)/'db')
    def tearDown(self):self.tmp.cleanup()
    def test_all_pages_imported(self):
        rows=[r for r in self.s.chunks('LAIFU-CATALOG') if r['source']==SOURCE]
        self.assertEqual({r['page'] for r in rows},set(range(1,30)))
        self.assertEqual(len(PAGES),29)
        self.assertTrue(all(p['text'] for p in PAGES))
        self.assertEqual(len(SERIES),14)
    def test_catalogue_search_has_provenance(self):
        hits=self.s.retrieve('LFU-80','LAIFU-CATALOG',top_k=8)
        self.assertTrue(hits)
        self.assertTrue(all(h['knowledge_kind'] in ['user_catalog_ocr','user_catalog_verified_index'] for h in hits))
        self.assertTrue(any(h['page']==9 for h in hits))
        self.assertTrue(all(h['source_url'].startswith('/api/laifu/original#page=') for h in hits))
    def test_import_is_idempotent(self):
        before=len(self.s.chunks('LAIFU-CATALOG'))
        Store(self.s.path)
        self.assertEqual(len(self.s.chunks('LAIFU-CATALOG')),before)
