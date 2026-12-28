# Measuring changes from a drawing to a film

Run the same workloads on the same machine before and after a change. Use the project's Python environment. The tool reads the installed library offline. It never installs assets, changes a user's project or makes a movie.

```sh
python tools/benchmark.py local/before
# Apply the change, keeping the machine, Python and installed models the same.
python tools/benchmark.py local/after --compare local/before
```

Each output directory must be new. Keep it under `local/`. Each `benchmark.json` records the conditions, individual times in milliseconds and output fingerprints. Run after background builds, downloads and other GPU work have stopped. Use a clean example library and the same OCR engine. Check the printed pack and missing file count. A stone house with all its models uses `tasev`. A machine without them may select `akdeniz`, which does different work.

## Reading the numbers

The CPU run uses a generated two-storey drawing and the bundled Avlu example. It warms up each workload once and reports the median of five runs. Change the count with `--repeat`. Input generation and result hashing are outside the timers.

| Workload | What the timer includes |
| --- | --- |
| `drawing/read` | Recover both floors from the generated PNG using the local reader |
| `plan/check` | Inspect the existing Avlu plan |
| `catalogue/list`, `downloads/check` | Build the Studio catalogue and check the film pack on disk |
| `layout/suggest` | Suggest furniture for an empty copy of Avlu |
| `film/furnish` | Prepare the house for the chosen film, including the garden where applicable |
| `shots/search`, `shots/reuse` | Generate the shot list after clearing the camera cache, then request that list again |
| `studio/offer`, `studio/prepare` | Compute the film offer and prepare a preview with a warm shot cache, before starting Blender |

Several rows include work measured separately in other rows. Adding the times would count some work twice. The tool does not time network transfers, browser painting or a full video encode.

For a local regression check use `--compare local/before --max-slowdown 15` to flag an increase of more than 15 percent in any median. This is an example threshold. Retest small or noisy differences with more repetitions. In CI the tests check outputs, isolation and counts of expensive operations, independent of runner speed.

## Two real stills

```sh
python tools/benchmark.py local/frames-before --render 1
python tools/benchmark.py local/frames-after --render 1 --compare local/frames-before
```

Each pair starts one fresh Blender process at the 720p film preset with a fixed final render seed. Use the same Blender version and GPU for both runs. Increase the pair count for timing claims. Each `stills-N/` holds the scene plan, shot list, log, raw Blender files (`raw.*.png`) and colour-graded copies (`exterior.png`, `room.png`).

- `render/process` includes startup, building the scene, light metering, rendering both pictures, writing them and shutdown.
- `render/exterior` and `render/room` include writing the final raw stills. The two `meter/` rows measure the small Blender renders used to set the exposure. They exclude reading those files and computing the balance in Python.
- `grading` times the two colour passes together, including file I/O, without titles. The first pair includes initialising the colour fields.

A changed result, an unstable result across repeats, a missing or new workload or mismatched conditions returns a nonzero status. Timing limits are opt-in. The image check compares decoded RGB values exactly. Even a small GPU rounding difference will trigger it. Inspect both raw and graded files before judging a change. The meter check compares the sequence of exposure renders. Matching images alone cannot prove that a moving shot is free from flicker.

## Adding a feature

Add a named, repeatable operation in `cases()` in `tools/benchmark.py` that returns its actual JSON-compatible result. Prepare fixed inputs outside its timer. Keep the name tied to the user operation so that a replacement editor or renderer can use the same case. Include new inputs in `conditions` and bump `protocol` when an existing workload changes meaning. Add a test that enforces the expected output and the work that should happen only once. Compare the whole operation as well as the optimized step before claiming an improvement.
