import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import validate_isbn, validate_member_id, calculate_loan_duration, BorrowLimitExceededError

class LibraryValidationTests(unittest.TestCase):
    def test_valid_isbn(self):
        self.assertTrue(validate_isbn("9781234567890"))
    def test_invalid_isbn(self):
        self.assertFalse(validate_isbn("1234567890123"))
    def test_valid_member_id(self):
        self.assertTrue(validate_member_id("LIB-2026-001"))
    def test_invalid_member_id(self):
        self.assertFalse(validate_member_id("LIB26001"))
    def test_loan_duration(self):
        self.assertEqual(calculate_loan_duration("2026-01-01","2026-01-10"),9)
    def test_return_before_issue_raises_value_error(self):
        with self.assertRaises(ValueError):
            calculate_loan_duration("2026-01-10","2026-01-01")
    def test_custom_exception_can_be_raised(self):
        with self.assertRaises(BorrowLimitExceededError):
            raise BorrowLimitExceededError("limit reached")

if __name__ == "__main__":
    unittest.main()
