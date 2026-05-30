
import time
import functools
import os

LOG_FILE = "sonu_performance.log"

def time_it(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.perf_counter()
        result = func(*args, **kwargs)
        end_time = time.perf_counter()
        duration = (end_time - start_time) * 1000 # in milliseconds

        log_message = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Function '{func.__name__}' executed in {duration:.2f} ms\n"
        
        try:
            with open(LOG_FILE, "a") as f:
                f.write(log_message)
        except Exception as e:
            print(f"Error writing to performance log: {e}")
            
        return result
    return wrapper

# Example usage (for demonstration, not part of the actual file)
if __name__ == "__main__":
    @time_it
    def example_function(delay):
        time.sleep(delay)
        return "Done"

    example_function(0.1)
    example_function(0.05)
