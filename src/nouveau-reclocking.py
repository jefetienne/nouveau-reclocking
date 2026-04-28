#!/usr/bin/env python3
"""
Copyright (C) 2024 Vasiliy Stelmachenok <ventureo@yandex.ru>

This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License along
with this program; if not, write to the Free Software Foundation, Inc.,
51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
"""

"""
-- You can find more information about the purpose of this script here:
-- https://forums.debian.net/viewtopic.php?t=146141
-- https://github.com/polkaulfield/nouveau-reclocking-guide
"""

import os
import sys

version = "1.1"

aliases = {
    "-l": "--list",
    "-h": "--help",
    "-v": "--version",
    "-s": "--pstate",
    "-c": "--card",
}

def die(err, *args):
    print(err.format(*args))
    sys.exit(1)

def file_exists(path):
    return os.path.exists(path)

def nouveau_is_loaded():
    return file_exists("/sys/module/nouveau")

# Hacky, but the only way I could think of
def is_running_as_root():
    try:
        with open("/sys/kernel/debug", "r"):
            return True
    except PermissionError:
        return False
    except OSError:
        return True

def get_device_pstates(device_path):
    pstates = []
    clocks = []

    try:
        with open(device_path, "r") as device:
            for line in device:
                line = line.rstrip("\n")
                parts = line.split(":", 1)
                if len(parts) == 2:
                    pstate, clock = parts[0], parts[1]
                    # AC pstate is buggy, so just ignore it
                    if pstate != "AC":
                        pstates.append(pstate)
                        clocks.append(clock)
    except OSError:
        return None

    if not pstates:
        print(f"No available pstate levels in {device_path}")
        return None

    return pstates, clocks

def write_pstate(path, pstate, silent=False):
    try:
        # Don't use 'w+' as the path is non-seekable
        with open(path, "w") as file:
            file.write(pstate)
            if not silent:
                print(f"Successfully applied pstate {pstate} for {path}")
    except OSError as err:
        print(f"Couldn't write the pstate for {path}: {err}")

def change_device_pstate(level, device, save_path=None):
    res = get_device_pstates(device)

    if not res:
        return False

    pstates, _clocks = res
    pstate = level

    if level == "max":
        pstate = pstates[-1]
    elif level == "min":
        pstate = pstates[0]

    write_pstate(device, pstate)

    if save_path:
        contents = f"options nouveau config=NvClkMode={int(pstate, 16)}"
        write_pstate(save_path, contents, True)

    return True

def find_devices(callback):
    # Ugly hacks
    for device_id in range(17):
        path = f"/sys/kernel/debug/dri/{device_id}/pstate"
        if file_exists(path):
            callback(path, device_id)

def change_for_all_devices(level):
    success = False

    def cb(path, _device_id=None):
        nonlocal success
        success = success or change_device_pstate(level, path)

    find_devices(cb)
    if not success:
        die("No devices were found that can be relocking :(")

def print_available_pstates():
    def cb(path, device_id):
        res = get_device_pstates(path)
        if res:
            pstates, clocks = res
            print(f"GPU #{device_id}")
            for pstate, clock in zip(pstates, clocks):
                print(f"{pstate}: {clock}")

    find_devices(cb)
    sys.exit(0)

def get_opts(args):
    options = {}
    for i, arg in enumerate(args):
        option = aliases.get(arg, arg)
        if option.startswith("--"):
            options[option[2:]] = i
    return options

def check_on_conflicts(options, *conflicts_opts):
    last_found = None
    for option in conflicts_opts:
        if option in options:
            if last_found is not None:
                die("--{} and --{} cannot be specified at the same time", last_found, option)
            else:
                last_found = option

def print_usage():
    print(
        """\
nouveau-reclocking - a small utility to relock your GPU with nouveau

Options:
  -c --card      Set for a specific card only (numeric ID)
  -s --pstate    Set Pstate value
     --max       Enable the maximum possible value of avaliable Pstate (performance)
     --min       Enable the minimum possible value of avaliable Pstate (powersave)
  --save [path]  Make the pstate level permanent (default is /etc/modprobe.d/90-nouveau.conf)
  -l --list      Print avaliable pstate levels and exit
  -h --help      Show this message
  -v --version   Display program version

WARNING: Reclocking is supported only on GM10x Maxwell, Kepler and Tesla G94-GT218 GPUs.
"""
    )
    sys.exit(0)

def get_opt_argument(options, option, default=None):
    index = options.get(option)

    if index is None:
        return None

    try:
        option_argument = sys.argv[index + 2]
    except IndexError:
        option_argument = None

    if option_argument is None or option_argument.startswith("--") or option_argument in aliases:
        if default is None:
            die("Missing argument for option {}", option)
        else:
            return default
    return option_argument

def main():
    options = get_opts(sys.argv[1:])

    check_on_conflicts(options, "max", "min", "pstate", "list")

    if "help" in options or len(sys.argv[1:]) == 0:
        print_usage()

    if "version" in options:
        print(f"nouveau-reclocking v{version} written by Vasiliy Stelmachenok (ventureo@yandex.ru)")
        sys.exit(0)

    if not nouveau_is_loaded():
        die("Nouveau module is not loaded, exit...")

    if not is_running_as_root():
        die("This program is should be run as root")

    card = get_opt_argument(options, "card", None)
    level = get_opt_argument(options, "pstate", None)
    save = get_opt_argument(options, "save", "/etc/modprobe.d/90-nouveau.conf")

    if "list" in options:
        print_available_pstates()
    elif "max" in options:
        level = "max"
    elif "min" in options:
        level = "min"

    if not level:
        die("Please select the pstate level you want to set up with --max, --min or --pstate")

    if card is not None:
        path = f"/sys/kernel/debug/dri/{card}/pstate"
        if file_exists(path):
            res = change_device_pstate(level, path, save)
            if not res:
                die("Could not apply the Pstate to the device {}", path)
        else:
            die("Card with index {} is not available or doesn't support pstate", card)
    else:
        change_for_all_devices(level)

if __name__ == "__main__":
    main()
