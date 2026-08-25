#!/bin/sh
# Minimal stand-in for uxplay's startup sequence, for supervisor tests.
# Honours SIGTERM (default disposition: exit) so terminate()/kill() both work.
echo "UxPlay 1.73.6: An Open-Source AirPlay mirroring server"
sleep 0.2
echo "Initialized server socket(s)"
while true; do
    sleep 0.1
done
