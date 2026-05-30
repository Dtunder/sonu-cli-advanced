"""
Telemetry Slicer — Traceback and exception log compression.
Strips boilerplate frames (unittest, pytest, site-packages, standard library)
and returns a ultra-dense, token-saving structural error signature.
"""
import os
import re
import sys
import argparse

def slice_traceback(traceback_text: str) -> str:
    """
    Parses a Python traceback, filters out non-user space frames,
    and returns a heavily compressed error summary.
    """
    lines = traceback_text.splitlines()
    user_frames = []
    exception_line = ""
    
    # Traceback frame regex: e.g. File "path/to/file.py", line 23, in <module>
    frame_pattern = re.compile(r'^\s*File "([^"]+)", line (\d+), in (\S+)')
    
    i = 0
    while i < len(lines):
        line = lines[i]
        match = frame_pattern.match(line)
        if match:
            filepath = match.group(1)
            lineno = match.group(2)
            func = match.group(3)
            
            # Check if frame is boilerplate (standard library, site-packages, pytest, unittest)
            is_boilerplate = False
            for bp_term in ("unittest", "pytest", "site-packages", "lib/", "Lib\\", "conftest.py", "importlib"):
                if bp_term.lower() in filepath.lower():
                    is_boilerplate = True
                    break
                    
            if not is_boilerplate:
                # The next line usually contains the code context
                code_context = ""
                if i + 1 < len(lines) and not frame_pattern.match(lines[i+1]) and not lines[i+1].startswith("Traceback"):
                    code_context = lines[i+1].strip()
                    i += 1
                
                filename = os.path.basename(filepath)
                user_frames.append({
                    "file": filename,
                    "line": lineno,
                    "function": func,
                    "code": code_context
                })
        elif line.startswith("Traceback"):
            pass
        elif line.strip() and not line.startswith("  "):
            # Usually the last line is the exception message: ValueError: list.index(x): x not in list
            exception_line = line.strip()
        i += 1

    if not user_frames:
        # Fallback: if no user frames identified, return the cleaned exception line and the last few raw lines
        cleaned_fallback = [l.strip() for l in lines[-3:] if l.strip()]
        return "\n".join(cleaned_fallback)

    # Build the ultra-dense summary
    summary_lines = ["[TELEMETRY SLICED TRACEBACK]"]
    for frame in user_frames:
        summary_lines.append(f"  Frame: {frame['file']}:{frame['line']} in {frame['function']} -> `{frame['code']}`")
    if exception_line:
        summary_lines.append(f"  Error: {exception_line}")
        
    return "\n".join(summary_lines)

def run_test():
    print("Running TelemetrySlicer self-test...")
    test_traceback = """
Traceback (most recent call last):
  File "C:\\Python310\\lib\\unittest\\case.py", line 549, in run
    self._callTestMethod(testMethod)
  File "C:\\Users\\user\\sonu-cli-advanced\\rotator_daemon.py", line 45, in test_rotation
    daemon.rotate_keys(force=True)
  File "C:\\Users\\user\\sonu-cli-advanced\\rotator_daemon.py", line 82, in rotate_keys
    idx = self.active_keys.index(self.current_key)
ValueError: list.index(x): x not in list
"""
    sliced = slice_traceback(test_traceback)
    print("Sliced Traceback Result:")
    print(sliced)
    
    # Assert that unittest is stripped but rotator_daemon.py is present
    if "unittest" not in sliced and "rotator_daemon.py" in sliced and "ValueError" in sliced:
        print("TelemetrySlicer SELF-TEST PASSED!")
        return True
    else:
        print("TelemetrySlicer SELF-TEST FAILED!")
        return False

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Telemetry Slicer Utility")
    parser.add_argument("--test", action="store_true", help="Run automated test suite")
    
    args = parser.parse_args()
    if args.test:
        sys.exit(0 if run_test() else 1)
    else:
        parser.print_help()
