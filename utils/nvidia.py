"""Physical device identifiers as exposed by nvidia-smi."""
import subprocess


def inventory():
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,uuid,pci.bus_id", "--format=csv,noheader"],
            capture_output=True, text=True, check=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    devices = {}
    for line in result.stdout.splitlines():
        index, uuid, pci = (value.strip() for value in line.split(","))
        devices[int(index)] = (uuid, pci)
    return devices
