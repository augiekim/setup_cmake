# ProjectSetup

`SetupCppProject.py` scaffolds a C++23 CMake project — an executable, a
library, and a GoogleTest-based test suite with coverage — plus VS Code
integration and an `.agents/` directory for AI coding assistants.

## Usage

```
python3 SetupCppProject.py <project_name> [output_dir]
```

`output_dir` defaults to the current directory. The project is created at
`<output_dir>/<project_name>/`; the command fails if that directory already
exists.

```
python3 SetupCppProject.py my_app
cd my_app
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
```

## Requirements

- CMake >= 3.21
- A C++23 compiler
- [`gcovr`](https://gcovr.com/) for the `coverage` target (`brew install gcovr`
  or `pip install gcovr`) — optional; the build works without it, just without
  a `coverage` target
- VS Code with the [CodeLLDB](https://marketplace.visualstudio.com/items?itemName=vadimcn.vscode-lldb)
  extension for the generated debug/attach configs, and (optionally)
  [Coverage Gutters](https://marketplace.visualstudio.com/items?itemName=ryanluker.vscode-coverage-gutters)
  for inline coverage highlighting

## What gets generated

```
<project_name>/
├── CMakeLists.txt          # root: C++23, ENABLE_COVERAGE option, compile_commands.json symlink
├── CMakePresets.json        # debug / release / coverage presets
├── exe/
│   ├── CMakeLists.txt
│   ├── src/main.cpp
│   └── include/
├── lib/
│   ├── CMakeLists.txt
│   ├── src/<name>.cpp
│   └── include/<name>/<name>.hpp
├── tests/
│   ├── CMakeLists.txt       # fetches googletest, defines the `coverage` target
│   └── src/<name>_test.cpp
├── third_party/             # FetchContent downloads (googletest) land here
├── .vscode/
│   ├── launch.json          # CodeLLDB launch + attach-by-process-picker
│   ├── settings.json        # compile_commands.json, coverage file locations
│   └── tasks.json           # configure/build/test/coverage tasks, all preset-based
├── .agents/
│   ├── skills/README.md
│   └── project_knowledge/README.md
├── AGENTS.md                 # points AI agents at .agents/
└── .gitignore
```

### Build layout

Debug and Release always configure into separate directories:

- `build/debug/`
- `build/release/`

Whichever was configured most recently gets symlinked to a single stable
`build/compile_commands.json`, so editor tooling (clangd, C/C++ extension)
never has to care which variant is active.

Everyday commands, via `CMakePresets.json`:

```
cmake --preset debug            # or release
cmake --build --preset debug
ctest --preset debug
cmake --build --preset coverage  # runs the tests, writes build/debug/lcov.info
```

### Coverage

`lib/` (the code under test) and `exe/` are built with `--coverage`
instrumentation whenever `CMAKE_BUILD_TYPE` is `Debug` (override with
`-DENABLE_COVERAGE=ON/OFF`); Release builds skip it entirely. The `coverage`
target runs the test binary and then [`gcovr`](https://gcovr.com/) to turn
the resulting `.gcda`/`.gcno` data into `build/debug/lcov.info`, filtered to
just `lib/` and `exe/` and with C++ function names demangled. `gcovr` was
chosen over calling `lcov`/`geninfo` directly because it handles Clang's gcov
emulation and demangling natively, without lcov's macOS-specific
`c++filt`/`--no-strip-underscores` incompatibility
([linux-test-project/lcov#102](https://github.com/linux-test-project/lcov/issues/102)).

`.vscode/settings.json` points both the CMake Tools extension
(`cmake.coverageInfoFiles`, `cmake.postRunCoverageTarget`) and Coverage
Gutters at that file, so "Run Tests with Coverage" in the VS Code Testing
panel works out of the box.

### AI agent context

`AGENTS.md` at the project root points AI coding assistants at `.agents/`:

- `.agents/skills/` — reusable task playbooks specific to the generated project
- `.agents/project_knowledge/` — durable architecture/decision notes

Both start as near-empty READMEs; they're meant to be filled in as the
project grows.

## Notes

- Project names are sanitized to `[A-Za-z0-9_-]`, may not start with a digit,
  and are used both as the CMake project name and (with `-` converted to `_`)
  as the C++ namespace/identifier.
- googletest is pinned to `v1.15.2` (see `GTEST_TAG` in `SetupCppProject.py`).
