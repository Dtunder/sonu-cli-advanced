"""
Graph-Based Dependency Context Parser.
Parses local import statements recursively up to depth 2,
generating compact JIT AST skeletons of all sibling module dependencies.
"""
import os
import ast
import argparse
import sys
import jit_context

def find_local_imports(file_path: str, workspace_root: str) -> list[str]:
    """Parses a Python file and returns absolute paths to imported local files."""
    local_imports = []
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content, filename=file_path)
        
        workspace_root = os.path.abspath(workspace_root)
        
        for node in ast.walk(tree):
            # 1. Handle standard imports: import my_module
            if isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name
                    # Try to locate local module
                    module_path = os.path.join(workspace_root, name.replace(".", "/")) + ".py"
                    if os.path.exists(module_path):
                        local_imports.append(module_path)
            
            # 2. Handle from imports: from my_folder import my_module
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    # e.g., from tools import dispatch
                    module_rel = node.module.replace(".", "/")
                    module_path = os.path.join(workspace_root, module_rel) + ".py"
                    if os.path.exists(module_path):
                        local_imports.append(module_path)
                    else:
                        # Maybe a directory/package import
                        package_path = os.path.join(workspace_root, module_rel, "__init__.py")
                        if os.path.exists(package_path):
                            local_imports.append(package_path)
                            
    except Exception:
        pass
        
    return list(set(local_imports))

def build_dependency_context(start_file: str, workspace_root: str = ".", max_depth: int = 2) -> str:
    """
    Recursively scans local imports up to max_depth and compiles 
    their JIT AST skeletons into a unified context block.
    """
    start_file = os.path.abspath(start_file)
    workspace_root = os.path.abspath(workspace_root)
    
    visited = {start_file}
    to_visit = [(start_file, 0)]
    collected_skeletons = []
    
    while to_visit:
        current_file, depth = to_visit.pop(0)
        if depth >= max_depth:
            continue
            
        imports = find_local_imports(current_file, workspace_root)
        for imp_file in imports:
            if imp_file not in visited:
                visited.add(imp_file)
                # Generate skeleton
                skeleton = jit_context.generate_python_skeleton(imp_file)
                if skeleton:
                    rel_p = os.path.relpath(imp_file, workspace_root)
                    collected_skeletons.append(f"[DEPENDENCY AST SKELETON: {rel_p}]\n{skeleton}")
                    
                to_visit.append((imp_file, depth + 1))
                
    if not collected_skeletons:
        return ""
        
    return "\n\n".join(collected_skeletons)

def run_test():
    print("Running graph_context.py self-test...")
    # Create two interrelated dummy files
    test_dep = "test_dependency_module.py"
    test_main = "test_main_module.py"
    
    with open(test_dep, "w", encoding="utf-8") as f:
        f.write("def helper_func(x: int) -> int:\n    return x * 2\n")
        
    with open(test_main, "w", encoding="utf-8") as f:
        f.write("import test_dependency_module\n\ndef main():\n    test_dependency_module.helper_func(5)\n")
        
    context = build_dependency_context(test_main, workspace_root=".")
    print("Compiled Dependency AST Context:")
    print(context)
    
    if os.path.exists(test_dep): os.remove(test_dep)
    if os.path.exists(test_main): os.remove(test_main)
    
    if "test_dependency_module.py" in context and "def helper_func" in context:
        print("graph_context.py SELF-TEST PASSED!")
        return True
    else:
        print("graph_context.py SELF-TEST FAILED!")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Graph-Based Dependency Context Parser")
    parser.add_argument("--file", help="Python file to analyze for dependencies")
    parser.add_argument("--test", action="store_true", help="Run automated test suite")
    
    args = parser.parse_args()
    if args.test:
        sys.exit(0 if run_test() else 1)
    elif args.file:
        ctx = build_dependency_context(args.file, workspace_root=".")
        print(ctx)
    else:
        parser.print_help()
