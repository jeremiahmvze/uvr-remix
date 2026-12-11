#!/bin/zsh
# Double-click to launch UVR Remix 2 from source.
# First-time setup (once):  uv venv -p 3.11 ~/.uvr6-venv && VIRTUAL_ENV=~/.uvr6-venv uv pip install -r requirements/base.txt -r requirements/macos.txt -r requirements/remix.txt -e .
cd "${0:A:h}" && ~/.uvr6-venv/bin/python -W ignore uvr_web.py
