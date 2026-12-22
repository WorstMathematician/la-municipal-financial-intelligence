import csv
import tempfile
import unittest
from pathlib import Path
from acquire import FIELDS,validate,sha256,amount
from decimal import Decimal

class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'export.csv'
        self.rows=[['A',2023,'2023-01-01','X','CA','G','C','5001.00'],['A',2023,'2023-01-01','X','CA','G','C','5001.00'],['B',2024,'2024-01-01','Y','CA','G','C','(20.00)'],['C',2025,'2025-01-01','Z','CA','G','C','0']]
        self.expected={'rows':4,'above_5000':2,'rounded_total_millions':'0.0'}
    def write(self,rows):
        with self.path.open('w',newline='') as f:
            w=csv.writer(f);w.writerow(FIELDS);w.writerows(rows)
    def test_duplicate_preservation_and_credits(self):
        self.write(self.rows); before=sha256(self.path)
        r=validate(self.path,self.expected)
        self.assertTrue(r['passed']);self.assertEqual(r['rows'],4)
        self.assertEqual(Decimal(r['net_usd']),Decimal('9982'))
        self.assertEqual(sha256(self.path),before)
    def test_truncation_rejected(self):
        self.write(self.rows[:-1]);self.assertFalse(validate(self.path,self.expected)['passed'])
    def test_bad_amount_rejected(self):
        self.rows[0][-1]='unknown';self.write(self.rows)
        self.assertFalse(validate(self.path,self.expected)['checks']['all_amounts_parse'])
    def test_missing_key_rejected(self):
        self.rows[0][0]='';self.write(self.rows)
        self.assertFalse(validate(self.path,self.expected)['checks']['required_fields'])
    def test_checksum_changes(self):
        self.write(self.rows);h=sha256(self.path);self.write(self.rows[:-1]);self.assertNotEqual(h,sha256(self.path))
    def test_amount_precision(self):
        self.assertEqual(amount('$1,000.25'),Decimal('1000.25'))
        with self.assertRaises(ValueError):amount('1.001')
    def test_workbook(self):
        from openpyxl import Workbook
        p=self.path.with_suffix('.xlsx');w=Workbook();w.active.append(FIELDS)
        for row in self.rows:w.active.append(row)
        w.save(p);self.assertTrue(validate(p,self.expected)['passed'])
