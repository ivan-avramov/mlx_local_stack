One cold read of one small change, round 1 of 1. Read only: change no file, run no test, no model, nothing on the GPU (a measurement is running).

Repository (cwd): a fork of mlx-vlm at commit 229a6ea9. The change: ../R6C/change.diff. It raises SERIAL_WORKING_SET_RESERVE_BYTES in mlx_vlm/apc_serial.py from 1 to 2 GiB. The constant is (a) MLX's allocator-cache limit while a request runs with the chat cache on and (b) what every admission charges for that cache. Measured reason: at 1 GiB a cold 16K prompt was read about 6 % slower; at 2, 4 and 8 GiB it was not.

Supported condition: one Mac, one resident model, apc_memory_limit_gb of 45; total MLX memory (active plus allocator cache) must stay at or below that limit in every window.

Questions:
1. Does every place that assumes the allowance (admission, waiting rows, joins, conversions, feasibility at load, windows, batching in server/generation.py) read the constant or pool.reserve_bytes, so that charge and limit still agree? Name any literal 1 GiB or other number that depends on it.
2. Is there a supported case in which the larger allowance breaks the limit, or refuses or starves work that must be served?
3. Is any test now vacuous because of it?

Report: findings only, each with file and line, how it fails, and severity (blocker, major, minor). If there is nothing, say NOTHING OF SUBSTANCE. End with one word: merge or fix.
