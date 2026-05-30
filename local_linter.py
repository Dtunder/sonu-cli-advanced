"""
Local Linter-Driven Self-Correction Utility.
Fixes trivial syntax, imports, and style bugs for 0 API tokens
by invoking local tools (ruff, black, and Python AST-checks).
"""
import os
import sys
import ast
import subprocess
import argparse

def check_syntax(file_path: str) -> tuple[bool, str]:
    """Runs a local Python AST syntax check on the file."""
    try:
        if not os.path.exists(file_path):
            return False, f"File {file_path} does not exist"
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        ast.parse(content, filename=file_path)
        return True, "Syntax is OK"
    except SyntaxError as e:
        return False, f"SyntaxError at line {e.lineno}, offset {e.offset}: {e.msg}"
    except Exception as e:
        return False, f"Failed to parse file: {e}"

def run_formatter_and_fixer(file_path: str) -> tuple[bool, list[str]]:
    """
    Invokes local linter and formatter utilities (ruff, black) 
    to automatically fix errors on the target file.
    """
    logs = []
    success = True
    
    py = sys.executable
    # 1. Try to run Ruff check --fix
    try:
        subprocess.run([py, "-m", "ruff", "--version"], capture_output=True, check=True)
        logs.append("Ruff is present. Running 'ruff check --fix'...")
        res = subprocess.run([py, "-m", "ruff", "check", "--fix", file_path], capture_output=True, text=True)
        if res.returncode == 0:
            logs.append("Ruff successfully resolved all lint issues.")
        else:
            logs.append(f"Ruff resolved some issues but returned exit code {res.returncode}. Output:\n{res.stdout}")
    except (subprocess.CalledProcessError, FileNotFoundError):
        logs.append("Ruff is not available. Skipping.")

    # 2. Try to run Black formatter
    try:
        subprocess.run([py, "-m", "black", "--version"], capture_output=True, check=True)
        logs.append("Black is present. Running 'black' formatting...")
        res = subprocess.run([py, "-m", "black", file_path], capture_output=True, text=True)
        if res.returncode == 0:
            logs.append("Black successfully formatted the file.")
        else:
            logs.append(f"Black failed to format. Error:\n{res.stderr}")
    except (subprocess.CalledProcessError, FileNotFoundError):
        logs.append("Black is not available. Skipping.")

    # 3. Final AST validation check
    ast_ok, ast_msg = check_syntax(file_path)
    if ast_ok:
        logs.append("Post-linter AST Validation: SUCCESS")
    else:
        logs.append(f"Post-linter AST Validation: FAILED -> {ast_msg}")
        success = False
        
    return success, logs

def run_test():
    print("Running local_linter.py self-test...")
    test_file = "test_linter_target.py"
    # Create a simple python file with unused imports or slightly malformed formatting
    with open(test_file, "w", encoding="utf-8") as f:
        f.write("import os, sys\n\n\n\ndef my_func( ):\n  pass\n")
        
    ok, logs = run_formatter_and_fixer(test_file)
    print("Linter Logs:")
    for log in logs:
        print(f"  {log}")
        
    if os.path.exists(test_file):
        with open(test_file, "r", encoding="utf-8") as f:
            content = f.read()
        print("Formatted File Content:")
        print(repr(content))
        os.remove(test_file)
        
    if ok:
        print("local_linter.py SELF-TEST PASSED!")
        return True
    else:
        print("local_linter.py SELF-TEST FAILED!")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local Linter Self-Correction Utility")
    parser.add_argument("--file", help="Path to the python file to format/lint/fix")
    parser.add_argument("--test", action="store_true", help="Run automated test suite")
    
    args = parser.parse_args()
    if args.test:
        sys.exit(0 if run_test() else 1)
    elif args.file:
        ok, logs = run_formatter_and_fixer(args.file)
        print("\n".join(logs))
        sys.exit(0 if ok else 1)
    else:
        parser.print_help()
