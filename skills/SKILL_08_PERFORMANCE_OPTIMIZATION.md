# SKILL 08 — Performance Optimization

> Use when code is too slow, uses too much memory, or can't handle load.
> Rule: profile first, optimize second. Never guess where the bottleneck is.

---

## The Optimization Protocol

### Step 1 — Establish a Baseline (Measure First)
You cannot optimize what you haven't measured.

```python
import time

# Coarse timing (functions, I/O)
start = time.perf_counter()
result = your_function()
elapsed_ms = (time.perf_counter() - start) * 1000
print(f"[PERF] function_name: {elapsed_ms:.2f}ms")

# High-precision (sub-millisecond, HFT critical path)
start_ns = time.perf_counter_ns()
result = your_function()
elapsed_us = (time.perf_counter_ns() - start_ns) / 1000
print(f"[PERF] function_name: {elapsed_us:.1f}μs")
```

**Document the baseline before touching anything:**
```
BASELINE: check_safety() → avg 2.3ms, p99 8.1ms, target <0.15ms
```

### Step 2 — Profile to Find the Real Bottleneck
```python
import cProfile, pstats

with cProfile.Profile() as pr:
    your_function_or_loop()

stats = pstats.Stats(pr)
stats.sort_stats('cumulative')
stats.print_stats(20)  # top 20 slowest functions
```

**Never optimize the second-slowest thing first.** The bottleneck is almost always surprising.

### Step 3 — Classify the Bottleneck

| Bottleneck Type | Symptoms | Fix |
|----------------|----------|-----|
| **CPU-bound** | High CPU%, one core saturated | multiprocessing, numpy vectorization, Cython |
| **I/O-bound** | CPU low, waiting on disk/network | asyncio, threading, batch reads |
| **Memory-bound** | RAM usage grows, GC pressure | generators, slots, del + gc.collect() |
| **Algorithm** | O(n²) or worse | better data structure (dict vs list, heap vs sort) |
| **Network latency** | Time in flight, not compute | connection pooling, compression, local cache |

### Step 4 — Apply the Right Fix (by category)

#### CPU-Bound: Vectorize with NumPy
```python
# SLOW: Python loop
result = [x * 2 for x in data]

# FAST: NumPy vectorized (100x+ speedup)
import numpy as np
data_arr = np.array(data)
result = data_arr * 2
```

#### I/O-Bound: Use asyncio
```python
import asyncio
import aiohttp

async def fetch_all(urls):
    async with aiohttp.ClientSession() as session:
        tasks = [fetch(session, url) for url in urls]
        return await asyncio.gather(*tasks)  # parallel, not sequential
```

#### Memory-Bound: Use Generators
```python
# SLOW: builds full list in memory
def get_all_records():
    return [process(r) for r in huge_dataset]

# FAST: yields one at a time
def get_all_records():
    for r in huge_dataset:
        yield process(r)
```

#### Algorithm: Right Data Structure
```python
# SLOW: O(n) lookup in list
if item in my_list:   # scans every element

# FAST: O(1) lookup in set/dict
if item in my_set:    # hash table lookup
```

---

## HFT-Specific Optimizations (Sub-Millisecond Critical Path)

### Lock-Free Ring Buffer
```python
from collections import deque
import threading

class LockFreeRingBuffer:
    def __init__(self, size=10000):
        self._buf = deque(maxlen=size)  # thread-safe append/pop in CPython (GIL)
    
    def push(self, item):
        self._buf.append(item)   # O(1), never blocks
    
    def latest(self):
        return self._buf[-1]     # O(1), never blocks
```

### Pre-allocate Everything
```python
# SLOW: allocate on every trade
def process_trade(data):
    result = {}  # new dict every call
    result['price'] = data['p']
    return result

# FAST: pre-allocated, reused
class TradeProcessor:
    def __init__(self):
        self._result = {'price': 0.0, 'qty': 0.0, 'side': ''}  # allocated once
    
    def process_trade(self, data):
        self._result['price'] = float(data['p'])
        self._result['qty'] = float(data['q'])
        self._result['side'] = data['m']
        return self._result
```

### Avoid Python Object Creation on Critical Path
```python
# SLOW: tuple unpacking creates intermediate objects
bids, asks = parse_orderbook(raw)  # avoid on <1ms path

# FAST: index directly into pre-parsed array
orderbook[0]  # bids
orderbook[1]  # asks
```

### Measure at the Nanosecond Level
```python
# Always use perf_counter_ns() for HFT, never time.time() or datetime.now()
t0 = time.perf_counter_ns()
signal, obi = alpha.check_signals(bids, asks)
safe, reason, _ = risk.check_safety(signal, qty)
latency_us = (time.perf_counter_ns() - t0) / 1000
assert latency_us < 150, f"SLA breach: {latency_us:.1f}μs"
```

---

## RecurrentPPO / RL Optimization (Oekolopoly / Nasuta)

### Speed Up Training
```python
# Use MPS on Apple Silicon or CUDA on GPU
device = "cuda" if torch.cuda.is_available() else "cpu"

# Increase n_steps and batch_size for fewer but larger updates
model = RecurrentPPO(
    "MlpLstmPolicy", env,
    n_steps=2048,        # longer rollouts → fewer gradient updates per env step
    batch_size=128,      # larger batches → more stable gradients
    learning_rate=3e-4,
    device=device
)
```

### Profile Training Loop
```python
# Add timing around rollout collection vs. gradient update
rollout_start = time.perf_counter()
# ... collect rollout ...
rollout_time = time.perf_counter() - rollout_start

update_start = time.perf_counter()
# ... gradient update ...
update_time = time.perf_counter() - update_start

print(f"Rollout: {rollout_time:.2f}s | Update: {update_time:.2f}s")
# If rollout_time >> update_time → env is the bottleneck (vectorize with SubprocVecEnv)
# If update_time >> rollout_time → model is the bottleneck (reduce network size or batch)
```

### Vectorized Environment (10x Training Speed)
```python
from stable_baselines3.common.vec_env import SubprocVecEnv

def make_env():
    return OekolopolyEnv()

# Run 8 environments in parallel
env = SubprocVecEnv([make_env for _ in range(8)])
model = RecurrentPPO("MlpLstmPolicy", env, ...)
```

---

## Performance Regression Prevention

After every optimization:
1. **Record the new baseline** in a comment or PERF_LOG.md
2. **Add an assertion** on the critical path so regressions are caught immediately:
   ```python
   assert latency_us < 150, f"Performance SLA breach: {latency_us:.1f}μs (limit: 150μs)"
   ```
3. **Add a benchmark test** that will fail if future code makes it slow again
