#!/bin/zsh
# Double-click to launch the UVR fork (new UI). Classic Tk window: run_uvr_classic.command
# First-time setup (once):  conda create -y -p ./.venv python=3.10 tk && ./.venv/bin/pip install -r requirements-mac.txt
cd "${0:A:h}" && ./.venv/bin/python -W ignore uvr_web.py
