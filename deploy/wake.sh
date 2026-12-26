#!/bin/sh
# Run by the automation: write what is due today, then let the Sprite go back to sleep.
cd "$(dirname "$0")/.." && exec /usr/bin/python3 -m gift_exit.due
