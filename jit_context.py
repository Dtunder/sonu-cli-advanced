"""
JIT (Just-In-Time) Context — portiert von Google Gemini CLI jit-context.ts
Lädt SONU.md und Python AST-Skelette dynamisch wenn Tools auf Dateien/Verzeichnisse zugreifen.
"""
import os
import ast

JIT_PREFIX = "\n\n--- Projekt-Kontext (SONU.md & AST) ---\n"
JIT_SUFFIX = "\n--- Ende Kontext ---"
MAX_JIT_CHARS = 4000

# Session-Cache: welche Pfade wurden bereits injiziert
_loaded_paths: set[str] = set()

# Tools die JIT-Kontext auslösen
JIT_TRIGGER_TOOLS = {"read_file", "write_file", "replace", "grep_search", "list_directory", "edit_many"}


def generate_skeleton_from_source(source: str) -> str:
    """
    Generiert ein kompaktes AST-Skelett aus einem Python-Quellcode-String.
    Omitiert alle Funktionsrümpfe zur massiven Token-Ersparnis.
    """
    try:
        tree = ast.parse(source)
        lines = []
        
        class SkeletonVisitor(ast.NodeVisitor):
            def __init__(self):
                self.indent = 0
                
            def visit_ClassDef(self, node):
                indent_str = "    " * self.indent
                bases = ""
                if node.bases:
                    base_names = []
                    for b in node.bases:
                        if isinstance(b, ast.Name):
                            base_names.append(b.id)
                        elif isinstance(b, ast.Attribute):
                            base_names.append(f"{self._get_attr_name(b.value)}.{b.attr}")
                        else:
                            base_names.append("object")
                    bases = f"({', '.join(base_names)})"
                lines.append(f"{indent_str}class {node.name}{bases}:")
                
                doc = ast.get_docstring(node)
                if doc:
                    doc_lines = doc.split("\n")
                    if len(doc_lines) == 1:
                        lines.append(f"{indent_str}    \"\"\"{doc}\"\"\"")
                    else:
                        lines.append(f"{indent_str}    \"\"\"")
                        for dl in doc_lines:
                            lines.append(f"{indent_str}    {dl}")
                        lines.append(f"{indent_str}    \"\"\"")
                
                self.indent += 1
                self.generic_visit(node)
                self.indent -= 1
                
            def visit_FunctionDef(self, node):
                indent_str = "    " * self.indent
                args_list = []
                for arg in node.args.args:
                    arg_str = arg.arg
                    if arg.annotation:
                        arg_str += f": {self._get_anno_str(arg.annotation)}"
                    args_list.append(arg_str)
                args_str = ", ".join(args_list)
                ret_anno = ""
                if node.returns:
                    ret_anno = f" -> {self._get_anno_str(node.returns)}"
                
                lines.append(f"{indent_str}def {node.name}({args_str}){ret_anno}:")
                
                doc = ast.get_docstring(node)
                if doc:
                    doc_lines = doc.split("\n")
                    if len(doc_lines) == 1:
                        lines.append(f"{indent_str}    \"\"\"{doc}\"\"\"")
                    else:
                        lines.append(f"{indent_str}    \"\"\"")
                        for dl in doc_lines:
                            lines.append(f"{indent_str}    {dl}")
                        lines.append(f"{indent_str}    \"\"\"")
                lines.append(f"{indent_str}    pass\n")
                
            def visit_AsyncFunctionDef(self, node):
                indent_str = "    " * self.indent
                args_list = []
                for arg in node.args.args:
                    arg_str = arg.arg
                    if arg.annotation:
                        arg_str += f": {self._get_anno_str(arg.annotation)}"
                    args_list.append(arg_str)
                args_str = ", ".join(args_list)
                ret_anno = ""
                if node.returns:
                    ret_anno = f" -> {self._get_anno_str(node.returns)}"
                
                lines.append(f"{indent_str}async def {node.name}({args_str}){ret_anno}:")
                
                doc = ast.get_docstring(node)
                if doc:
                    doc_lines = doc.split("\n")
                    if len(doc_lines) == 1:
                        lines.append(f"{indent_str}    \"\"\"{doc}\"\"\"")
                    else:
                        lines.append(f"{indent_str}    \"\"\"")
                        for dl in doc_lines:
                            lines.append(f"{indent_str}    {dl}")
                        lines.append(f"{indent_str}    \"\"\"")
                lines.append(f"{indent_str}    pass\n")

            def _get_attr_name(self, node):
                if isinstance(node, ast.Name):
                    return node.id
                elif isinstance(node, ast.Attribute):
                    return f"{self._get_attr_name(node.value)}.{node.attr}"
                return "object"

            def _get_anno_str(self, node):
                if isinstance(node, ast.Name):
                    return node.id
                elif isinstance(node, ast.Constant):
                    return repr(node.value)
                elif isinstance(node, ast.Subscript):
                    return f"{self._get_anno_str(node.value)}[{self._get_anno_str(node.slice)}]"
                elif isinstance(node, ast.Attribute):
                    return f"{self._get_attr_name(node.value)}.{node.attr}"
                elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
                    return f"{self._get_anno_str(node.left)} | {self._get_anno_str(node.right)}"
                try:
                    return ast.unparse(node)
                except Exception:
                    return "Any"

        visitor = SkeletonVisitor()
        visitor.visit(tree)
        return "\n".join(lines).strip()
    except Exception as e:
        return f"# Error generating skeleton from source: {e}"


def generate_python_skeleton(file_path: str) -> str:
    """
    Generiert ein kompaktes AST-Skelett einer Python-Datei (nur Klassen/Signaturen/Docstrings).
    Omitiert alle Funktionsrümpfe zur massiven Token-Ersparnis.
    """
    try:
        if not os.path.exists(file_path):
            return ""
        with open(file_path, "r", encoding="utf-8") as f:
            source = f.read()
        return generate_skeleton_from_source(source)
    except Exception as e:
        return f"# Error generating skeleton for {file_path}: {e}"


def discover_jit_context(accessed_path: str, workspace_root: str) -> str:
    """
    Läuft von accessed_path aufwärts bis workspace_root.
    Sammelt SONU.md Inhalte sowie Python AST-Signaturen.
    Gibt "" zurück wenn nichts Neues gefunden.
    """
    try:
        accessed_path = os.path.abspath(accessed_path)
        workspace_root = os.path.abspath(workspace_root)

        collected = []

        # Falls auf ein spezifisches Python-File zugegriffen wird, injiziere dessen AST-Skelett
        if os.path.isfile(accessed_path) and accessed_path.endswith(".py") and accessed_path not in _loaded_paths:
            try:
                skeleton = generate_python_skeleton(accessed_path)
                if skeleton:
                    _loaded_paths.add(accessed_path)
                    rel_p = os.path.relpath(accessed_path, workspace_root)
                    collected.append(f"[PYTHON_AST_SKELETON: {rel_p}]\n{skeleton}")
            except Exception:
                pass

        if os.path.isfile(accessed_path):
            current = os.path.dirname(accessed_path)
        else:
            current = accessed_path

        while True:
            for name in ("SONU.md", "GEMINI.md"):
                md_path = os.path.join(current, name)
                if os.path.isfile(md_path) and md_path not in _loaded_paths:
                    try:
                        with open(md_path, "r", encoding="utf-8") as f:
                            content = f.read().strip()
                        if content:
                            _loaded_paths.add(md_path)
                            collected.append(f"[{os.path.relpath(md_path, workspace_root)}]\n{content}")
                    except Exception:
                        pass

            # Aufhören wenn workspace_root erreicht
            if os.path.abspath(current) == workspace_root:
                break
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent

        if not collected:
            return ""

        result = "\n\n".join(collected)
        if len(result) > MAX_JIT_CHARS:
            result = result[:MAX_JIT_CHARS] + "\n...[gekürzt]"
        return result

    except Exception:
        return ""


def append_jit_context(tool_output: str, jit_context: str) -> str:
    """Hängt JIT-Kontext an Tool-Output an. Gibt tool_output unverändert zurück wenn leer."""
    if not jit_context:
        return tool_output
    return f"{tool_output}{JIT_PREFIX}{jit_context}{JIT_SUFFIX}"


def reset_session_cache():
    """Leert den Session-Cache — aufrufen bei /clear."""
    _loaded_paths.clear()


def extract_path_from_args(tool_name: str, args: dict) -> str | None:
    """Extrahiert den Dateipfad aus Tool-Argumenten."""
    for key in ("path", "file_path", "filepath", "directory", "dir", "AbsolutePath", "TargetFile"):
        val = args.get(key)
        if val and isinstance(val, str):
            return val
    return None
