import os
import ast
import logging
import difflib
from abc import ABC, abstractmethod
from typing import Tuple, Optional, List

class ExecutionPath(ABC):
    @abstractmethod
    def execute(self, path: str, old_string: str, new_string: str) -> Tuple[bool, Optional[str]]:
        """Gibt (Erfolg, Fehlermeldung/Detail) zurück."""
        pass

class PrimaryStringPath(ExecutionPath):
    """Klassischer String-Austausch. Schnell und direkt, scheitert bei Mehrdeutigkeit."""
    def execute(self, path: str, old_string: str, new_string: str) -> Tuple[bool, Optional[str]]:
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            
            count = content.count(old_string)
            if count == 0:
                return False, "Target string not found in file."
            if count > 1:
                return False, f"Target string found {count} times (ambiguity conflict)."
            
            new_content = content.replace(old_string, new_string)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            return True, "String successfully replaced."
        except Exception as e:
            return False, f"Primary string path error: {e}"

class SecondaryASTPath(ExecutionPath):
    """Präziser AST-basierter Knoten-Austausch. Löst Mehrdeutigkeit semantisch auf."""
    def execute(self, path: str, old_string: str, new_string: str) -> Tuple[bool, Optional[str]]:
        if not path.endswith('.py'):
            return False, "AST path is only supported for Python (.py) files."
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                source = f.read()
            
            tree = ast.parse(source)
            
            # Versuche, old_string als AST-Node zu parsen, um Name und Typ herauszufinden
            try:
                target_tree = ast.parse(old_string.strip())
                target_nodes = [node for node in target_tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))]
            except Exception:
                target_nodes = []
            
            if not target_nodes:
                return False, "Target string is not a valid Python block (FunctionDef or ClassDef)."
            
            target_node = target_nodes[0]
            target_name = target_node.name
            target_type = type(target_node)
            
            # Parsen des neuen Strings
            try:
                new_tree = ast.parse(new_string.strip())
                new_nodes = [node for node in new_tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))]
                if not new_nodes:
                    return False, "Replacement string is not a valid Python block."
                replacement_node = new_nodes[0]
            except Exception as e:
                return False, f"Could not parse replacement string: {e}"

            class ASTReplacer(ast.NodeTransformer):
                def __init__(self, t_name, t_type, repl_node):
                    self.t_name = t_name
                    self.t_type = t_type
                    self.repl_node = repl_node
                    self.replaced = False

                def visit_FunctionDef(self, node):
                    self.generic_visit(node)
                    if self.t_type == ast.FunctionDef and node.name == self.t_name:
                        self.replaced = True
                        return self.repl_node
                    return node

                def visit_AsyncFunctionDef(self, node):
                    self.generic_visit(node)
                    if self.t_type == ast.AsyncFunctionDef and node.name == self.t_name:
                        self.replaced = True
                        return self.repl_node
                    return node

                def visit_ClassDef(self, node):
                    self.generic_visit(node)
                    if self.t_type == ast.ClassDef and node.name == self.t_name:
                        self.replaced = True
                        return self.repl_node
                    return node

            replacer = ASTReplacer(target_name, target_type, replacement_node)
            modified_tree = replacer.visit(tree)
            ast.fix_missing_locations(modified_tree)
            
            if not replacer.replaced:
                return False, f"Could not find matching AST node named '{target_name}' in target file."
            
            # Generiere Quellcode mit ast.unparse (Python 3.9+)
            new_code = ast.unparse(modified_tree)
            
            # Syntax-Validierungs-Check vor dem Schreiben
            compile(new_code, path, 'exec')
            
            with open(path, 'w', encoding='utf-8') as f:
                f.write(new_code)
            return True, "AST node successfully replaced."
        except Exception as e:
            return False, f"Secondary AST path error: {e}"

class TertiaryLinePatchPath(ExecutionPath):
    """Tertiärer Line-by-Line-Patch-Mechanismus (robuster Fallback)."""
    def execute(self, path: str, old_string: str, new_string: str) -> Tuple[bool, Optional[str]]:
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
            
            old_lines = old_string.splitlines()
            new_lines = new_string.splitlines()
            
            # Suche nach der exakten Zeilenfolge
            found_idx = -1
            for i in range(len(lines) - len(old_lines) + 1):
                window = [line.strip() for line in lines[i:i+len(old_lines)]]
                target = [line.strip() for line in old_lines]
                if window == target:
                    if found_idx != -1:
                        return False, "Multiple matching line blocks found (ambiguity in line patch)."
                    found_idx = i
            
            if found_idx == -1:
                return False, "Could not find exact matching line sequence."
            
            # Ersetzen
            # Zeilenenden des Original-Dateimusters ermitteln
            line_ending = '\n'
            if lines:
                if lines[0].endswith('\r\n'):
                    line_ending = '\r\n'
            
            formatted_new_lines = [line + line_ending for line in new_lines]
            lines[found_idx:found_idx + len(old_lines)] = formatted_new_lines
            
            with open(path, 'w', encoding='utf-8') as f:
                f.writelines(lines)
            return True, "Line sequence successfully replaced via line patch."
        except Exception as e:
            return False, f"Tertiary line patch error: {e}"

class RedundancyManager:
    """Sorgt für Ausfallsicherheit durch dynamische Provider-Fallbacks und redundante Code-Editing-Pfade."""
    def __init__(self, client=None):
        self.client = client
        self.logger = logging.getLogger("RedundancyManager")
        self.fallback_history = []
        self.edit_paths: List[ExecutionPath] = [
            PrimaryStringPath(),
            SecondaryASTPath(),
            TertiaryLinePatchPath()
        ]

    def execute_with_fallback(self, fn, providers_list: list):
        """Führt eine übergebene Funktion fn aus. Fängt Exceptions ab,
        wechselt zum nächsten Provider in der Liste und versucht es erneut.
        """
        last_exception = None
        for provider in providers_list:
            try:
                self.logger.info(f"[RedundancyManager] Versuche Ausfuehrung mit Provider: {provider}")
                if self.client:
                    ok, msg = self.client.set_provider(provider)
                    if not ok:
                        self.logger.warning(f"[RedundancyManager] Konnte Provider {provider} nicht setzen: {msg}")
                        continue
                
                result = fn()
                
                self.fallback_history.append({
                    "provider": provider,
                    "status": "success",
                    "error": None
                })
                return result
            except Exception as e:
                self.logger.error(f"[RedundancyManager] Fehler bei Provider {provider}: {e}")
                last_exception = e
                self.fallback_history.append({
                    "provider": provider,
                    "status": "fail",
                    "error": str(e)
                })
                continue
        
        raise Exception(f"Alle versuchten Provider {providers_list} sind fehlgeschlagen! Letzter Fehler: {last_exception}")

    @staticmethod
    def _verify_python(path: str) -> Tuple[bool, Optional[str]]:
        """Verify-after-Edit: kompiliert die Datei. (True, None) bei Erfolg,
        (False, Grund) wenn der Edit ungueltiges Python hinterlassen hat."""
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                src = f.read()
            compile(src, path, 'exec')
            return True, None
        except SyntaxError as e:
            return False, f"SyntaxError L{e.lineno}: {e.msg}"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    def execute_edit(self, path: str, old_string: str, new_string: str) -> Tuple[bool, str]:
        """Führt einen Code-Edit über die mechatronische Redundanz-Hierarchie aus."""
        # Verify-after-Edit-Gate: Snapshot fuer Revert, falls ein Pfad "Erfolg"
        # meldet, aber kaputtes Python hinterlaesst (PrimaryStringPath validiert
        # das Ergebnis nicht selbst).
        is_py = path.endswith('.py')
        original = None
        if is_py and os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    original = f.read()
            except Exception:
                original = None

        errors = []
        for idx, exec_path in enumerate(self.edit_paths):
            success, msg = exec_path.execute(path, old_string, new_string)
            if success:
                if is_py:
                    ok_verify, verr = self._verify_python(path)
                    if not ok_verify:
                        # Edit angewandt, aber Ergebnis kompiliert nicht -> zuruecksetzen.
                        if original is not None:
                            try:
                                with open(path, 'w', encoding='utf-8') as f:
                                    f.write(original)
                            except Exception as e:
                                return False, f"Verify-Gate: ungueltiges Python ({verr}), Revert fehlgeschlagen: {e}"
                        errors.append(f"Pfad {idx} ({exec_path.__class__.__name__}): angewandt, aber Verify fehlgeschlagen -> revertiert ({verr})")
                        continue
                self.logger.info(f"[RedundancyManager] Edit-Pfad {idx} ({exec_path.__class__.__name__}) erfolgreich: {msg}")
                return True, f"Erfolg ueber Pfad {idx} ({exec_path.__class__.__name__}): {msg}"
            errors.append(f"Pfad {idx} ({exec_path.__class__.__name__}): {msg}")

        combined_err = " | ".join(errors)
        return False, f"Alle Redundanzpfade fehlgeschlagen! Details: {combined_err}"

    def get_status(self):
        """Gibt den aktuellen Fallback-Status und Verlauf zurück."""
        curr_provider = self.client.provider if self.client else "None"
        return {
            "current_provider": curr_provider,
            "history": self.fallback_history
        }
