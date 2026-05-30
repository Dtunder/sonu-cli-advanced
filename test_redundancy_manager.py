import os
import unittest
from redundancy_manager import RedundancyManager, PrimaryStringPath, SecondaryASTPath, TertiaryLinePatchPath

class TestRedundancyManager(unittest.TestCase):
    def setUp(self):
        self.test_file = "test_target_module.py"
        self.manager = RedundancyManager()

    def tearDown(self):
        if os.path.exists(self.test_file):
            os.remove(self.test_file)

    def test_01_primary_string_path_success(self):
        """Überprüft, ob der String-Pfad bei eindeutigem Vorkommen erfolgreich ersetzt."""
        content = (
            "def calculate_total(a, b):\n"
            "    # This calculation is very important\n"
            "    return a + b\n"
        )
        with open(self.test_file, 'w', encoding='utf-8') as f:
            f.write(content)
            
        old_str = "return a + b"
        new_str = "return int(a + b)"
        
        path = PrimaryStringPath()
        success, msg = path.execute(self.test_file, old_str, new_str)
        self.assertTrue(success)
        
        with open(self.test_file, 'r', encoding='utf-8') as f:
            new_content = f.read()
        self.assertIn("return int(a + b)", new_content)

    def test_02_primary_string_path_ambiguity_failure(self):
        """Überprüft, ob der String-Pfad bei Mehrdeutigkeit (Doppelung) abbricht."""
        content = (
            "def calculate_total(a, b):\n"
            "    return a + b\n"
            "\n"
            "def calculate_subtotal(a, b):\n"
            "    return a + b\n"
        )
        with open(self.test_file, 'w', encoding='utf-8') as f:
            f.write(content)
            
        old_str = "return a + b"
        new_str = "return int(a + b)"
        
        path = PrimaryStringPath()
        success, msg = path.execute(self.test_file, old_str, new_str)
        self.assertFalse(success)
        self.assertIn("ambiguity conflict", msg)

    def test_03_secondary_ast_path_success(self):
        """Überprüft, ob der AST-Pfad bei Mehrdeutigkeit die korrekte Funktion semantisch austauscht."""
        content = (
            "def calculate_total(a, b):\n"
            "    return a + b\n"
            "\n"
            "def calculate_subtotal(a, b):\n"
            "    return a + b\n"
        )
        with open(self.test_file, 'w', encoding='utf-8') as f:
            f.write(content)
            
        # Target: Wir wollen nur "calculate_subtotal" ersetzen
        old_str = (
            "def calculate_subtotal(a, b):\n"
            "    return a + b"
        )
        new_str = (
            "def calculate_subtotal(a, b):\n"
            "    return float(a + b)"
        )
        
        path = SecondaryASTPath()
        success, msg = path.execute(self.test_file, old_str, new_str)
        self.assertTrue(success)
        
        with open(self.test_file, 'r', encoding='utf-8') as f:
            new_content = f.read()
            
        # calculate_total muss unverändert sein, calculate_subtotal geändert!
        self.assertIn("def calculate_total(a, b):\n    return a + b", new_content)
        self.assertIn("def calculate_subtotal(a, b):\n    return float(a + b)", new_content)

    def test_04_tertiary_line_patch_success(self):
        """Überprüft, ob der Line-Patch bei eindeutigem Zeilenblock funktioniert."""
        content = (
            "def process_data():\n"
            "    # Phase 1\n"
            "    x = 10\n"
            "    # Phase 2\n"
            "    y = 20\n"
        )
        with open(self.test_file, 'w', encoding='utf-8') as f:
            f.write(content)
            
        old_str = (
            "    # Phase 2\n"
            "    y = 20"
        )
        new_str = (
            "    # Phase 2 Completed\n"
            "    y = 30"
        )
        
        path = TertiaryLinePatchPath()
        success, msg = path.execute(self.test_file, old_str, new_str)
        self.assertTrue(success)
        
        with open(self.test_file, 'r', encoding='utf-8') as f:
            new_content = f.read()
        self.assertIn("y = 30", new_content)

    def test_05_manager_closed_loop_execution(self):
        """Überprüft, ob der RedundancyManager die Pfade kaskadenartig abarbeitet."""
        # Durch den Docstring existiert der genaue Funktionsstring zweimal als Text (String-Pfad scheitert).
        # Im AST existiert der Knoten für calculate_subtotal jedoch nur einmal (AST-Pfad greift!).
        content = (
            "def calculate_total(a, b):\n"
            "    return a + b\n"
            "\n"
            "def calculate_subtotal(a, b):\n"
            "    return a + b\n"
            "\n"
            "doc = \"\"\"\n"
            "def calculate_subtotal(a, b):\n"
            "    return a + b\n"
            "\"\"\"\n"
        )
        with open(self.test_file, 'w', encoding='utf-8') as f:
            f.write(content)
            
        old_str = (
            "def calculate_subtotal(a, b):\n"
            "    return a + b"
        )
        new_str = (
            "def calculate_subtotal(a, b):\n"
            "    return float(a + b)"
        )
        
        success, msg = self.manager.execute_edit(self.test_file, old_str, new_str)
        self.assertTrue(success)
        self.assertIn("Erfolg ueber Pfad 1 (SecondaryASTPath)", msg)

if __name__ == '__main__':
    unittest.main()
