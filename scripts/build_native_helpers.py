"""Compile and compare the fixed-ABI Thumb helpers shipped with gba_tool."""

import argparse
from pathlib import Path
import struct
import sys


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "scripts/native"
PACKAGE_DATA = ROOT / "src/gba_tool/data"


def read_text_section(obj):
    section_start = struct.unpack_from("<I", obj, 32)[0]
    entry_size, entry_count, names_index = struct.unpack_from("<HHH", obj, 46)
    sections = [
        struct.unpack_from("<10I", obj, section_start + index * entry_size)
        for index in range(entry_count)
    ]
    names_start, names_size = sections[names_index][4:6]
    names = obj[names_start:names_start + names_size]
    text_index, text = next(
        (index, section) for index, section in enumerate(sections)
        if names[section[0]:].split(b"\0", 1)[0] == b".text"
    )
    for section in sections:
        if section[1] in (4, 9) and section[7] == text_index and section[5]:
            raise ValueError("Thumb helper contains unresolved relocations")
    text_start, text_size = text[4:6]
    return obj[text_start:text_start + text_size]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the helper binaries to a new directory")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "artifacts/research_lib"))
    import llvmlite.binding as llvm

    llvm.initialize_all_targets()
    llvm.initialize_all_asmprinters()
    triple = "thumbv4t-none-eabi"
    machine = llvm.Target.from_triple(triple).create_target_machine(cpu="arm7tdmi", opt=2)
    binaries = {}
    for source in sorted(SOURCES.glob("*.ll")):
        body = source.read_text(encoding="utf-8")
        module = llvm.parse_assembly(f'target triple = "{triple}"\n{body}')
        module.verify()
        binaries[source.with_suffix(".bin").name] = read_text_section(machine.emit_object(module))

    if args.output is not None:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, binary in binaries.items():
            (args.output / name).write_bytes(binary)

    differences = [name for name, binary in binaries.items() if (PACKAGE_DATA / name).read_bytes() != binary]
    if differences:
        parser.error("Packaged helpers differ: " + ", ".join(differences))
    print(f"{len(binaries)} Thumb helpers match the packaged bytes.")


if __name__ == "__main__":
    main()
