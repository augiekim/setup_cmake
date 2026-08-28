#!/usr/bin/env python3
"""Scaffold a C++23 CMake project (exe + lib + gtest tests) with VS Code
(CodeLLDB) integration and an .agents/ directory for AI coding assistants.

Usage:
    python3 SetupCppProject.py <project_name> [output_dir]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

GTEST_TAG = "v1.15.2"


def sanitize_name(raw: str) -> str:
    name = raw.strip().replace(" ", "_")
    name = re.sub(r"[^A-Za-z0-9_-]", "", name)
    if not name:
        raise ValueError(f"'{raw}' has no valid characters for a project name")
    if not re.match(r"^[A-Za-z_]", name):
        name = f"_{name}"
    return name


def to_identifier(name: str) -> str:
    """C++-safe identifier (namespace, header guard, etc.)."""
    return name.replace("-", "_")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


# --------------------------------------------------------------------------
# File templates (tokens are replaced with .replace(), not str.format(),
# since the content is full of literal '{' / '}' from CMake and C++).
# --------------------------------------------------------------------------

ROOT_CMAKELISTS = """\
cmake_minimum_required(VERSION 3.21)
project(__NAME__ LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Debug)
endif()

# Third-party dependencies (googletest, etc.) are fetched into third_party/
# instead of the default _deps/ location inside the build directory.
set(FETCHCONTENT_BASE_DIR ${CMAKE_SOURCE_DIR}/third_party)

# lib/ is the code under test, so it (not just the tests binary) needs to be
# built with gcov instrumentation for coverage numbers to reflect it. Debug
# and Release always live in separate build directories (build/debug,
# build/release), so it's safe to default this by build type; override with
# -DENABLE_COVERAGE=ON/OFF if needed.
if(CMAKE_BUILD_TYPE STREQUAL "Debug")
    set(_enable_coverage_default ON)
else()
    set(_enable_coverage_default OFF)
endif()
option(ENABLE_COVERAGE "Instrument lib/ with --coverage for gcov/lcov" ${_enable_coverage_default})

add_subdirectory(lib)
add_subdirectory(exe)

enable_testing()
add_subdirectory(tests)

# Whichever variant (build/debug or build/release) was configured last,
# expose its compile_commands.json at a single stable path: build/compile_commands.json
if(CMAKE_EXPORT_COMPILE_COMMANDS)
    file(REMOVE ${CMAKE_SOURCE_DIR}/build/compile_commands.json)
    file(CREATE_LINK
        ${CMAKE_BINARY_DIR}/compile_commands.json
        ${CMAKE_SOURCE_DIR}/build/compile_commands.json
        SYMBOLIC
    )
endif()
"""

EXE_CMAKELISTS = """\
add_executable(__NAME__
    src/main.cpp
)

target_include_directories(__NAME__
    PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_link_libraries(__NAME__
    PRIVATE
        __NAME___lib
)

if(ENABLE_COVERAGE)
    # Linking against a --coverage-instrumented static library pulls in
    # references to the gcov runtime (__llvm_gcov_init and friends); the
    # final link needs --coverage too so that runtime actually gets linked in.
    target_compile_options(__NAME__ PRIVATE --coverage -O0 -g)
    target_link_options(__NAME__ PRIVATE --coverage)
endif()
"""

EXE_MAIN_CPP = """\
#include <iostream>

#include "__IDENT__/__IDENT__.hpp"

int main() {
    std::cout << __IDENT__::greet() << std::endl;
    return 0;
}
"""

LIB_CMAKELISTS = """\
add_library(__NAME___lib
    src/__IDENT__.cpp
)

target_include_directories(__NAME___lib
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)

if(ENABLE_COVERAGE)
    target_compile_options(__NAME___lib PRIVATE --coverage -O0 -g)
    target_link_options(__NAME___lib PRIVATE --coverage)
endif()
"""

LIB_HEADER = """\
#pragma once

#include <string>

namespace __IDENT__ {

std::string greet();

}  // namespace __IDENT__
"""

LIB_SOURCE = """\
#include "__IDENT__/__IDENT__.hpp"

namespace __IDENT__ {

std::string greet() {
    return "Hello from __NAME__!";
}

}  // namespace __IDENT__
"""

TESTS_CMAKELISTS = """\
include(FetchContent)

FetchContent_Declare(
    googletest
    GIT_REPOSITORY https://github.com/google/googletest.git
    GIT_TAG __GTEST_TAG__
)
set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)

add_executable(__NAME___tests
    src/__IDENT___test.cpp
)

target_include_directories(__NAME___tests
    PRIVATE
        ${CMAKE_SOURCE_DIR}/lib/include
)

target_link_libraries(__NAME___tests
    PRIVATE
        __NAME___lib
        GTest::gtest_main
)

# --coverage enables gcov instrumentation (-fprofile-arcs -ftest-coverage).
target_compile_options(__NAME___tests PRIVATE --coverage -O0 -g)
target_link_options(__NAME___tests PRIVATE --coverage)

include(GoogleTest)
gtest_discover_tests(__NAME___tests)

# --- Coverage: gcov -> lcov.info (via gcovr) -------------------------------
# gcovr reads the .gcda/.gcno data straight into an LCOV tracefile in one
# step: it finds files across every build subdirectory at once (lib/, exe/,
# tests/ are each their own), filters to just our own source, and demangles
# C++ function names natively -- unlike lcov's --demangle-cpp, it never
# shells out to c++filt, so it isn't affected by the lcov/c++filt
# incompatibility on macOS (see linux-test-project/lcov#102).
find_program(GCOVR_PATH gcovr)

if(GCOVR_PATH)
    # Override with -DCOVERAGE_GCOV_TOOL=... if gcovr picks the wrong gcov
    # for your compiler (e.g. "llvm-cov gcov" vs plain "gcov").
    set(GCOVR_GCOV_TOOL_ARGS "")
    if(DEFINED COVERAGE_GCOV_TOOL)
        set(GCOVR_GCOV_TOOL_ARGS --gcov-executable ${COVERAGE_GCOV_TOOL})
    endif()

    add_custom_target(coverage
        COMMAND $<TARGET_FILE:__NAME___tests>
        COMMAND ${GCOVR_PATH}
                --root ${CMAKE_SOURCE_DIR}
                --object-directory ${CMAKE_BINARY_DIR}
                ${GCOVR_GCOV_TOOL_ARGS}
                --filter "${CMAKE_SOURCE_DIR}/lib/"
                --filter "${CMAKE_SOURCE_DIR}/exe/"
                --lcov lcov.info
                --lcov-format-version 1.x
        WORKING_DIRECTORY ${CMAKE_BINARY_DIR}
        DEPENDS __NAME___tests
        COMMENT "Running unit tests and generating lcov.info coverage report"
        VERBATIM
    )
else()
    message(STATUS "gcovr not found - install it (e.g. 'brew install gcovr' or 'pip install gcovr') to enable the 'coverage' target")
endif()
"""

TEST_SOURCE = """\
#include <gtest/gtest.h>

#include "__IDENT__/__IDENT__.hpp"

TEST(__IDENT__Test, GreetReturnsExpectedString) {
    EXPECT_EQ(__IDENT__::greet(), "Hello from __NAME__!");
}
"""

LAUNCH_JSON = """\
{
    "version": "0.2.0",
    "configurations": [
        {
            "name": "Launch __NAME__ (Debug)",
            "type": "lldb",
            "request": "launch",
            "program": "${workspaceFolder}/build/debug/exe/__NAME__",
            "args": [],
            "cwd": "${workspaceFolder}",
            "preLaunchTask": "CMake: Build (Debug)"
        },
        {
            "name": "Attach to __NAME__",
            "type": "lldb",
            "request": "attach",
            "program": "${workspaceFolder}/build/debug/exe/__NAME__",
            "pid": "${command:pickProcess}"
        }
    ]
}
"""

SETTINGS_JSON = """\
{
    "C_Cpp.default.compileCommands": "${workspaceFolder}/build/compile_commands.json",
    "clangd.arguments": [
        "--compile-commands-dir=${workspaceFolder}/build"
    ],
    "cmake.exportCompileCommandsFile": true,
    "cmake.useCMakePresets": "always",
    "cmake.postRunCoverageTarget": "coverage",
    "cmake.coverageInfoFiles": [
        "${workspaceFolder}/build/debug/lcov.info"
    ],
    "coverage-gutters.coverageFileNames": [
        "lcov.info"
    ],
    "coverage-gutters.coverageBaseDir": "build"
}
"""

CMAKE_PRESETS_JSON = """\
{
    "version": 3,
    "cmakeMinimumRequired": {
        "major": 3,
        "minor": 21,
        "patch": 0
    },
    "configurePresets": [
        {
            "name": "debug",
            "displayName": "Debug",
            "binaryDir": "${sourceDir}/build/debug",
            "cacheVariables": {
                "CMAKE_BUILD_TYPE": "Debug",
                "CMAKE_EXPORT_COMPILE_COMMANDS": "ON"
            }
        },
        {
            "name": "release",
            "displayName": "Release",
            "binaryDir": "${sourceDir}/build/release",
            "cacheVariables": {
                "CMAKE_BUILD_TYPE": "Release",
                "CMAKE_EXPORT_COMPILE_COMMANDS": "ON"
            }
        }
    ],
    "buildPresets": [
        {
            "name": "debug",
            "configurePreset": "debug"
        },
        {
            "name": "release",
            "configurePreset": "release"
        },
        {
            "name": "coverage",
            "configurePreset": "debug",
            "targets": "coverage"
        }
    ],
    "testPresets": [
        {
            "name": "debug",
            "configurePreset": "debug",
            "output": {
                "outputOnFailure": true
            }
        },
        {
            "name": "release",
            "configurePreset": "release",
            "output": {
                "outputOnFailure": true
            }
        }
    ]
}
"""

TASKS_JSON = """\
{
    "version": "2.0.0",
    "tasks": [
        {
            "label": "CMake: Configure (Debug)",
            "type": "shell",
            "command": "cmake --preset debug",
            "problemMatcher": []
        },
        {
            "label": "CMake: Build (Debug)",
            "type": "shell",
            "command": "cmake --build --preset debug",
            "dependsOn": "CMake: Configure (Debug)",
            "group": {
                "kind": "build",
                "isDefault": true
            },
            "problemMatcher": ["$gcc"]
        },
        {
            "label": "CMake: Configure (Release)",
            "type": "shell",
            "command": "cmake --preset release",
            "problemMatcher": []
        },
        {
            "label": "CMake: Build (Release)",
            "type": "shell",
            "command": "cmake --build --preset release",
            "dependsOn": "CMake: Configure (Release)",
            "group": "build",
            "problemMatcher": ["$gcc"]
        },
        {
            "label": "CTest: Run Tests (Debug)",
            "type": "shell",
            "command": "ctest --preset debug",
            "dependsOn": "CMake: Build (Debug)",
            "group": {
                "kind": "test",
                "isDefault": true
            },
            "problemMatcher": []
        },
        {
            "label": "Coverage: Generate lcov.info (Debug)",
            "type": "shell",
            "command": "cmake --build --preset coverage",
            "dependsOn": "CMake: Build (Debug)",
            "problemMatcher": []
        }
    ]
}
"""

AGENTS_MD = """\
# AI Agent Guide

AI-facing context for this repository lives under [.agents/](.agents/):

- `.agents/skills/` - reusable task playbooks for AI coding agents working in this repo
  (e.g. "how to add a new library module", "how to run coverage").
- `.agents/project_knowledge/` - durable notes on this project's architecture,
  conventions, and past decisions.

Any AI coding assistant working in this repository should read both directories
before making non-trivial changes, and add to them as new reusable knowledge
is discovered.
"""

AGENTS_SKILLS_README = """\
# Skills

Reusable, repeatable playbooks for AI agents working on __NAME__.

Add one Markdown file per skill (e.g. `add-library-module.md`,
`run-coverage.md`). Each file should describe a task an agent will need to
repeat, and the exact steps/commands to do it correctly in this repo.
"""

AGENTS_KNOWLEDGE_README = """\
# Project Knowledge

Durable, non-obvious context about __NAME__'s architecture and conventions
that isn't already evident from reading the code: design decisions, past
incidents, constraints, and why things are structured the way they are.

Keep entries factual and up to date; prune anything that no longer applies.
"""

GITIGNORE = """\
build/
third_party/
"""


def render(template: str, name: str, identifier: str) -> str:
    return (
        template.replace("__NAME__", name)
        .replace("__IDENT__", identifier)
        .replace("__GTEST_TAG__", GTEST_TAG)
    )


def create_project(name: str, output_dir: Path) -> Path:
    ident = to_identifier(name)
    root = output_dir / name

    if root.exists():
        raise FileExistsError(f"'{root}' already exists")

    def w(rel_path: str, template: str) -> None:
        write(root / rel_path, render(template, name, ident))

    # CMake
    w("CMakeLists.txt", ROOT_CMAKELISTS)
    w("CMakePresets.json", CMAKE_PRESETS_JSON)
    w("exe/CMakeLists.txt", EXE_CMAKELISTS)
    w("exe/src/main.cpp", EXE_MAIN_CPP)
    (root / "exe/include").mkdir(parents=True, exist_ok=True)

    w("lib/CMakeLists.txt", LIB_CMAKELISTS)
    w(f"lib/include/{ident}/{ident}.hpp", LIB_HEADER)
    w("lib/src/" + f"{ident}.cpp", LIB_SOURCE)

    w("tests/CMakeLists.txt", TESTS_CMAKELISTS)
    w("tests/src/" + f"{ident}_test.cpp", TEST_SOURCE)

    # third_party/ is where FetchContent downloads googletest into.
    (root / "third_party").mkdir(parents=True, exist_ok=True)

    # VS Code
    w(".vscode/launch.json", LAUNCH_JSON)
    w(".vscode/settings.json", SETTINGS_JSON)
    w(".vscode/tasks.json", TASKS_JSON)

    # AI agent context
    w("AGENTS.md", AGENTS_MD)
    w(".agents/skills/README.md", AGENTS_SKILLS_README)
    w(".agents/project_knowledge/README.md", AGENTS_KNOWLEDGE_README)

    w(".gitignore", GITIGNORE)

    return root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_name", help="Name of the project to scaffold")
    parser.add_argument(
        "output_dir",
        nargs="?",
        default=".",
        help="Directory to create the project in (default: current directory)",
    )
    args = parser.parse_args()

    try:
        name = sanitize_name(args.project_name)
        root = create_project(name, Path(args.output_dir).resolve())
    except (ValueError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Created C++23 project '{name}' at {root}")
    print()
    print("Next steps:")
    print(f"  cd {root}")
    print("  cmake --preset debug")
    print("  cmake --build --preset debug")
    print("  ctest --preset debug")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
