#!/bin/bash
# Opens the .env config file in TextEdit
cd "$(dirname "$0")"
if [ ! -f ".env" ]; then
  cp .env.example .env
fi
open -a TextEdit .env
