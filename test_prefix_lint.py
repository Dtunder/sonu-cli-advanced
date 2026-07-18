import unittest
from prefix_lint import check_prompt_alignment

class TestPrefixLint(unittest.TestCase):
    def test_correctly_aligned_prompt(self):
        prompt = '''Du bist Sonu, ein autonomer Coding- und Recherche-Agent.

=== ERMITTELTER SYSTEMKONTEXT (4-EBENEN-GEDÄCHTNIS) ===
Memory...
'''
        self.assertTrue(check_prompt_alignment(prompt))

    def test_misaligned_prompt(self):
        prompt = '''User: Hallo!
Du bist Sonu, ein autonomer Coding- und Recherche-Agent.
'''
        self.assertFalse(check_prompt_alignment(prompt))

    def test_no_marker(self):
        prompt = '''Just some random text.'''
        self.assertTrue(check_prompt_alignment(prompt))

if __name__ == '__main__':
    unittest.main()
