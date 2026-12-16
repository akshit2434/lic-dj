#!/bin/sh
# Double-click me on a Mac.
"$(dirname "$0")/dj" || { echo; echo "LICDJ stopped with an error. The text above says why."; printf "Press Enter to close."; read -r _; }
