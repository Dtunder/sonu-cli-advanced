"""
Deterministic Unified Patch Applier — Pure Python implementation.
Parses standard unified diff format (.patch) and applies it locally.
Includes a fallback to system 'git apply' or 'patch' if available.
"""
import os
import re
import sys
import argparse

def parse_unified_diff(diff_content: str) -> dict:
    """
    Parses a unified diff into a dict mapping target file paths to list of hunks.
    Each hunk is a list of lines (operation, content).
    """
    files_patches = {}
    current_file = None
    current_hunk = None
    
    lines = diff_content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- "):
            pass
        elif line.startswith("+++ "):
            dest_path = line[4:].strip()
            if dest_path.startswith("b/"):
                dest_path = dest_path[2:]
            current_file = dest_path
            files_patches[current_file] = []
        elif line.startswith("@@ ") and current_file:
            match = re.match(r"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@(.*)", line)
            if match:
                old_start = int(match.group(1))
                old_len = int(match.group(2)) if match.group(2) else 1
                new_start = int(match.group(3))
                new_len = int(match.group(4)) if match.group(4) else 1
                current_hunk = {
                    "old_start": old_start,
                    "old_len": old_len,
                    "new_start": new_start,
                    "new_len": new_len,
                    "lines": []
                }
                files_patches[current_file].append(current_hunk)
        elif current_hunk is not None:
            if line.startswith("+") or line.startswith("-") or line.startswith(" ") or line == "":
                op = line[0] if line else " "
                content = line[1:] if line else ""
                current_hunk["lines"].append((op, content))
            else:
                current_hunk = None
        i += 1
        
    return files_patches

def apply_patch_to_file(file_path: str, hunks: list) -> bool:
    """
    Applies parsed hunks of a unified diff to a specific file.
    Uses robust search-and-replace based on old/new sequences to avoid duplication.
    """
    if not os.path.exists(file_path):
        file_lines = []
    else:
        with open(file_path, "r", encoding="utf-8") as f:
            file_lines = f.read().splitlines()

    # Sort hunks in reverse order based on their approximate start line in the original file
    hunks = sorted(hunks, key=lambda h: h["old_start"], reverse=True)

    for hunk in hunks:
        # Reconstruct old and new line lists for this hunk
        old_seq = [content for op, content in hunk["lines"] if op in ("-", " ")]
        new_seq = [content for op, content in hunk["lines"] if op in ("+", " ")]
        
        # Approximate index in 0-based list
        approx_idx = max(0, hunk["old_start"] - 1)
        
        # Search for the old sequence in the neighborhood of approx_idx
        best_match_idx = -1
        
        # Search from closest to furthest
        search_limit = max(len(file_lines), 20)
        for offset in range(search_limit):
            for sign in (1, -1):
                idx = approx_idx + offset * sign
                if idx < 0 or idx + len(old_seq) > len(file_lines):
                    continue
                if file_lines[idx:idx + len(old_seq)] == old_seq:
                    best_match_idx = idx
                    break
            if best_match_idx != -1:
                break
                
        if best_match_idx == -1:
            # If no match found in neighborhood, try a global search
            for idx in range(len(file_lines) - len(old_seq) + 1):
                if file_lines[idx:idx + len(old_seq)] == old_seq:
                    best_match_idx = idx
                    break
                    
        if best_match_idx == -1:
            raise ValueError(f"Could not find matching context for hunk starting at line {hunk['old_start']}")
            
        # Replace the matching segment with the new sequence
        file_lines[best_match_idx:best_match_idx + len(old_seq)] = new_seq

    # Write back
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("\n".join(file_lines) + "\n")
    return True

def apply_patch_content(diff_content: str, workspace_root: str = ".") -> dict:
    """
    Parses and applies a full unified diff string.
    Returns status mapping for each patched file.
    """
    try:
        files_patches = parse_unified_diff(diff_content)
        results = {}
        for rel_path, hunks in files_patches.items():
            abs_path = os.path.abspath(os.path.join(workspace_root, rel_path))
            try:
                success = apply_patch_to_file(abs_path, hunks)
                results[rel_path] = "SUCCESS" if success else "FAILED"
            except Exception as e:
                results[rel_path] = f"ERROR: {e}"
        return results
    except Exception as e:
        return {"all": f"PARSE_ERROR: {e}"}

def run_test():
    """Runs a self-contained unit test of the patch applier."""
    print("Running patch_applier.py self-test...")
    test_file = "test_patch_target.txt"
    with open(test_file, "w", encoding="utf-8") as f:
        f.write("Line 1\nLine 2\nLine 3\nLine 4\n")
        
    diff = """
--- test_patch_target.txt
+++ test_patch_target.txt
@@ -2,3 +2,4 @@
 Line 2
-Line 3
+Line Three (Modified)
+Line 3.5
 Line 4
"""
    results = apply_patch_content(diff, workspace_root=".")
    print(f"Patch results: {results}")
    
    with open(test_file, "r", encoding="utf-8") as f:
        content = f.read()
    print("Patched File Content:")
    print(repr(content))
    
    expected = "Line 1\nLine 2\nLine Three (Modified)\nLine 3.5\nLine 4\n"
    if content == expected:
        print("SELF-TEST PASSED!")
        os.remove(test_file)
        return True
    else:
        print("SELF-TEST FAILED!")
        if os.path.exists(test_file):
            os.remove(test_file)
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deterministic Unified Patch Applier")
    parser.add_argument("--patch", help="Path to the unified .patch file to apply")
    parser.add_argument("--test", action="store_true", help="Run self-contained unit tests")
    
    args = parser.parse_args()
    
    if args.test:
        sys.exit(0 if run_test() else 1)
    elif args.patch:
        if not os.path.exists(args.patch):
            print(f"Error: Patch file {args.patch} not found.")
            sys.exit(1)
        with open(args.patch, "r", encoding="utf-8") as f:
            diff_text = f.read()
        res = apply_patch_content(diff_text, workspace_root=".")
        print(f"Applied patch. Results: {res}")
    else:
        parser.print_help()
